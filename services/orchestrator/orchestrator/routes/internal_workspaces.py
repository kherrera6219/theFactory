"""Internal Git-backed workspace import, mirror delta-sync, and scoped review routes."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request

from ..auth import AuthContext
from ._deps import INTERNAL_AUTH_DEP, MUTATION_AUTH_DEP

router = APIRouter()


@router.post("/internal/workspaces")
async def create_workspace(
    request: Request,
    payload: dict[str, Any],
    auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Create a Git-backed baseline workspace from ZIP base64, local path, Git URL, or bound mirror."""
    source_type = str(payload.get("source_type") or "").strip().lower()
    if source_type == "local_git_bound" or payload.get("mirror_rel_path"):
        from ..workspace_binding_api import bind_or_sync_local_mirror_sync

        return await asyncio.to_thread(
            bind_or_sync_local_mirror_sync,
            payload,
            settings=request.app.state.settings,
            tenant_id=auth.tenant_id,
        )

    from ..workspace_api import import_workspace_from_payload

    return await asyncio.to_thread(
        import_workspace_from_payload,
        payload,
        settings=request.app.state.settings,
    )


@router.post("/internal/workspaces/bind-mirror")
async def bind_workspace_mirror(
    request: Request,
    payload: dict[str, Any],
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Register or incrementally sync an operator-bound bare Git mirror."""
    from ..workspace_binding_api import bind_or_sync_local_mirror_sync

    return await asyncio.to_thread(
        bind_or_sync_local_mirror_sync,
        payload,
        settings=request.app.state.settings,
        tenant_id=auth.tenant_id,
    )


@router.post("/internal/workspaces/{workspace_id}/sync-mirror")
async def sync_workspace_mirror(
    request: Request,
    workspace_id: str,
    payload: dict[str, Any] | None = None,
    _: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Run incremental `git diff` delta sync and re-index changed files only."""
    from ..workspace_binding_api import sync_workspace_mirror_by_id_sync

    return await asyncio.to_thread(
        sync_workspace_mirror_by_id_sync,
        workspace_id,
        payload or {},
        settings=request.app.state.settings,
    )


@router.post("/internal/workspaces/{workspace_id}/review")
async def review_workspace(
    request: Request,
    workspace_id: str,
    payload: dict[str, Any],
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Build a scoped repository review artifact directly from a Git workspace."""
    from ..workspace_api import review_workspace_from_payload

    return await asyncio.to_thread(
        review_workspace_from_payload,
        workspace_id,
        payload,
        settings=request.app.state.settings,
    )
