"""Verify that the metrics endpoints expose the names our dashboards rely on."""

from __future__ import annotations

import httpx
import pytest


# Names that the Grafana dashboards in `grafana/dashboards/` query.
ASR_METRIC_NAMES = (
    "asr_session_started_total",
    "asr_session_closed_total",
    "asr_transcription_latency_ms",
    "asr_hallucinations_skipped_total",
    "asr_rate_limited_total",
    "gemini_replies_total",
    "gemini_reply_latency_ms",
)
TTS_METRIC_NAMES = (
    "tts_synthesis_total",
    "tts_synthesis_latency_ms",
    "tts_rate_limited_total",
)


def _exposed_metric_names(text: str) -> set[str]:
    """Parse `# TYPE <name> ...` lines out of Prometheus exposition format."""
    out: set[str] = set()
    for line in text.splitlines():
        if line.startswith("# TYPE "):
            parts = line.split()
            if len(parts) >= 3:
                out.add(parts[2])
    return out


@pytest.mark.parametrize("name", TTS_METRIC_NAMES)
def test_tts_metric_registered(tts_url: str, name: str):
    r = httpx.get(f"{tts_url}/metrics", timeout=5.0)
    assert r.status_code == 200
    assert name in _exposed_metric_names(r.text), (
        f"{name} not in /metrics — dashboards relying on it will be empty"
    )


@pytest.mark.parametrize("name", ASR_METRIC_NAMES)
def test_asr_metric_registered(asr_base_url: str, name: str):
    r = httpx.get(f"{asr_base_url}/metrics", timeout=5.0)
    assert r.status_code == 200
    assert name in _exposed_metric_names(r.text)
