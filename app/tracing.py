"""Optional OpenTelemetry tracing.

This module is a no-op unless the `obs` extra is installed AND a tracing
exporter is configured (the standard ``OTEL_TRACES_EXPORTER`` env var
takes ``otlp`` / ``console`` / ``none``; default ``none``).

Typical production setup::

    pip install -e ".[obs]"
    export OTEL_SERVICE_NAME=transcriber-asr
    export OTEL_TRACES_EXPORTER=otlp
    export OTEL_EXPORTER_OTLP_ENDPOINT=http://tempo:4317

This lets us trace one full agent turn (mic → ASR → Gemini → TTS) without
forcing the deps onto teams that don't run a backend yet.
"""

from __future__ import annotations

import os

from app.logging_config import get_logger

log = get_logger(__name__)


def setup_tracing(service_name: str, app=None) -> None:
    exporter = os.environ.get("OTEL_TRACES_EXPORTER", "none").lower()
    if exporter in {"", "none"}:
        log.debug("tracing_disabled", service=service_name)
        return

    try:
        from opentelemetry import trace
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
    except ImportError:
        log.warning(
            "tracing_extras_not_installed",
            hint="install with: pip install -e \".[obs]\"",
        )
        return

    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))

    if exporter == "console":
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
    elif exporter == "otlp":
        try:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        except ImportError:
            log.warning("otlp_exporter_unavailable")
            return
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    else:
        log.warning("tracing_unknown_exporter", exporter=exporter)
        return

    trace.set_tracer_provider(provider)
    if app is not None:
        FastAPIInstrumentor.instrument_app(app)
    log.info("tracing_enabled", service=service_name, exporter=exporter)
