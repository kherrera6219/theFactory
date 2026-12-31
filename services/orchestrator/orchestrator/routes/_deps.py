"""Shared FastAPI auth dependencies for orchestrator route modules.

Defined here (not in ``orchestrator.main``) so route modules can be imported
cold without triggering a circular import back to ``orchestrator.main``.
``orchestrator.main`` re-exports these exact objects so ``dependency_overrides``
keyed by ``orchestrator.main.INTERNAL_AUTH`` / ``MUTATION_AUTH`` / ``READ_AUTH``
retain identical object identity.
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, HTTPException

from ..auth import AuthContext, require_roles
from ..settings import load_settings

SETTINGS = load_settings()
MUTATION_AUTH = require_roles(SETTINGS, {"mutate", "admin", "worker"})
INTERNAL_AUTH = require_roles(SETTINGS, {"internal", "admin", "worker"})
READ_AUTH = require_roles(SETTINGS, {"read", "mutate", "admin", "worker", "internal"})
ADMIN_AUTH = require_roles(SETTINGS, {"admin"})

MUTATION_AUTH_DEP = Depends(MUTATION_AUTH)
INTERNAL_AUTH_DEP = Depends(INTERNAL_AUTH)
READ_AUTH_DEP = Depends(READ_AUTH)
ADMIN_AUTH_DEP = Depends(ADMIN_AUTH)


def is_tenant_scoped_caller(settings: Any, auth: AuthContext) -> bool:
    """Return True when tenant isolation is active and caller is not an unscoped global admin."""
    if not bool(getattr(settings, "tenant_isolation_enabled", False)):
        return False
    return not ("admin" in auth.roles and not auth.tenant_id)


def resolve_project_tenant_id(settings: Any, project_id: str) -> str | None:
    """Look up the owning ``tenant_id`` for *project_id* from project metadata or repo bindings."""
    from .. import storage_projects, storage_sprints  # noqa: PLC0415

    try:
        project = storage_projects.fetch_project(settings, project_id)
    except Exception:  # noqa: BLE001
        project = None
    if isinstance(project, dict):
        meta = project.get("metadata")
        if isinstance(meta, dict):
            raw = str(meta.get("tenant_id") or "").strip()
            if raw:
                return raw
    try:
        binding = storage_sprints.fetch_project_repo_binding(settings, project_id)
    except Exception:  # noqa: BLE001
        binding = None
    if isinstance(binding, dict):
        raw = str(binding.get("tenant_id") or "").strip()
        if raw:
            return raw
    return None


def enforce_tenant_access(
    settings: Any,
    auth: AuthContext,
    record_tenant: Any,
    *,
    resource_label: str = "project",
) -> None:
    """Enforce fail-closed tenant ABAC isolation on an entity record.

    Mirrors ``enforce_mission_tenant_access``: returns immediately when
    ``TENANT_ISOLATION_ENABLED=false`` or caller is an unscoped global ``admin``,
    and raises HTTP 403 when the entity lacks a ``tenant_id`` or does not match
    ``auth.tenant_id``.
    """
    if not is_tenant_scoped_caller(settings, auth):
        return
    rec_tenant = str(record_tenant or "").strip()
    if not rec_tenant:
        raise HTTPException(
            status_code=403,
            detail=f"cross-tenant {resource_label} access denied: tenant_id is missing",
        )
    if not auth.tenant_id or auth.tenant_id != rec_tenant:
        raise HTTPException(
            status_code=403,
            detail=f"cross-tenant {resource_label} access denied",
        )


def enforce_project_tenant_access(
    settings: Any,
    auth: AuthContext,
    project_id: str,
    *,
    record_tenant: Any = None,
    resource_label: str = "project",
) -> None:
    """Enforce fail-closed tenant ABAC isolation for a project-scoped resource."""
    if not is_tenant_scoped_caller(settings, auth):
        return
    effective_tenant = str(record_tenant or "").strip() or resolve_project_tenant_id(
        settings, project_id
    )
    enforce_tenant_access(
        settings,
        auth,
        effective_tenant,
        resource_label=resource_label,
    )


def require_admin_role(auth: AuthContext, *, action: str = "endpoint") -> None:
    """Raise HTTP 403 unless the authenticated caller holds the ``admin`` role."""
    if "admin" not in auth.roles:
        raise HTTPException(
            status_code=403,
            detail=f"admin role required for {action}",
        )


__all__ = [
    "SETTINGS",
    "MUTATION_AUTH",
    "INTERNAL_AUTH",
    "READ_AUTH",
    "ADMIN_AUTH",
    "MUTATION_AUTH_DEP",
    "INTERNAL_AUTH_DEP",
    "READ_AUTH_DEP",
    "ADMIN_AUTH_DEP",
    "is_tenant_scoped_caller",
    "resolve_project_tenant_id",
    "enforce_tenant_access",
    "enforce_project_tenant_access",
    "require_admin_role",
]


def _actor_label(auth: AuthContext, claimed_name: str = "") -> str:
    """Return the signed-in operator. A name from the request body is only a claim."""
    operator = str(getattr(auth, "operator_id", None) or "").strip()
    if operator:
        return operator
    claimed = claimed_name.strip()
    return f"unverified:{claimed}" if claimed else "cto-operator"
