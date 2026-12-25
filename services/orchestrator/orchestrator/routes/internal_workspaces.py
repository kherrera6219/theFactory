"""Internal Git-backed workspace import and scoped review routes."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request

from ..auth import AuthContext
from ._deps import INTERNAL_AUTH_DEP

router = APIRouter()


@router.post("/internal/workspaces")
async def create_workspace(
    request: Request,
    payload: dict[str, Any],
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Create a Git-backed baseline workspace from ZIP base64, local path, or Git URL."""
    from ..workspace_api import import_workspace_from_payload

    return await asyncio.to_thread(
        import_workspace_from_payload,
        payload,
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
