"""Pluggable identity provider boundary.

Phase 1 uses the API-key path in `app/auth.py` exclusively. Phase 2
introduces user-facing auth via a managed provider (WorkOS for SAML/SSO,
Clerk for B2C). This module is the seam — both backends produce the
same :class:`Identity` value, so request-path code never branches on
"is this an API key or a JWT".

Implementations:
- :class:`ApiKeyProvider`  — current Phase 1 wrapper around `app.auth`.
- :class:`WorkOSProvider`   — stub. Plug in once `WORKOS_API_KEY`,
                              `WORKOS_CLIENT_ID` are configured.
- :class:`ClerkProvider`    — stub. Verifies Clerk JWTs once
                              `CLERK_JWT_PUBLIC_KEY` is set.

The provider is chosen via the ``AUTH_PROVIDER`` env var (`apikey`
default, `workos`, `clerk`).
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

from app.logging_config import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class Identity:
    subject_id: str          # stable id (user id or key id)
    tenant_id: str           # uuid; "default" tenant for Phase 1
    kind: str                # 'api_key' | 'user'
    scopes: tuple[str, ...]
    email: Optional[str] = None


class IdentityProvider(ABC):
    @abstractmethod
    def authenticate(self, credential: str) -> Optional[Identity]: ...


class ApiKeyProvider(IdentityProvider):
    """Phase-1 default. Validates a `tx_*` plaintext key via app.auth."""

    DEFAULT_TENANT_ID = os.environ.get("DEFAULT_TENANT_ID", "00000000-0000-0000-0000-000000000000")

    def authenticate(self, credential: str) -> Optional[Identity]:
        from app.auth import _verify_plaintext  # local import to avoid cycle

        key = _verify_plaintext(credential)
        if key is None:
            return None
        return Identity(
            subject_id=key.key_id,
            tenant_id=self.DEFAULT_TENANT_ID,
            kind="api_key",
            scopes=key.scopes,
        )


class WorkOSProvider(IdentityProvider):
    """Stub. Wire up by enabling AUTH_PROVIDER=workos and providing the
    expected env vars; the actual SDK call lives below the NotImplementedError."""

    def authenticate(self, credential: str) -> Optional[Identity]:
        if not (os.environ.get("WORKOS_API_KEY") and os.environ.get("WORKOS_CLIENT_ID")):
            log.warning("workos_provider_not_configured")
            return None
        # TODO: `workos.client = workos.WorkOSClient(...)`,
        # `client.user_management.authenticate_with_access_token(credential)`
        # then map result.user → Identity(kind='user', ...).
        raise NotImplementedError(
            "WorkOSProvider is a stub. Wire up once a vendor account exists."
        )


class ClerkProvider(IdentityProvider):
    """Stub. Verifies Clerk-issued JWTs via the public key."""

    def authenticate(self, credential: str) -> Optional[Identity]:
        if not os.environ.get("CLERK_JWT_PUBLIC_KEY"):
            log.warning("clerk_provider_not_configured")
            return None
        # TODO: `jwt.decode(credential, public_key, algorithms=['RS256'], audience=...)`
        # then map claims → Identity(kind='user', tenant_id=claims['org_id'], ...).
        raise NotImplementedError(
            "ClerkProvider is a stub. Wire up once a Clerk app is created."
        )


_PROVIDERS: dict[str, type[IdentityProvider]] = {
    "apikey": ApiKeyProvider,
    "workos": WorkOSProvider,
    "clerk": ClerkProvider,
}


def get_provider() -> IdentityProvider:
    name = os.environ.get("AUTH_PROVIDER", "apikey").lower()
    cls = _PROVIDERS.get(name)
    if cls is None:
        raise RuntimeError(
            f"unknown AUTH_PROVIDER: {name!r} (choose from {list(_PROVIDERS)})"
        )
    return cls()
