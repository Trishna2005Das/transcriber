"""Smoke tests for app/db.py: schema, append-only update, retention, migration."""

from __future__ import annotations

import importlib
import os
import sqlite3
import sys
import time

import pytest


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    p = tmp_path / "sessions.db"
    monkeypatch.setenv("SESSIONS_DB", str(p))
    # Force re-import so module-level DB_PATH picks up the env override.
    if "app.db" in sys.modules:
        importlib.reload(sys.modules["app.db"])
    return str(p)


def _module():
    import app.db as db
    return db


def test_init_creates_schema(db_path):
    db = _module()
    db.init_db()
    with sqlite3.connect(db_path) as conn:
        names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"sessions", "messages"} <= names


def test_create_get_update_round_trip(db_path):
    db = _module()
    db.init_db()
    sid = db.create_session()
    assert db.get_session(sid) == []

    conversation = [
        {"role": "assistant", "content": "Hi"},
        {"role": "user", "content": "Hey"},
    ]
    db.update_session(sid, conversation)
    assert db.get_session(sid) == conversation

    # Appending should be additive, not duplicating earlier messages.
    conversation.append({"role": "assistant", "content": "How are you?"})
    db.update_session(sid, conversation)
    assert db.get_session(sid) == conversation

    with sqlite3.connect(db_path) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM messages WHERE session_id = ?", (sid,)
        ).fetchone()[0]
    assert count == 3


def test_prune_old_sessions(db_path):
    db = _module()
    db.init_db()
    sid = db.create_session()
    db.update_session(sid, [{"role": "user", "content": "hi"}])
    # Manually back-date the session by a year.
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "UPDATE sessions SET last_active_at = datetime('now', '-365 days') "
            "WHERE session_id = ?",
            (sid,),
        )
        conn.commit()
    removed = db.prune_old_sessions(days=30)
    assert removed == 1
    assert db.get_session(sid) == []  # cascade removed messages


def test_migration_from_legacy_blob(db_path):
    # Seed an old-shape sessions table first.
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT UNIQUE,
                conversation_text TEXT,
                created_at TIMESTAMP
            )
            """
        )
        conn.execute(
            "INSERT INTO sessions (session_id, conversation_text, created_at) VALUES (?, ?, datetime('now'))",
            ("legacy-1", '[{"role":"user","content":"hello"},{"role":"assistant","content":"hi"}]'),
        )
        conn.commit()

    db = _module()
    # init_db detects the legacy column and migrates rows into `messages`.
    db.init_db()
    assert db.get_session("legacy-1") == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi"},
    ]
