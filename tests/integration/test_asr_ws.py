"""ASR WebSocket integration tests against a running docker-compose stack.

The ASR container needs the whisper-hinglish-ct2 model to fully start, so
on standard CI runners (no GPU, no model) these tests will skip via the
`asr_base_url` fixture. When run against a populated stack they verify
the auth gate fires before any audio is admitted.
"""

from __future__ import annotations

import asyncio
import os

import pytest
import websockets


def _run_async(coro):
    return asyncio.get_event_loop().run_until_complete(coro) if False else asyncio.run(coro)


def test_ws_rejects_missing_subprotocol(asr_ws_url: str):
    if os.environ.get("AUTH_DISABLED", "").lower() in {"1", "true", "yes"}:
        pytest.skip("stack is in AUTH_DISABLED mode; auth gate is bypassed")

    async def _go():
        # No subprotocol, no first-message token → server should close 4401
        # within ~5 s (the auth deadline in app/auth.authenticate_websocket).
        try:
            async with websockets.connect(asr_ws_url, open_timeout=10.0) as ws:
                # Wait for the server to close us out.
                with pytest.raises(websockets.exceptions.ConnectionClosed):
                    await asyncio.wait_for(ws.recv(), timeout=10.0)
        except websockets.exceptions.InvalidStatus as e:
            # Some configurations reject the upgrade outright.
            assert e.response.status_code in (401, 403)

    _run_async(_go())


def test_ws_rejects_bad_token(asr_ws_url: str):
    if os.environ.get("AUTH_DISABLED", "").lower() in {"1", "true", "yes"}:
        pytest.skip("stack is in AUTH_DISABLED mode; bad-token path not exercisable")

    async def _go():
        try:
            async with websockets.connect(
                asr_ws_url,
                subprotocols=["bearer.tx_obviously-fake"],
                open_timeout=10.0,
            ) as ws:
                with pytest.raises(websockets.exceptions.ConnectionClosed) as exc_info:
                    await asyncio.wait_for(ws.recv(), timeout=10.0)
                # 4401 is the auth-failure code defined in app/auth.py.
                assert exc_info.value.code == 4401
        except websockets.exceptions.InvalidStatus as e:
            assert e.response.status_code in (401, 403)

    _run_async(_go())


def test_ws_accepts_valid_token(asr_ws_url: str, api_key: str | None):
    if api_key is None:
        pytest.skip("TRANSCRIBER_API_KEY not set; need a real key for this test")

    async def _go():
        async with websockets.connect(
            asr_ws_url,
            subprotocols=[f"bearer.{api_key}"],
            open_timeout=10.0,
        ) as ws:
            # Send a tiny burst of silence; expect the server to respond
            # with the standard `{"status": "ok", ...}` frame.
            await ws.send(b"\x00\x00" * 1600)  # 100ms of 16-bit silence @16kHz
            msg = await asyncio.wait_for(ws.recv(), timeout=15.0)
            assert "status" in msg

    _run_async(_go())
