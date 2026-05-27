"""API key authentication for the ASR and TTS services.

One key per integration (not per end-user — JWT/OAuth is Phase 2). Keys
are stored as argon2id hashes in the same SQLite DB used for sessions,
in a separate `api_keys` table.

Usage::

    from fastapi import Depends
    from app.auth import require_api_key

    @app.post("/speak")
    async def speak(req: SpeakRequest, key: ApiKey = Depends(require_api_key())):
        ...

WebSocket auth is handled separately via :func:`authenticate_websocket`
because Starlette's `Depends` doesn't fire `WebSocketDisconnect` cleanly
on raised HTTP exceptions for upgrades.

Bypassing auth in dev: set ``AUTH_DISABLED=true``. Logs will warn loudly.
"""

from __future__ import annotations

import os
import secrets
import sqlite3
import time
from dataclasses import dataclass
from typing import Iterable, Optional

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHash, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.db import DB_PATH
from app.logging_config import bind, get_logger

log = get_logger(__name__)
_hasher = PasswordHasher()
_bearer_scheme = HTTPBearer(auto_error=False)

# Plaintext key format: `tx_<32-url-safe-chars>` — easy to spot in logs/PR
# diffs so accidental commits get flagged by secret scanners.
_KEY_PREFIX = "tx_"
_KEY_RANDOM_BYTES = 24


@dataclass(frozen=True)
class ApiKey:
    key_id: str
    name: str
    scopes: tuple[str, ...]


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_auth_db() -> None:
    conn = _connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS api_keys (
                key_id        TEXT PRIMARY KEY,
                key_hash      TEXT NOT NULL,
                key_prefix    TEXT NOT NULL,  -- first 8 chars after `tx_`, for display
                name          TEXT NOT NULL,
                scopes        TEXT NOT NULL,  -- comma-separated
                created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_used_at  TIMESTAMP,
                revoked_at    TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_api_keys_prefix
                ON api_keys(key_prefix);
            """
        )
        conn.commit()
    finally:
        conn.close()


def issue_key(name: str, scopes: Iterable[str] = ("asr", "tts")) -> tuple[str, str]:
    """Mint a new key. Returns ``(key_id, plaintext_key)``.

    Only the caller sees the plaintext — store it yourself. The DB never
    sees plaintext, only argon2id(plaintext).
    """
    init_auth_db()
    raw = secrets.token_urlsafe(_KEY_RANDOM_BYTES)
    plain = f"{_KEY_PREFIX}{raw}"
    key_id = secrets.token_hex(8)
    digest = _hasher.hash(plain)
    prefix = raw[:8]
    scope_csv = ",".join(sorted(set(scopes)))

    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO api_keys (key_id, key_hash, key_prefix, name, scopes) "
            "VALUES (?, ?, ?, ?, ?)",
            (key_id, digest, prefix, name, scope_csv),
        )
        conn.commit()
    finally:
        conn.close()
    log.info("api_key_issued", key_id=key_id, name=name, scopes=scope_csv, prefix=prefix)
    return key_id, plain


def revoke_key(key_id: str) -> bool:
    conn = _connect()
    try:
        cur = conn.execute(
            "UPDATE api_keys SET revoked_at = CURRENT_TIMESTAMP "
            "WHERE key_id = ? AND revoked_at IS NULL",
            (key_id,),
        )
        conn.commit()
    finally:
        conn.close()
    revoked = cur.rowcount > 0
    log.info("api_key_revoked", key_id=key_id, success=revoked)
    return revoked


def list_keys() -> list[dict]:
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT key_id, key_prefix, name, scopes, created_at, last_used_at, revoked_at "
            "FROM api_keys ORDER BY created_at DESC"
        ).fetchall()
    finally:
        conn.close()
    return [
        {
            "key_id": r[0],
            "key_prefix": f"{_KEY_PREFIX}{r[1]}…",
            "name": r[2],
            "scopes": r[3].split(",") if r[3] else [],
            "created_at": r[4],
            "last_used_at": r[5],
            "revoked": r[6] is not None,
        }
        for r in rows
    ]


def _verify_plaintext(plain: str) -> Optional[ApiKey]:
    """Return the matching ApiKey or None. Constant-ish work per call —
    we still iterate all active rows, but argon2 verify dominates so
    that's acceptable for low-volume Phase 1 deployments."""
    if not plain or not plain.startswith(_KEY_PREFIX):
        return None
    prefix = plain[len(_KEY_PREFIX):][:8]
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT key_id, key_hash, name, scopes FROM api_keys "
            "WHERE key_prefix = ? AND revoked_at IS NULL",
            (prefix,),
        ).fetchall()
    finally:
        conn.close()

    for key_id, key_hash, name, scopes_csv in rows:
        try:
            if _hasher.verify(key_hash, plain):
                _touch_last_used(key_id)
                return ApiKey(
                    key_id=key_id,
                    name=name,
                    scopes=tuple(scopes_csv.split(",")) if scopes_csv else (),
                )
        except (VerifyMismatchError, InvalidHash):
            continue
    return None


def _touch_last_used(key_id: str) -> None:
    conn = _connect()
    try:
        conn.execute(
            "UPDATE api_keys SET last_used_at = CURRENT_TIMESTAMP WHERE key_id = ?",
            (key_id,),
        )
        conn.commit()
    finally:
        conn.close()


def _auth_disabled() -> bool:
    return os.environ.get("AUTH_DISABLED", "").lower() in {"1", "true", "yes"}


def require_api_key(scope: Optional[str] = None):
    """FastAPI dependency factory. Pass a scope to enforce it."""

    async def _dep(
        request: Request,
        creds: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    ) -> ApiKey:
        if _auth_disabled():
            log.warning("auth_disabled_dev_only", path=request.url.path)
            return ApiKey(key_id="dev", name="dev", scopes=("asr", "tts"))

        if creds is None or creds.scheme.lower() != "bearer" or not creds.credentials:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="missing bearer token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        key = _verify_plaintext(creds.credentials)
        if key is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="invalid or revoked api key",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if scope and scope not in key.scopes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"key missing required scope: {scope}",
            )
        bind(key_id=key.key_id)
        return key

    return _dep


async def authenticate_websocket(websocket, scope: Optional[str] = None) -> Optional[ApiKey]:
    """Authenticate a WebSocket. Returns the validated key, or closes
    the connection with code 4401 and returns None.

    Token sources, in priority order:
      1. Sec-WebSocket-Protocol subprotocol entry `bearer.<token>`
         (preserves the standard scheme; doesn't show up in URL logs).
      2. First text message ``{"type":"auth","token":"tx_..."}`` —
         enforced within 5 s of connect.
    """
    if _auth_disabled():
        await websocket.accept()
        return ApiKey(key_id="dev", name="dev", scopes=("asr", "tts"))

    token: Optional[str] = None
    chosen_subprotocol: Optional[str] = None
    for proto in websocket.scope.get("subprotocols", []) or []:
        if proto.startswith("bearer."):
            token = proto[len("bearer."):]
            chosen_subprotocol = proto
            break

    if token is None:
        # Accept first, then wait for the auth message with a tight deadline.
        await websocket.accept()
        try:
            import asyncio
            import json as _json

            raw = await asyncio.wait_for(websocket.receive_text(), timeout=5.0)
            payload = _json.loads(raw)
            if payload.get("type") == "auth" and isinstance(payload.get("token"), str):
                token = payload["token"]
        except (asyncio.TimeoutError, ValueError):
            await websocket.close(code=4401, reason="auth timeout")
            log.warning("ws_auth_timeout")
            return None
        except Exception as e:
            await websocket.close(code=4401, reason="auth error")
            log.warning("ws_auth_error", error=str(e))
            return None
    else:
        await websocket.accept(subprotocol=chosen_subprotocol)

    key = _verify_plaintext(token) if token else None
    if key is None:
        await websocket.close(code=4401, reason="invalid api key")
        log.warning("ws_auth_invalid_key")
        return None
    if scope and scope not in key.scopes:
        await websocket.close(code=4403, reason="missing scope")
        log.warning("ws_auth_missing_scope", scope=scope, key_id=key.key_id)
        return None
    bind(key_id=key.key_id)
    return key


# ---------------------------------------------------------------------------
# Simple in-process token-bucket rate limiter (per key).
#
# Phase 1 only — multi-process / multi-worker deployments will need Redis;
# the Phase 2 plan introduces it for the same reason. The bucket is keyed
# on key_id so anonymous traffic shares one bucket (in dev only).
# ---------------------------------------------------------------------------


class TokenBucket:
    __slots__ = ("capacity", "refill_per_sec", "_buckets")

    def __init__(self, capacity: int, refill_per_sec: float):
        self.capacity = capacity
        self.refill_per_sec = refill_per_sec
        self._buckets: dict[str, tuple[float, float]] = {}

    def take(self, key: str, cost: float = 1.0) -> bool:
        now = time.monotonic()
        tokens, last = self._buckets.get(key, (float(self.capacity), now))
        tokens = min(self.capacity, tokens + (now - last) * self.refill_per_sec)
        if tokens < cost:
            self._buckets[key] = (tokens, now)
            return False
        tokens -= cost
        self._buckets[key] = (tokens, now)
        return True


_GLOBAL_BUCKETS: dict[str, TokenBucket] = {}


def get_bucket(name: str, capacity: int, refill_per_sec: float) -> TokenBucket:
    if name not in _GLOBAL_BUCKETS:
        _GLOBAL_BUCKETS[name] = TokenBucket(capacity, refill_per_sec)
    return _GLOBAL_BUCKETS[name]
