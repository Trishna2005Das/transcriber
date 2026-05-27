"""TTS service integration tests against a running docker-compose stack."""

from __future__ import annotations

import os

import httpx
import pytest


def test_health(tts_url: str):
    r = httpx.get(f"{tts_url}/health", timeout=5.0)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert "model" in body


def test_metrics_endpoint_exposes_prometheus_format(tts_url: str):
    r = httpx.get(f"{tts_url}/metrics", timeout=5.0)
    assert r.status_code == 200
    text = r.text
    # Prometheus exposition format uses HELP/TYPE comment lines.
    assert "# HELP" in text
    assert "# TYPE" in text
    # Our metric names from app/metrics.py should be visible.
    assert "tts_synthesis_total" in text


def test_speak_unauthenticated_returns_401(tts_url: str):
    if os.environ.get("TRANSCRIBER_API_KEY") is None and os.environ.get(
        "AUTH_DISABLED", ""
    ).lower() in {"1", "true", "yes"}:
        pytest.skip("stack is in AUTH_DISABLED mode; 401 path not exercisable")
    r = httpx.post(
        f"{tts_url}/speak",
        json={"text": "hello"},
        timeout=10.0,
    )
    assert r.status_code == 401, r.text


def test_speak_with_invalid_key_returns_401(tts_url: str):
    if os.environ.get("AUTH_DISABLED", "").lower() in {"1", "true", "yes"}:
        pytest.skip("stack is in AUTH_DISABLED mode; bad-key path not exercisable")
    r = httpx.post(
        f"{tts_url}/speak",
        json={"text": "hello"},
        headers={"Authorization": "Bearer tx_definitely-not-a-real-key"},
        timeout=10.0,
    )
    assert r.status_code == 401, r.text


def test_speak_with_valid_key_returns_audio(tts_url: str, auth_headers: dict[str, str]):
    r = httpx.post(
        f"{tts_url}/speak",
        json={"text": "hello world"},
        headers=auth_headers,
        timeout=30.0,
    )
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("audio/wav")
    # WAV files start with RIFF magic.
    assert r.content[:4] == b"RIFF", "response is not a WAV file"


def test_speak_rejects_oversize_text(tts_url: str, auth_headers: dict[str, str]):
    too_long = "x" * 10_000
    r = httpx.post(
        f"{tts_url}/speak",
        json={"text": too_long},
        headers=auth_headers,
        timeout=10.0,
    )
    # 422 is FastAPI pydantic validation; 400 if our handler caught it.
    assert r.status_code in (400, 422), r.text


def test_speak_rejects_control_chars(tts_url: str, auth_headers: dict[str, str]):
    r = httpx.post(
        f"{tts_url}/speak",
        json={"text": "hello\x00world"},
        headers=auth_headers,
        timeout=10.0,
    )
    assert r.status_code == 400, r.text
