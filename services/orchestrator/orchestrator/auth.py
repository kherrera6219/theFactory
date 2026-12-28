from __future__ import annotations

import hmac
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from fastapi import Header, HTTPException

from .settings import Settings

_TENANT_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_OPERATOR_ID_RE = re.compile(r"^[A-Za-z0-9_.@:-]{1,128}$")
_TRUSTED_IDENTITY_ROLES = frozenset({"internal", "admin"})


@dataclass(frozen=True)
class AuthContext:
    api_key: str
    roles: set[str]
    tenant_id: str | None = None
    operator_id: str | None = None


def _sanitize_identity_header(value: str | None, pattern: re.Pattern[str]) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or not pattern.fullmatch(cleaned):
        return None
    return cleaned


def _match_api_key(candidate: str, api_key_roles: dict[str, set[str]]) -> set[str] | None:
    # Walk every configured key and use a constant-time compare on each. Dict
    # .get(key) leaks timing via hash lookup + Python's short-circuiting `==`
    # on str; hmac.compare_digest is the safe primitive.
    candidate_bytes = candidate.encode("utf-8")
    matched: set[str] | None = None
    for stored_key, roles in api_key_roles.items():
        if hmac.compare_digest(candidate_bytes, stored_key.encode("utf-8")):
            matched = roles
    return matched


def require_roles(settings: Settings, allowed_roles: set[str]):
    api_key_roles = settings.api_key_roles

    async def _dependency(
        x_api_key: str | None = Header(default=None),
        x_tenant_id: str | None = Header(default=None),
        x_operator_id: str | None = Header(default=None),
    ) -> AuthContext:
        if not x_api_key:
            raise HTTPException(status_code=401, detail="x-api-key header is required")

        roles = _match_api_key(x_api_key, api_key_roles)
        if roles is None:
            raise HTTPException(status_code=401, detail="invalid api key")

        if allowed_roles and roles.isdisjoint(allowed_roles):
            raise HTTPException(status_code=403, detail="insufficient role for endpoint")

        trust_identity = not roles.isdisjoint(_TRUSTED_IDENTITY_ROLES)
        tenant_id = _sanitize_identity_header(x_tenant_id, _TENANT_ID_RE) if trust_identity else None
        operator_id = (
            _sanitize_identity_header(x_operator_id, _OPERATOR_ID_RE) if trust_identity else None
        )
        return AuthContext(
            api_key=x_api_key,
            roles=roles,
            tenant_id=tenant_id,
            operator_id=operator_id,
        )

    return _dependency


def enforce_mission_tenant_access(
    settings: Settings,
    auth: AuthContext,
    mission_metadata: Mapping[str, Any] | None,
) -> None:
    """Enforce tenant ABAC isolation on a mission when enabled by settings.

    Fails closed when ``tenant_isolation_enabled=True`` and the mission lacks a
    ``tenant_id`` (unless the caller is an unscoped global ``admin``).
    """
    if not bool(getattr(settings, "tenant_isolation_enabled", False)):
        return
    if "admin" in auth.roles and not auth.tenant_id:
        return
    raw_tenant = (
        mission_metadata.get("tenant_id")
        if isinstance(mission_metadata, Mapping)
        else None
    )
    mission_tenant_id = raw_tenant.strip() if isinstance(raw_tenant, str) else ""
    if not mission_tenant_id:
        raise HTTPException(
            status_code=403,
            detail="cross-tenant mission access denied: mission tenant_id is missing",
        )
    if not auth.tenant_id or auth.tenant_id != mission_tenant_id:
        raise HTTPException(status_code=403, detail="cross-tenant mission access denied")
