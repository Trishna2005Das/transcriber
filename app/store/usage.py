"""Per-tenant usage event emitter.

Single source of truth for billing aggregation. A nightly job (out of
scope here) should ``SUM(quantity) GROUP BY tenant_id, event_type`` for
the last day and push the totals to Stripe Metering / Razorpay.

Event types:
- ``asr_seconds`` — audio actually processed by the ASR model
- ``llm_tokens`` — Gemini input + output tokens
- ``tts_chars``  — characters synthesised
"""

from __future__ import annotations

import json
from typing import Any, Optional

from app.logging_config import get_logger
from app.store.pg import tenant_tx

log = get_logger(__name__)


def emit(
    tenant_id: str,
    event_type: str,
    quantity: float,
    *,
    session_id: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Record a usage event. Failures are logged but never raised."""
    try:
        with tenant_tx(tenant_id) as cur:
            cur.execute(
                "INSERT INTO usage_events "
                "(tenant_id, event_type, quantity, session_id, metadata) "
                "VALUES (%s, %s, %s, %s, %s::jsonb)",
                (
                    tenant_id,
                    event_type,
                    quantity,
                    session_id,
                    json.dumps(metadata or {}),
                ),
            )
    except Exception as e:
        log.warning(
            "usage_emit_failed",
            tenant_id=tenant_id,
            event_type=event_type,
            error=str(e),
        )
