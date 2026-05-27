#!/usr/bin/env python3
"""Minimal forward-only Postgres migration runner.

Applies `.sql` files in lexicographic order from `db/migrations/`,
tracking applied versions in a `schema_migrations` table. No down-
migrations (drop-and-rebuild is cheaper for Phase 2 dev; switch to
Alembic before customer data lands).

Usage::

    DATABASE_URL=postgresql://transcriber:transcriber@localhost:5432/transcriber \
        python db/migrate.py up

    DATABASE_URL=... python db/migrate.py status
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parent / "migrations"


def _connect():
    try:
        import psycopg
    except ImportError:
        sys.exit(
            "psycopg not installed. Install the Phase 2 store extra:\n"
            "  pip install -e \".[store]\""
        )
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        sys.exit("DATABASE_URL not set")
    return psycopg.connect(dsn)


def ensure_table(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version    TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        conn.commit()


def applied_versions(conn) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT version FROM schema_migrations")
        return {row[0] for row in cur.fetchall()}


def pending(conn) -> list[Path]:
    files = sorted(p for p in MIGRATIONS.glob("*.sql"))
    applied = applied_versions(conn)
    return [p for p in files if p.name not in applied]


def cmd_up(_args: argparse.Namespace) -> int:
    conn = _connect()
    try:
        ensure_table(conn)
        for migration in pending(conn):
            print(f"applying {migration.name}")
            sql = migration.read_text()
            with conn.cursor() as cur:
                cur.execute(sql)
                cur.execute(
                    "INSERT INTO schema_migrations (version) VALUES (%s)",
                    (migration.name,),
                )
            conn.commit()
            print(f"  ok {migration.name}")
        print("up to date")
        return 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def cmd_status(_args: argparse.Namespace) -> int:
    conn = _connect()
    try:
        ensure_table(conn)
        applied = applied_versions(conn)
        files = sorted(p.name for p in MIGRATIONS.glob("*.sql"))
        for name in files:
            mark = "✓" if name in applied else "·"
            print(f"  {mark} {name}")
        missing_files = applied - set(files)
        if missing_files:
            print()
            print("WARNING: migrations recorded as applied but no SQL file:")
            for m in sorted(missing_files):
                print(f"  ? {m}")
        return 0
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_up = sub.add_parser("up", help="apply pending migrations")
    p_up.set_defaults(func=cmd_up)
    p_status = sub.add_parser("status", help="show applied vs pending")
    p_status.set_defaults(func=cmd_status)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
