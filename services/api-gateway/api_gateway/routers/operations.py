"""Operations router: alerts, agents, metrics summary, events, logicnodes, and projects."""

from __future__ import annotations

import sys
from typing import Any, cast

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel

from ..proxy_helpers import (
    call_proxy_get_with_identity,
    call_proxy_patch_with_identity,
    call_proxy_post_with_identity,
)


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


class AlertStateUpdate(BaseModel):
    state: str


class ProjectDecisionCreateBody(BaseModel):
    decision_key: str
    title: str
    value: str
    rationale: str | None = None
    source: str = "owner"
    owner: str = "operator"
    effective_revision: str | None = None
    status: str = "approved"
    supersede_active: bool = False


class ProjectDecisionPatchBody(BaseModel):
    status: str
    value: str | None = None
    title: str | None = None
    rationale: str | None = None
    effective_revision: str | None = None


class ProjectVersionRestoreBody(BaseModel):
    new_workspace_id: str | None = None
    tested_recovery_migrations: list[str] = []


async def get_operations_summary(
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main, "/internal/operations/summary", extra_headers=headers
        ),
    )


async def get_operations_agents(
    mission_limit: int = Query(default=1000, ge=50, le=5000),
    assignment_limit: int = Query(default=1000, ge=50, le=5000),
    event_limit: int = Query(default=300, ge=50, le=2000),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main,
            "/internal/operations/agents",
            params={
                "mission_limit": mission_limit,
                "assignment_limit": assignment_limit,
                "event_limit": event_limit,
            },
            extra_headers=headers,
        ),
    )


def _append_list_params(
    params: dict[str, Any],
    *,
    offset: Any = 0,
    cursor: Any = None,
    sort_by: Any = None,
    sort_dir: Any = None,
    state: Any = None,
    project_id: Any = None,
    language: Any = None,
    event_type: Any = None,
) -> dict[str, Any]:
    if isinstance(offset, int) and not isinstance(offset, bool) and offset > 0:
        params["offset"] = offset
    for key, value in (
        ("cursor", cursor),
        ("sort_by", sort_by),
        ("sort_dir", sort_dir),
        ("state", state),
        ("project_id", project_id),
        ("language", language),
        ("event_type", event_type),
    ):
        if isinstance(value, str) and value.strip():
            params[key] = value.strip()
    return params


async def get_operations_events(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    event_type: str | None = Query(default=None, max_length=128),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    params = _append_list_params(
        {"limit": limit},
        offset=offset,
        cursor=cursor,
        sort_by=sort_by,
        sort_dir=sort_dir,
        event_type=event_type,
    )
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gateway_main, "/internal/operations/events", params=params, extra_headers=headers
        ),
    )


async def get_operations_agent_events(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    params = _append_list_params(
        {"limit": limit}, offset=offset, cursor=cursor, sort_by=sort_by, sort_dir=sort_dir
    )
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gateway_main, "/internal/operations/agent-events", params=params, extra_headers=headers
        ),
    )


async def get_operations_agent_integrations(
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main, "/internal/operations/agent-integrations", extra_headers=headers
        ),
    )


async def get_operations_logicnodes(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    mission_id: str | None = Query(default=None),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    params = _append_list_params(
        {"limit": limit}, offset=offset, cursor=cursor, sort_by=sort_by, sort_dir=sort_dir
    )
    if mission_id:
        params["mission_id"] = mission_id
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gateway_main, "/internal/operations/logicnodes", params=params, extra_headers=headers
        ),
    )


async def get_operations_pod_assignments(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    params = _append_list_params(
        {"limit": limit}, offset=offset, cursor=cursor, sort_by=sort_by, sort_dir=sort_dir
    )
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gateway_main,
            "/internal/operations/pod-assignments",
            params=params,
            extra_headers=headers,
        ),
    )


async def get_operations_projects(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    params = _append_list_params(
        {"limit": limit}, offset=offset, cursor=cursor, sort_by=sort_by, sort_dir=sort_dir
    )
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gateway_main, "/internal/operations/projects", params=params, extra_headers=headers
        ),
    )


async def get_operations_feature_flags(
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main, "/v1/operations/feature-flags", extra_headers=headers
        ),
    )


async def get_project_audit_events(
    project_id: str,
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    mission_id: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    tool_name: str | None = Query(default=None),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    safe_project_id = gateway_main._validate_path_identifier(project_id, "project_id")
    params = _append_list_params(
        {"limit": limit}, offset=offset, sort_by=sort_by, sort_dir=sort_dir
    )
    if mission_id:
        params["mission_id"] = mission_id
    if agent_id:
        params["agent_id"] = agent_id
    if tool_name:
        params["tool_name"] = tool_name
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/internal/operations/projects/{safe_project_id}/audit-events",
            params=params,
            extra_headers=headers,
        ),
    )


async def get_project_decisions(
    project_id: str,
    include_suggested: bool = Query(default=True),
    include_superseded: bool = Query(default=False),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    safe_project_id = gateway_main._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/internal/operations/projects/{safe_project_id}/decisions",
            params={
                "include_suggested": include_suggested,
                "include_superseded": include_superseded,
            },
            extra_headers=headers,
        ),
    )


async def create_project_decision(
    project_id: str,
    payload: ProjectDecisionCreateBody,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_project_id = gateway_main._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="mutate"
    )
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gateway_main,
            f"/internal/operations/projects/{safe_project_id}/decisions",
            json_body=payload.model_dump(),
            extra_headers=headers,
        ),
    )


async def patch_project_decision(
    project_id: str,
    decision_id: str,
    payload: ProjectDecisionPatchBody,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_project_id = gateway_main._validate_path_identifier(project_id, "project_id")
    safe_decision_id = gateway_main._validate_path_identifier(decision_id, "decision_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="mutate"
    )
    return cast(
        dict[str, Any],
        await call_proxy_patch_with_identity(
            gateway_main,
            f"/internal/operations/projects/{safe_project_id}/decisions/{safe_decision_id}",
            json_body=payload.model_dump(),
            extra_headers=headers,
        ),
    )


async def export_project_decisions(
    project_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    safe_project_id = gateway_main._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/internal/operations/projects/{safe_project_id}/decisions/export",
            extra_headers=headers,
        ),
    )


async def get_project_versions(
    project_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    safe_project_id = gateway_main._validate_path_identifier(project_id, "project_id")
    params = _append_list_params(
        {"limit": limit}, offset=offset, sort_by=sort_by, sort_dir=sort_dir
    )
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/internal/operations/projects/{safe_project_id}/versions",
            params=params,
            extra_headers=headers,
        ),
    )


async def restore_project_version(
    project_id: str,
    version_id: str,
    payload: ProjectVersionRestoreBody,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_project_id = gateway_main._validate_path_identifier(project_id, "project_id")
    safe_version_id = gateway_main._validate_path_identifier(version_id, "version_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="mutate"
    )
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gateway_main,
            f"/internal/operations/projects/{safe_project_id}/versions/{safe_version_id}/restore",
            json_body=payload.model_dump(),
            extra_headers=headers,
        ),
    )


async def get_operations_alerts(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    params = _append_list_params(
        {"limit": limit}, offset=offset, sort_by=sort_by, sort_dir=sort_dir
    )
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gateway_main, "/internal/operations/alerts", params=params, extra_headers=headers
        ),
    )


async def update_operations_alert_state(
    alert_id: str,
    payload: AlertStateUpdate,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_alert_id = gateway_main._validate_path_identifier(alert_id, "alert_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="mutate"
    )
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gateway_main,
            f"/internal/operations/alerts/{safe_alert_id}/state",
            json_body=payload.model_dump(),
            extra_headers=headers,
        ),
    )


def build_operations_router() -> APIRouter:
    router = APIRouter(tags=["operations"])
    router.get("/v1/operations/summary")(get_operations_summary)
    router.get("/v1/operations/agents")(get_operations_agents)
    router.get("/v1/operations/events")(get_operations_events)
    router.get("/v1/operations/agent-events")(get_operations_agent_events)
    router.get("/v1/operations/agent-integrations")(get_operations_agent_integrations)
    router.get("/v1/operations/logicnodes")(get_operations_logicnodes)
    router.get("/v1/operations/pod-assignments")(get_operations_pod_assignments)
    router.get("/v1/operations/projects")(get_operations_projects)
    router.get("/v1/operations/feature-flags")(get_operations_feature_flags)
    router.get("/v1/operations/projects/{project_id}/audit-events")(get_project_audit_events)
    router.get("/v1/operations/projects/{project_id}/decisions")(get_project_decisions)
    router.post("/v1/operations/projects/{project_id}/decisions")(create_project_decision)
    router.patch("/v1/operations/projects/{project_id}/decisions/{decision_id}")(
        patch_project_decision
    )
    router.get("/v1/operations/projects/{project_id}/decisions/export")(export_project_decisions)
    router.get("/v1/operations/projects/{project_id}/versions")(get_project_versions)
    router.post("/v1/operations/projects/{project_id}/versions/{version_id}/restore")(
        restore_project_version
    )
    router.get("/v1/operations/alerts")(get_operations_alerts)
    router.post("/v1/operations/alerts/{alert_id}/state")(update_operations_alert_state)
    return router
