"""Integration test harness.

Targets a running docker-compose stack (`docker/docker-compose.yml`).
Tests inside this folder are skipped unless `INTEGRATION=1`. Each
service-bound test additionally probes the relevant endpoint and skips
if it's unreachable, so a partial stack (e.g. TTS-only on a CI runner
without GPU) still yields meaningful coverage instead of a wall of
failures.

CI brings the stack up via the `docker compose -f
docker/docker-compose.yml up -d` step in `.github/workflows/ci.yml`.

Env knobs:
    INTEGRATION=1               required; skip otherwise
    ASR_BASE_URL=http://...     defaults to http://127.0.0.1:8000
    TTS_BASE_URL=http://...     defaults to http://127.0.0.1:8001
    TRANSCRIBER_API_KEY=tx_...  optional; if unset, tests assume
                                AUTH_DISABLED is set on the stack
    INTEGRATION_TIMEOUT_S=60    seconds to wait for each service
"""

from __future__ import annotations

import os
import socket
import time
from urllib.parse import urlparse

import httpx
import pytest

# Skip the entire folder unless explicitly opted in.
if not os.environ.get("INTEGRATION"):
    collect_ignore_glob = ["test_*.py"]

DEFAULT_TIMEOUT_S = float(os.environ.get("INTEGRATION_TIMEOUT_S", "60"))


def _wait_for_tcp(host: str, port: int, timeout_s: float) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=2.0):
                return True
        except (OSError, socket.timeout):
            time.sleep(1.0)
    return False


def _wait_for_http(url: str, path: str, timeout_s: float) -> bool:
    deadline = time.monotonic() + timeout_s
    with httpx.Client(timeout=2.0) as client:
        while time.monotonic() < deadline:
            try:
                r = client.get(url.rstrip("/") + path)
                if r.status_code < 500:
                    return True
            except httpx.HTTPError:
                pass
            time.sleep(1.0)
    return False


@pytest.fixture(scope="session")
def tts_url() -> str:
    url = os.environ.get("TTS_BASE_URL", "http://127.0.0.1:8001")
    parsed = urlparse(url)
    if not _wait_for_tcp(parsed.hostname or "127.0.0.1", parsed.port or 8001, DEFAULT_TIMEOUT_S):
        pytest.skip(f"TTS not reachable at {url} (skipping integration test)")
    if not _wait_for_http(url, "/health", DEFAULT_TIMEOUT_S):
        pytest.skip(f"TTS at {url} did not become healthy within {DEFAULT_TIMEOUT_S}s")
    return url


@pytest.fixture(scope="session")
def asr_base_url() -> str:
    url = os.environ.get("ASR_BASE_URL", "http://127.0.0.1:8000")
    parsed = urlparse(url)
    if not _wait_for_tcp(parsed.hostname or "127.0.0.1", parsed.port or 8000, DEFAULT_TIMEOUT_S):
        pytest.skip(f"ASR not reachable at {url} (skipping integration test)")
    if not _wait_for_http(url, "/metrics", DEFAULT_TIMEOUT_S):
        pytest.skip(f"ASR at {url} did not expose /metrics within {DEFAULT_TIMEOUT_S}s")
    return url


@pytest.fixture(scope="session")
def asr_ws_url(asr_base_url: str) -> str:
    return asr_base_url.replace("http://", "ws://").replace("https://", "wss://") + "/ws/live"


@pytest.fixture(scope="session")
def api_key() -> str | None:
    """Plaintext API key. None means the stack is in AUTH_DISABLED mode."""
    return os.environ.get("TRANSCRIBER_API_KEY")


@pytest.fixture
def auth_headers(api_key: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}
