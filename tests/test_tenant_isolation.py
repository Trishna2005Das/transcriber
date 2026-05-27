"""Tenant isolation tests against Postgres RLS.

These tests prove the Phase 2 invariant: a query inside
``tenant_tx(A)`` can NEVER see rows that belong to tenant B, even when
the application code accidentally drops the `WHERE tenant_id = ?`
filter. RLS is the safety net.

The tests are skipped when ``DATABASE_URL`` is not set so the unit suite
can run on a developer box without Postgres. To run::

    docker compose -f docker/docker-compose.yml up -d postgres
    DATABASE_URL=postgresql://transcriber:transcriber@localhost:5432/transcriber \\
        python db/migrate.py up
    DATABASE_URL=...  pytest tests/test_tenant_isolation.py
"""

from __future__ import annotations

import os
import uuid

import pytest

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="DATABASE_URL not set; skipping live Postgres tests",
)


def _admin_cursor():
    from app.store.pg import admin_tx
    return admin_tx


def _tenant_cursor():
    from app.store.pg import tenant_tx
    return tenant_tx


@pytest.fixture
def two_tenants():
    admin_tx = _admin_cursor()
    a = uuid.uuid4()
    b = uuid.uuid4()
    with admin_tx() as cur:
        cur.execute(
            "INSERT INTO tenants (id, slug, plan, status) VALUES "
            "(%s, %s, 'free', 'active'), (%s, %s, 'free', 'active')",
            (str(a), f"a-{a.hex[:8]}", str(b), f"b-{b.hex[:8]}"),
        )
        # Create one session per tenant.
        cur.execute(
            "INSERT INTO sessions (tenant_id, status) VALUES (%s, 'active'), (%s, 'active')",
            (str(a), str(b)),
        )
    yield str(a), str(b)
    with admin_tx() as cur:
        cur.execute("DELETE FROM tenants WHERE id IN (%s, %s)", (str(a), str(b)))


def test_session_isolation_visible_only_to_owner(two_tenants):
    a, b = two_tenants
    tenant_tx = _tenant_cursor()

    with tenant_tx(a) as cur:
        cur.execute("SELECT tenant_id FROM sessions")
        a_rows = cur.fetchall()
    assert all(str(r[0]) == a for r in a_rows), "tenant A sees a row not its own"

    with tenant_tx(b) as cur:
        cur.execute("SELECT tenant_id FROM sessions")
        b_rows = cur.fetchall()
    assert all(str(r[0]) == b for r in b_rows), "tenant B sees a row not its own"


def test_cross_tenant_write_is_rejected_by_rls(two_tenants):
    """Writing a row whose tenant_id doesn't match the SET LOCAL value
    must fail the RLS WITH CHECK clause."""
    a, b = two_tenants
    tenant_tx = _tenant_cursor()

    from psycopg.errors import InsufficientPrivilege  # type: ignore

    with pytest.raises((Exception,)) as excinfo:
        with tenant_tx(a) as cur:
            cur.execute(
                "INSERT INTO sessions (tenant_id, status) VALUES (%s, 'active')",
                (b,),
            )
    # Either InsufficientPrivilege or generic IntegrityError depending on driver;
    # the message will say "new row violates row-level security policy".
    assert "row-level security" in str(excinfo.value).lower() or isinstance(
        excinfo.value, InsufficientPrivilege
    )


def test_audit_log_is_cross_tenant_visible(two_tenants):
    """audit_log has NO RLS policy by design — security review needs it."""
    a, b = two_tenants
    from app.store import audit
    from app.store.pg import admin_tx

    audit.record("test.event", tenant_id=a, target=f"session/{uuid.uuid4()}")
    audit.record("test.event", tenant_id=b, target=f"session/{uuid.uuid4()}")
    with admin_tx() as cur:
        cur.execute(
            "SELECT tenant_id FROM audit_log WHERE action = 'test.event'"
        )
        tenants_seen = {str(r[0]) for r in cur.fetchall() if r[0] is not None}
    assert a in tenants_seen and b in tenants_seen
