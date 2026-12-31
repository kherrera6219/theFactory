"""Internal Git-backed workspace import, mirror delta-sync, and scoped review routes."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ..auth import AuthContext
from ._deps import (
    MUTATION_AUTH_DEP,
    enforce_project_tenant_access,
    enforce_tenant_access,
    is_tenant_scoped_caller,
)

router = APIRouter()


def _enforce_workspace_tenant_by_id(settings: Any, auth: AuthContext, workspace_id: str) -> None:
    if not is_tenant_scoped_caller(settings, auth):
        return
    from ..workspace import MissionWorkspace, WorkspaceError, WorkspaceSecurityError

    try:
        ws = MissionWorkspace.open(workspace_id, settings=settings)
    except (WorkspaceSecurityError, WorkspaceError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail="workspace not found") from exc
    meta = ws.metadata if isinstance(ws.metadata, dict) else {}
    ws_pid = str(meta.get("project_id") or "").strip()
    if ws_pid:
        enforce_project_tenant_access(
            settings,
            auth,
            ws_pid,
            record_tenant=meta.get("tenant_id"),
            resource_label="workspace",
        )
    else:
        enforce_tenant_access(settings, auth, meta.get("tenant_id"), resource_label="workspace")


def _enforce_create_payload_tenant(settings: Any, auth: AuthContext, payload: dict[str, Any]) -> None:
    if not is_tenant_scoped_caller(settings, auth):
        return
    if not auth.tenant_id:
        raise HTTPException(status_code=403, detail="cross-tenant workspace access denied")
    pid = str(payload.get("project_id") or "").strip()
    if pid:
        enforce_project_tenant_access(settings, auth, pid, resource_label="workspace")


@router.post("/internal/workspaces")
async def create_workspace(
    request: Request,
    payload: dict[str, Any],
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Create a Git-backed baseline workspace from ZIP base64, local path, Git URL, or bound mirror."""
    settings = request.app.state.settings
    await asyncio.to_thread(_enforce_create_payload_tenant, settings, auth, payload)
    source_type = str(payload.get("source_type") or "").strip().lower()
    if source_type == "local_git_bound" or payload.get("mirror_rel_path"):
        from ..workspace_binding_api import bind_or_sync_local_mirror_sync

        return await asyncio.to_thread(
            bind_or_sync_local_mirror_sync,
            payload,
            settings=settings,
            tenant_id=auth.tenant_id,
        )

    from ..workspace_api import import_workspace_from_payload

    return await asyncio.to_thread(
        import_workspace_from_payload,
        payload,
        settings=settings,
    )


@router.post("/internal/workspaces/bind-mirror")
async def bind_workspace_mirror(
    request: Request,
    payload: dict[str, Any],
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Register or incrementally sync an operator-bound bare Git mirror."""
    settings = request.app.state.settings
    await asyncio.to_thread(_enforce_create_payload_tenant, settings, auth, payload)
    from ..workspace_binding_api import bind_or_sync_local_mirror_sync

    return await asyncio.to_thread(
        bind_or_sync_local_mirror_sync,
        payload,
        settings=settings,
        tenant_id=auth.tenant_id,
    )


@router.post("/internal/workspaces/{workspace_id}/sync-mirror")
async def sync_workspace_mirror(
    request: Request,
    workspace_id: str,
    payload: dict[str, Any] | None = None,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Run incremental `git diff` delta sync and re-index changed files only."""
    settings = request.app.state.settings
    await asyncio.to_thread(_enforce_workspace_tenant_by_id, settings, auth, workspace_id)
    from ..workspace_binding_api import sync_workspace_mirror_by_id_sync

    return await asyncio.to_thread(
        sync_workspace_mirror_by_id_sync,
        workspace_id,
        payload or {},
        settings=settings,
    )


@router.post("/internal/workspaces/{workspace_id}/review")
async def review_workspace(
    request: Request,
    workspace_id: str,
    payload: dict[str, Any],
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Build a scoped repository review artifact directly from a Git workspace."""
    settings = request.app.state.settings
    await asyncio.to_thread(_enforce_workspace_tenant_by_id, settings, auth, workspace_id)
    from ..workspace_api import review_workspace_from_payload

    return await asyncio.to_thread(
        review_workspace_from_payload,
        workspace_id,
        payload,
        settings=settings,
    )
