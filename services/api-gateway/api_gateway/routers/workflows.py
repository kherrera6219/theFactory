"""API Gateway proxy router for Consented Visual Workflow Recording & Replay (Pillar 4B)."""

from __future__ import annotations

import sys
from typing import Any, cast

from fastapi import APIRouter, Body, Header, Query

from ..proxy_helpers import (
    call_proxy_get_with_identity,
    call_proxy_post_with_identity,
    proxy_delete_internal,
)

_EMPTY_BODY = Body(default=None)


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


def _identity_headers(
    gw: Any,
    *,
    x_api_key: str | None,
    authorization: str | None,
    role: str,
) -> dict[str, str]:
    fn = getattr(gw, "_caller_identity_headers", None)
    if not callable(fn):
        return {}
    return cast(dict[str, str], fn(x_api_key=x_api_key, authorization=authorization, role=role))


async def list_project_workflows(
    project_id: str,
    mission_id: str | None = Query(default=None, max_length=128),
    include_deleted: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gw = _gw()
    gw._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    params: dict[str, Any] = {"limit": limit, "include_deleted": include_deleted}
    if mission_id:
        params["mission_id"] = gw._validate_path_identifier(mission_id, "mission_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="read")
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/workflows",
            params=params,
            extra_headers=headers,
        ),
    )


async def create_project_workflow(
    project_id: str,
    payload: dict[str, Any],
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/workflows",
            json_body=payload,
            timeout=30.0,
            extra_headers=headers,
        ),
    )


async def get_project_workflow(
    project_id: str,
    recording_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    gw._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    safe_rid = gw._validate_path_identifier(recording_id, "recording_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="read")
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/workflows/{safe_rid}",
            extra_headers=headers,
        ),
    )


async def replay_project_workflow(
    project_id: str,
    recording_id: str,
    payload: dict[str, Any] | None = _EMPTY_BODY,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    safe_rid = gw._validate_path_identifier(recording_id, "recording_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/workflows/{safe_rid}/replay",
            json_body=payload or {},
            timeout=90.0,
            extra_headers=headers,
        ),
    )


async def delete_project_workflow(
    project_id: str,
    recording_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    safe_rid = gw._validate_path_identifier(recording_id, "recording_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return await proxy_delete_internal(
        f"/internal/projects/{safe_pid}/workflows/{safe_rid}",
        extra_headers=headers,
    )


def build_workflows_router() -> APIRouter:
    """Build API Gateway router for Visual Workflow-to-Playwright recordings."""
    router = APIRouter(tags=["missions"])
    router.get("/v1/projects/{project_id}/workflows")(list_project_workflows)
    router.post("/v1/projects/{project_id}/workflows", status_code=201)(create_project_workflow)
    router.get("/v1/projects/{project_id}/workflows/{recording_id}")(get_project_workflow)
    router.post("/v1/projects/{project_id}/workflows/{recording_id}/replay")(
        replay_project_workflow
    )
    router.delete("/v1/projects/{project_id}/workflows/{recording_id}")(delete_project_workflow)
    return router
