"""API Gateway proxy router for commit-pinned DeepWiki & Business-Rule Atlas views."""

from __future__ import annotations

import sys
from typing import Any, cast

from fastapi import APIRouter, Header, Query

from ..proxy_helpers import call_proxy_get_with_identity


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
    return cast(
        dict[str, str],
        fn(x_api_key=x_api_key, authorization=authorization, role=role),
    )


async def get_project_deepwiki_proxy(
    project_id: str,
    version_id: str | None = Query(default=None, max_length=128),
    revision: str | None = Query(default=None, max_length=128),
    focus_path: str | None = Query(default=None, max_length=260),
    start_line: int = Query(default=1, ge=1, le=50_000),
    end_line: int = Query(default=80, ge=1, le=50_000),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Proxy project DeepWiki & Business-Rule Atlas retrieval to orchestrator."""
    gw = _gw()
    gw._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    params: dict[str, Any] = {"start_line": start_line, "end_line": end_line}
    if version_id:
        params["version_id"] = gw._validate_path_identifier(version_id, "version_id")
    if revision:
        params["revision"] = revision.strip()[:128]
    if focus_path:
        params["focus_path"] = focus_path.strip()[:260]
    headers = _identity_headers(
        gw, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gw,
            f"/internal/operations/projects/{safe_pid}/deepwiki",
            params=params,
            extra_headers=headers,
        ),
    )


async def get_mission_deepwiki_proxy(
    mission_id: str,
    revision: str | None = Query(default="head", max_length=128),
    focus_path: str | None = Query(default=None, max_length=260),
    start_line: int = Query(default=1, ge=1, le=50_000),
    end_line: int = Query(default=80, ge=1, le=50_000),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Proxy mission DeepWiki & Business-Rule Atlas retrieval to orchestrator."""
    gw = _gw()
    gw._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mid = gw._validate_path_identifier(mission_id, "mission_id")
    params: dict[str, Any] = {"start_line": start_line, "end_line": end_line}
    if revision:
        params["revision"] = revision.strip()[:128]
    if focus_path:
        params["focus_path"] = focus_path.strip()[:260]
    headers = _identity_headers(
        gw, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gw,
            f"/internal/missions/{safe_mid}/deepwiki",
            params=params,
            extra_headers=headers,
        ),
    )


def build_deepwiki_router() -> APIRouter:
    """Build API Gateway sub-router for project and mission DeepWiki endpoints."""
    router = APIRouter()
    router.get("/v1/operations/projects/{project_id}/deepwiki")(get_project_deepwiki_proxy)
    router.get("/v1/missions/{mission_id}/deepwiki")(get_mission_deepwiki_proxy)
    return router
