"""Append-only audit log writer for the multi-tenant store.

Required for any enterprise sale (the runbook mentions copying the
`document_audit_log` pattern from NerveBase). Writes never go through
RLS — the audit_log table has no policy because admin/security review
needs cross-tenant visibility. The application enforces that callers
provide a `tenant_id` for every record where one exists.
"""

from __future__ import annotations

import json
from typing import Any, Optional

from app.logging_config import get_logger
from app.store.pg import admin_tx

log = get_logger(__name__)


def record(
    action: str,
    *,
    tenant_id: Optional[str] = None,
    actor_user_id: Optional[str] = None,
    actor_key_id: Optional[str] = None,
    target: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Persist one audit event. Failures are logged but never raised —
    audit logging must not break the request path."""
    try:
        with admin_tx() as cur:
            cur.execute(
                "INSERT INTO audit_log "
                "(tenant_id, actor_user_id, actor_key_id, action, target, metadata) "
                "VALUES (%s, %s, %s, %s, %s, %s::jsonb)",
                (
                    tenant_id,
                    actor_user_id,
                    actor_key_id,
                    action,
                    target,
                    json.dumps(metadata or {}),
                ),
            )
        log.info(
            "audit_recorded",
            action=action,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            actor_key_id=actor_key_id,
            target=target,
        )
    except Exception as e:
        log.warning(
            "audit_write_failed",
            action=action,
            error=str(e),
            error_type=type(e).__name__,
        )
