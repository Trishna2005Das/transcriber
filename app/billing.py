"""Usage aggregation + provider stubs (Stripe Metering, Razorpay).

Phase 2 §PRODUCT-2.4. `usage_events` (see `db/migrations/0001_initial_schema.sql`)
is the source of truth; a nightly job pushes per-tenant totals to the
billing provider. This module is the seam — the live integration goes
where the NotImplementedError lives now.

Pricing decisions, INR vs USD splits, and free-tier cut-off policy are
[YOU] items per the runbook; this code only does the mechanical part.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.logging_config import get_logger
from app.store.pg import admin_tx

log = get_logger(__name__)


def aggregate_usage(
    since: datetime,
    until: Optional[datetime] = None,
) -> list[dict]:
    """Return `[{tenant_id, event_type, total_quantity}, ...]` for the window.

    Reads via `admin_tx()` — cross-tenant by design, callers must filter
    or push downstream without leaking aggregates between tenants.
    """
    until = until or datetime.now(timezone.utc)
    with admin_tx() as cur:
        cur.execute(
            """
            SELECT tenant_id, event_type, SUM(quantity) AS total
              FROM usage_events
             WHERE occurred_at >= %s AND occurred_at < %s
          GROUP BY tenant_id, event_type
          ORDER BY tenant_id, event_type
            """,
            (since, until),
        )
        return [
            {"tenant_id": str(r[0]), "event_type": r[1], "total_quantity": float(r[2])}
            for r in cur.fetchall()
        ]


def push_to_stripe_meters(aggregates: list[dict]) -> int:
    """Push aggregated usage to Stripe Meters. Returns count pushed.

    Stub. Wire up by setting `STRIPE_API_KEY` and mapping `event_type`
    to your Stripe meter event names.
    """
    api_key = os.environ.get("STRIPE_API_KEY")
    if not api_key:
        log.warning("stripe_not_configured", count=len(aggregates))
        return 0
    raise NotImplementedError(
        "Stripe Meters wiring is a stub. "
        "Implement once STRIPE_API_KEY is provisioned and meters are defined."
    )


def push_to_razorpay(aggregates: list[dict]) -> int:
    """Push aggregated usage to Razorpay for INR invoicing. Stub."""
    api_key = os.environ.get("RAZORPAY_KEY_ID")
    if not api_key:
        log.warning("razorpay_not_configured", count=len(aggregates))
        return 0
    raise NotImplementedError(
        "Razorpay wiring is a stub. Required for INR + GST invoicing."
    )


def run_daily_aggregation() -> dict:
    """Convenience entry point for a cron job."""
    until = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    since = until - timedelta(days=1)
    rows = aggregate_usage(since, until)
    log.info("usage_aggregation_done", window_start=since, window_end=until, rows=len(rows))
    pushed_stripe = push_to_stripe_meters(rows)
    pushed_razorpay = push_to_razorpay(rows)
    return {
        "window_start": since.isoformat(),
        "window_end": until.isoformat(),
        "rows": len(rows),
        "pushed_stripe": pushed_stripe,
        "pushed_razorpay": pushed_razorpay,
    }
