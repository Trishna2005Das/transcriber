"""Prometheus metrics registry.

One place to define every counter and histogram so dashboards can be
written against a stable schema. Call :func:`attach_metrics_endpoint`
from each FastAPI server to expose ``GET /metrics``.

The default histogram buckets target a voice-agent latency budget
(<= 2 s p95 turn end-to-end) so the buckets pay off in the regime
that matters; tweak `LATENCY_BUCKETS` if you operate outside that.
"""

from __future__ import annotations

from fastapi import APIRouter, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)

REGISTRY = CollectorRegistry()

LATENCY_BUCKETS = (
    25, 50, 100, 200, 300, 500, 750,
    1000, 1500, 2000, 3000, 5000, 10000,
)

# --- ASR ---------------------------------------------------------------------
asr_session_started_total = Counter(
    "asr_session_started_total",
    "Number of ASR WebSocket sessions opened",
    ["key_id"],
    registry=REGISTRY,
)
asr_session_closed_total = Counter(
    "asr_session_closed_total",
    "Number of ASR WebSocket sessions closed",
    ["key_id", "reason"],
    registry=REGISTRY,
)
asr_transcription_latency_ms = Histogram(
    "asr_transcription_latency_ms",
    "Latency of a single batch_transcribe call",
    ["key_id"],
    buckets=LATENCY_BUCKETS,
    registry=REGISTRY,
)
asr_hallucinations_skipped_total = Counter(
    "asr_hallucinations_skipped_total",
    "Decodes dropped by the hallucination filter",
    ["key_id"],
    registry=REGISTRY,
)
asr_rate_limited_total = Counter(
    "asr_rate_limited_total",
    "Inbound frames dropped by the per-key rate limiter",
    ["key_id"],
    registry=REGISTRY,
)

# --- LLM ---------------------------------------------------------------------
gemini_reply_latency_ms = Histogram(
    "gemini_reply_latency_ms",
    "Round-trip latency of generate_content() to Gemini",
    ["model", "status"],
    buckets=LATENCY_BUCKETS,
    registry=REGISTRY,
)
gemini_replies_total = Counter(
    "gemini_replies_total",
    "Replies emitted (or attempted) by Gemini",
    ["model", "status"],
    registry=REGISTRY,
)

# --- TTS ---------------------------------------------------------------------
tts_synthesis_latency_ms = Histogram(
    "tts_synthesis_latency_ms",
    "Time to synthesise a single TTS reply",
    ["key_id"],
    buckets=LATENCY_BUCKETS,
    registry=REGISTRY,
)
tts_synthesis_total = Counter(
    "tts_synthesis_total",
    "TTS synthesis requests",
    ["key_id", "status"],
    registry=REGISTRY,
)
tts_rate_limited_total = Counter(
    "tts_rate_limited_total",
    "TTS requests rejected by the per-key rate limiter",
    ["key_id"],
    registry=REGISTRY,
)


def attach_metrics_endpoint(app) -> None:
    """Mount ``GET /metrics`` on the given FastAPI app.

    No auth on /metrics — Prometheus scrapes are server-to-server inside the
    private network. If the service is publicly exposed, run a reverse proxy
    that hides /metrics from the public path or move scraping to a sidecar.
    """
    router = APIRouter()

    @router.get("/metrics")
    async def metrics() -> Response:
        data = generate_latest(REGISTRY)
        return Response(content=data, media_type=CONTENT_TYPE_LATEST)

    app.include_router(router)
