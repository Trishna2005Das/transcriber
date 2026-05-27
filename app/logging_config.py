"""Structured logging configuration.

Call `configure_logging()` once at process start (server entry points,
agent entry point). After that, every module can do::

    from app.logging_config import get_logger
    log = get_logger(__name__)
    log.info("asr_transcription", session_id=sid, latency_ms=42, text=...)

Output format defaults to JSON. Set `LOG_FORMAT=console` for a human-readable
dev format, or `LOG_LEVEL=DEBUG` for verbosity.
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any

import structlog

_configured = False


def configure_logging(level: str | None = None, fmt: str | None = None) -> None:
    """Idempotent — safe to call multiple times."""
    global _configured
    if _configured:
        return

    log_level = (level or os.environ.get("LOG_LEVEL") or "INFO").upper()
    log_format = (fmt or os.environ.get("LOG_FORMAT") or "json").lower()

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, log_level, logging.INFO),
    )

    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    if log_format == "console":
        renderer: Any = structlog.dev.ConsoleRenderer(colors=sys.stdout.isatty())
    else:
        renderer = structlog.processors.JSONRenderer()

    structlog.configure(
        processors=[*shared_processors, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, log_level, logging.INFO)
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
    _configured = True


def get_logger(name: str | None = None) -> Any:
    """Return a structlog BoundLogger. Configures lazily if not done yet."""
    if not _configured:
        configure_logging()
    return structlog.get_logger(name)


def bind(**kwargs: Any) -> None:
    """Bind key/values to the current contextvar context (e.g. session_id)."""
    if not _configured:
        configure_logging()
    structlog.contextvars.bind_contextvars(**kwargs)


def unbind(*keys: str) -> None:
    if not _configured:
        configure_logging()
    structlog.contextvars.unbind_contextvars(*keys)


def clear() -> None:
    if not _configured:
        configure_logging()
    structlog.contextvars.clear_contextvars()
