"""Tenant-scoped Postgres connection helper.

Every transaction starts with ``SET LOCAL app.tenant_id = '<uuid>'``
which RLS policies (see ``db/migrations/0001_initial_schema.sql``) use
to filter every row. Forget the SET and queries return nothing — RLS
fails closed, which is the whole point.

Usage::

    from app.store.pg import tenant_tx

    with tenant_tx(tenant_id) as cur:
        cur.execute("INSERT INTO sessions (...) VALUES (...)")

Pool is created lazily on first use so importing this module from the
benchmark / single-tenant code paths is cheap (no connection attempt).
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator

from app.logging_config import get_logger

log = get_logger(__name__)

_pool = None


def _get_pool():
    global _pool
    if _pool is not None:
        return _pool
    try:
        from psycopg_pool import ConnectionPool
    except ImportError as e:
        raise RuntimeError(
            "psycopg_pool not installed. Run `pip install -e \".[store]\"`."
        ) from e
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise RuntimeError("DATABASE_URL not set")
    _pool = ConnectionPool(
        conninfo=dsn,
        min_size=int(os.environ.get("PG_POOL_MIN", "1")),
        max_size=int(os.environ.get("PG_POOL_MAX", "10")),
        kwargs={"autocommit": False},
    )
    log.info("pg_pool_initialised", min=_pool.min_size, max=_pool.max_size)
    return _pool


@contextmanager
def tenant_tx(tenant_id: str) -> Iterator:
    """Yield a cursor inside a transaction with `app.tenant_id` set.

    Commits on clean exit, rolls back on exception. RLS will hide every
    row whose `tenant_id` does not match `tenant_id`.
    """
    if not tenant_id:
        raise ValueError("tenant_id is required")
    pool = _get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL app.tenant_id = %s", (tenant_id,))
            try:
                yield cur
                conn.commit()
            except Exception:
                conn.rollback()
                raise


@contextmanager
def admin_tx() -> Iterator:
    """Cursor without RLS scoping — for migrations, audit reads, system
    tasks. Caller is responsible for filtering. Avoid in request paths.
    """
    pool = _get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            try:
                yield cur
                conn.commit()
            except Exception:
                conn.rollback()
                raise
