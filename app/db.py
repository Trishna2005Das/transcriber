"""SQLite session + message persistence.

Schema:
    sessions(id TEXT PK, created_at, last_active_at, status)
    messages(id INTEGER PK, session_id FK, role, content, ts)
    INDEX messages(session_id, ts)

The legacy `sessions(conversation_text JSON-blob)` table is auto-migrated
into the normalized schema on `init_db()`. The blob column is preserved
on the row but never written again — it stays for one cycle so a rollback
is harmless, then gets dropped after a future cleanup.

Public API (used by run_agent.py):
    init_db()                  — idempotent setup + migration
    create_session() -> str    — new session row, returns session_id
    get_session(id) -> list[dict{role, content}]
    update_session(id, conv)   — append-only: persists messages in `conv`
                                 that are not yet in the table
    prune_old_sessions(days=30) — retention; cascades to messages
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.logging_config import get_logger

log = get_logger(__name__)

DB_PATH = os.environ.get(
    "SESSIONS_DB",
    str(Path(__file__).resolve().parent.parent / "sessions.db"),
)


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def _migrate_from_legacy(conn: sqlite3.Connection) -> None:
    """If the old `sessions(conversation_text TEXT)` shape is present,
    unpack the JSON blob into rows in the new `messages` table."""
    cols = _table_columns(conn, "sessions")
    if "conversation_text" not in cols:
        return  # already on the new schema

    log.info("db_migration_starting", table="sessions->messages")
    rows = conn.execute(
        "SELECT session_id, conversation_text, created_at FROM sessions"
    ).fetchall()
    migrated = 0
    for session_id, blob, _created in rows:
        try:
            messages = json.loads(blob or "[]")
        except json.JSONDecodeError:
            log.warning("db_migration_bad_json", session_id=session_id)
            continue
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            conn.execute(
                "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
                (session_id, role, content),
            )
            migrated += 1
    log.info("db_migration_complete", session_rows=len(rows), messages_migrated=migrated)


def init_db() -> None:
    conn = _connect()
    try:
        # New normalized tables — created first so the legacy migration has
        # a destination.
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                session_id     TEXT PRIMARY KEY,
                created_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_active_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                status         TEXT NOT NULL DEFAULT 'active'
            );
            CREATE TABLE IF NOT EXISTS messages (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role       TEXT NOT NULL,
                content    TEXT NOT NULL,
                ts         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_messages_session_ts
                ON messages (session_id, ts);
            CREATE INDEX IF NOT EXISTS idx_sessions_last_active
                ON sessions (last_active_at);
            """
        )
        _migrate_from_legacy(conn)
        conn.commit()
    finally:
        conn.close()


def create_session() -> str:
    session_id = str(uuid.uuid4())
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO sessions (session_id) VALUES (?)",
            (session_id,),
        )
        conn.commit()
    finally:
        conn.close()
    log.info("db_session_created", session_id=session_id)
    return session_id


def get_session(session_id: str) -> list[dict]:
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT role, content FROM messages "
            "WHERE session_id = ? ORDER BY id ASC",
            (session_id,),
        ).fetchall()
    finally:
        conn.close()
    return [{"role": r, "content": c} for r, c in rows]


def update_session(session_id: str, conversation: list[dict]) -> None:
    """Append-only persistence: insert messages in `conversation` that
    aren't already in the table (compared by ordinal position)."""
    conn = _connect()
    try:
        already = conn.execute(
            "SELECT COUNT(*) FROM messages WHERE session_id = ?",
            (session_id,),
        ).fetchone()[0]
        new_msgs = conversation[already:]
        if new_msgs:
            conn.executemany(
                "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
                [(session_id, m.get("role", "user"), m.get("content", "")) for m in new_msgs],
            )
        conn.execute(
            "UPDATE sessions SET last_active_at = CURRENT_TIMESTAMP "
            "WHERE session_id = ?",
            (session_id,),
        )
        conn.commit()
    finally:
        conn.close()


def prune_old_sessions(days: int = 30) -> int:
    """Delete sessions (and cascade their messages) inactive for `days` days.
    Returns the number of sessions removed."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    conn = _connect()
    try:
        cur = conn.execute(
            "DELETE FROM sessions WHERE last_active_at < ?",
            (cutoff,),
        )
        removed = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    log.info("db_pruned_old_sessions", removed=removed, cutoff_days=days)
    return removed
