"""Postgres-backed async job queue.

Phase 1 keeps the WebSocket path synchronous (latency rules). This
module covers the *async* path the runbook §PRODUCT-2.5 calls for:
upload-a-file → queue → ASR worker → store transcript → webhook.

Mirrors pg-boss's surface (SELECT FOR UPDATE SKIP LOCKED is the
load-bearing primitive) with a tiny Python-only worker that hosts our
existing `batch_transcribe`. Switch to actual pg-boss if you want a
shared queue between Node and Python; the schema is the same.

Usage::

    # producer (FastAPI handler)
    job_id = enqueue(tenant_id, "transcribe.batch", {"audio_url": "s3://..."},
                     api_key_id=key.key_id)

    # consumer (worker process)
    from app.store.jobs import run_worker
    run_worker("transcribe.batch", handler=do_transcribe)
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable, Optional

from app.logging_config import get_logger
from app.store.pg import admin_tx, tenant_tx

log = get_logger(__name__)


def enqueue(
    tenant_id: str,
    queue: str,
    payload: dict[str, Any],
    *,
    api_key_id: Optional[str] = None,
) -> str:
    with tenant_tx(tenant_id) as cur:
        cur.execute(
            "INSERT INTO jobs (tenant_id, api_key_id, queue, payload) "
            "VALUES (%s, %s, %s, %s::jsonb) RETURNING id",
            (tenant_id, api_key_id, queue, json.dumps(payload)),
        )
        row = cur.fetchone()
    job_id = str(row[0])
    log.info("job_enqueued", job_id=job_id, queue=queue, tenant_id=tenant_id)
    return job_id


def _claim_one(queue: str) -> Optional[dict[str, Any]]:
    """Atomically claim the oldest queued job. Returns None if none waiting."""
    with admin_tx() as cur:
        cur.execute(
            """
            WITH next AS (
                SELECT id FROM jobs
                 WHERE queue = %s AND status = 'queued'
                 ORDER BY created_at
                 FOR UPDATE SKIP LOCKED
                 LIMIT 1
            )
            UPDATE jobs
               SET status = 'running',
                   attempts = attempts + 1,
                   started_at = NOW()
              FROM next
             WHERE jobs.id = next.id
            RETURNING jobs.id, jobs.tenant_id, jobs.payload, jobs.attempts
            """,
            (queue,),
        )
        row = cur.fetchone()
        if row is None:
            return None
        return {
            "id": str(row[0]),
            "tenant_id": str(row[1]),
            "payload": row[2],
            "attempts": row[3],
        }


def _complete(job_id: str, result: dict[str, Any] | None = None) -> None:
    with admin_tx() as cur:
        cur.execute(
            "UPDATE jobs SET status = 'completed', completed_at = NOW(), "
            "payload = jsonb_set(payload, '{result}', %s::jsonb, true) "
            "WHERE id = %s",
            (json.dumps(result or {}), job_id),
        )


def _fail(job_id: str, error: str, *, max_attempts: int = 3) -> None:
    with admin_tx() as cur:
        cur.execute(
            """
            UPDATE jobs
               SET status = CASE
                              WHEN attempts >= %s THEN 'failed'
                              ELSE 'queued'
                            END,
                   last_error = %s,
                   completed_at = CASE
                              WHEN attempts >= %s THEN NOW()
                              ELSE NULL
                            END
             WHERE id = %s
            """,
            (max_attempts, error, max_attempts, job_id),
        )


def run_worker(
    queue: str,
    handler: Callable[[dict[str, Any]], dict[str, Any] | None],
    *,
    poll_interval_s: float = 1.0,
    max_attempts: int = 3,
    stop_after: Optional[int] = None,
) -> None:
    """Block-loop worker. `handler(job)` runs inside a tenant transaction;
    raise to fail/retry. `stop_after` is a test hook — stop after N jobs."""
    log.info("job_worker_started", queue=queue, max_attempts=max_attempts)
    processed = 0
    while True:
        job = _claim_one(queue)
        if job is None:
            time.sleep(poll_interval_s)
            continue
        log.info("job_picked_up", job_id=job["id"], attempts=job["attempts"])
        try:
            result = handler(job)
            _complete(job["id"], result)
            log.info("job_completed", job_id=job["id"])
        except Exception as e:
            log.exception("job_failed", job_id=job["id"], error=str(e))
            _fail(job["id"], error=str(e), max_attempts=max_attempts)
        processed += 1
        if stop_after is not None and processed >= stop_after:
            return
