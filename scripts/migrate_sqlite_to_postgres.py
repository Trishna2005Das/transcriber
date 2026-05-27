#!/usr/bin/env python3
"""One-shot migration: read the Phase 1 SQLite database (sessions +
messages + api_keys) and write it into a freshly-initialised Postgres
under a single "default" tenant.

Runbook §PRODUCT-2.2 explicitly calls for a one-shot Python script
rather than an ORM that pretends to support both backends. This is it.

Usage::

    SESSIONS_DB=./sessions.db \\
    DATABASE_URL=postgresql://... \\
    DEFAULT_TENANT_SLUG=trishna-dev \\
        python scripts/migrate_sqlite_to_postgres.py

The script is idempotent only in the trivial sense (re-runs error out
on PK conflicts). Run once, archive the SQLite file, and stop pointing
at it.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import uuid
from pathlib import Path


def _open_pg():
    try:
        import psycopg
    except ImportError:
        sys.exit("psycopg not installed. Install: pip install -e \".[store]\"")
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        sys.exit("DATABASE_URL not set")
    return psycopg.connect(dsn, autocommit=False)


def _open_sqlite() -> sqlite3.Connection:
    path = os.environ.get(
        "SESSIONS_DB",
        str(Path(__file__).resolve().parent.parent / "sessions.db"),
    )
    if not Path(path).is_file():
        sys.exit(f"SQLite DB not found at {path}")
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_default_tenant(pg, slug: str) -> str:
    with pg.cursor() as cur:
        cur.execute("SELECT id FROM tenants WHERE slug = %s", (slug,))
        row = cur.fetchone()
        if row:
            return str(row[0])
        tenant_id = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO tenants (id, slug, plan, status) "
            "VALUES (%s, %s, 'free', 'active')",
            (tenant_id, slug),
        )
        return tenant_id


def migrate_api_keys(sqlite, pg, tenant_id: str) -> int:
    rows = sqlite.execute(
        "SELECT key_id, key_hash, key_prefix, name, scopes, created_at, "
        "last_used_at, revoked_at FROM api_keys"
    ).fetchall()
    n = 0
    with pg.cursor() as cur:
        for r in rows:
            scopes = [s for s in (r["scopes"] or "").split(",") if s]
            cur.execute(
                "INSERT INTO api_keys (id, tenant_id, key_hash, key_prefix, "
                "name, scopes, created_at, last_used_at, revoked_at) "
                "VALUES (gen_random_uuid(), %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    tenant_id,
                    r["key_hash"],
                    r["key_prefix"],
                    r["name"],
                    scopes,
                    r["created_at"],
                    r["last_used_at"],
                    r["revoked_at"],
                ),
            )
            n += 1
    return n


def migrate_sessions_and_messages(sqlite, pg, tenant_id: str) -> tuple[int, int]:
    sessions = sqlite.execute(
        "SELECT session_id, created_at, last_active_at, status FROM sessions"
    ).fetchall()
    sess_n = 0
    msg_n = 0
    with pg.cursor() as cur:
        for s in sessions:
            new_session_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO sessions (id, tenant_id, started_at, ended_at, status) "
                "VALUES (%s, %s, %s, %s, %s)",
                (
                    new_session_id,
                    tenant_id,
                    s["created_at"],
                    s["last_active_at"],
                    "completed" if s["status"] == "active" else s["status"],
                ),
            )
            sess_n += 1
            messages = sqlite.execute(
                "SELECT role, content, ts FROM messages WHERE session_id = ? ORDER BY id",
                (s["session_id"],),
            ).fetchall()
            for m in messages:
                cur.execute(
                    "INSERT INTO messages (session_id, tenant_id, role, content, ts) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (new_session_id, tenant_id, m["role"], m["content"], m["ts"]),
                )
                msg_n += 1
    return sess_n, msg_n


def main() -> int:
    slug = os.environ.get("DEFAULT_TENANT_SLUG", "default")
    sqlite = _open_sqlite()
    pg = _open_pg()
    try:
        tenant_id = ensure_default_tenant(pg, slug)
        print(f"default tenant: {slug} ({tenant_id})")

        keys = migrate_api_keys(sqlite, pg, tenant_id)
        sessions, messages = migrate_sessions_and_messages(sqlite, pg, tenant_id)
        pg.commit()
        print(
            f"migrated: api_keys={keys}  sessions={sessions}  messages={messages}"
        )
    except Exception:
        pg.rollback()
        raise
    finally:
        sqlite.close()
        pg.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
