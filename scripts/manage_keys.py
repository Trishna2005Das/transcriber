#!/usr/bin/env python3
"""CLI for the API key store.

Examples::

    # mint a key for a new integration
    python scripts/manage_keys.py issue --name "design-partner-1" --scopes asr,tts

    # list existing keys (prefix only — full plaintext is never recoverable)
    python scripts/manage_keys.py list

    # revoke a key by its 16-char key_id
    python scripts/manage_keys.py revoke --key-id 1a2b3c4d5e6f7g8h
"""

from __future__ import annotations

import argparse
import json
import sys

from app.auth import init_auth_db, issue_key, list_keys, revoke_key


def cmd_issue(args: argparse.Namespace) -> int:
    init_auth_db()
    scopes = [s.strip() for s in args.scopes.split(",") if s.strip()]
    key_id, plaintext = issue_key(name=args.name, scopes=scopes)
    print("=== API key issued ===")
    print(f"key_id : {key_id}")
    print(f"name   : {args.name}")
    print(f"scopes : {','.join(scopes)}")
    print(f"key    : {plaintext}")
    print()
    print("Store this plaintext NOW — it cannot be recovered later.")
    return 0


def cmd_list(_args: argparse.Namespace) -> int:
    print(json.dumps(list_keys(), indent=2, default=str))
    return 0


def cmd_revoke(args: argparse.Namespace) -> int:
    ok = revoke_key(args.key_id)
    print(f"revoked={ok}")
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_issue = sub.add_parser("issue", help="mint a new key")
    p_issue.add_argument("--name", required=True, help="human-readable label")
    p_issue.add_argument(
        "--scopes",
        default="asr,tts",
        help="comma-separated scopes (default: asr,tts)",
    )
    p_issue.set_defaults(func=cmd_issue)

    p_list = sub.add_parser("list", help="list keys (json)")
    p_list.set_defaults(func=cmd_list)

    p_revoke = sub.add_parser("revoke", help="revoke a key by id")
    p_revoke.add_argument("--key-id", required=True)
    p_revoke.set_defaults(func=cmd_revoke)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
