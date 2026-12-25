"""Operations router: alerts, agents, metrics summary, events, logicnodes, and projects."""

from __future__ import annotations

import sys
from typing import Any, cast

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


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
    return cast(
        dict[str, Any], await gateway_main._proxy_get_internal("/internal/operations/summary")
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
    return cast(
        dict[str, Any],
        await gateway_main._proxy_get_internal(
            "/internal/operations/agents",
            params={
                "mission_limit": mission_limit,
                "assignment_limit": assignment_limit,
                "event_limit": event_limit,
            },
        ),
    )


async def get_operations_events(
    limit: int = Query(default=200, ge=1, le=1000),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    return cast(
        list[dict[str, Any]],
        await gateway_main._proxy_get_internal(
            "/internal/operations/events", params={"limit": limit}
        ),
    )


async def get_operations_agent_events(
    limit: int = Query(default=200, ge=1, le=1000),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    return cast(
        list[dict[str, Any]],
        await gateway_main._proxy_get_internal(
            "/internal/operations/agent-events", params={"limit": limit}
        ),
    )


async def get_operations_agent_integrations(
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    return cast(
        dict[str, Any],
        await gateway_main._proxy_get_internal("/internal/operations/agent-integrations"),
    )


async def get_operations_logicnodes(
    limit: int = Query(default=200, ge=1, le=1000),
    mission_id: str | None = Query(default=None),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    params: dict[str, Any] = {"limit": limit}
    if mission_id:
        params["mission_id"] = mission_id
    return cast(
        list[dict[str, Any]],
        await gateway_main._proxy_get_internal("/internal/operations/logicnodes", params=params),
    )


async def get_operations_pod_assignments(
    limit: int = Query(default=200, ge=1, le=1000),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    return cast(
        list[dict[str, Any]],
        await gateway_main._proxy_get_internal(
            "/internal/operations/pod-assignments",
            params={"limit": limit},
        ),
    )


async def get_operations_projects(
    limit: int = Query(default=100, ge=1, le=500),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    return cast(
        list[dict[str, Any]],
        await gateway_main._proxy_get_internal(
            "/internal/operations/projects", params={"limit": limit}
        ),
    )


async def get_project_audit_events(
    project_id: str,
    limit: int = Query(default=200, ge=1, le=1000),
    mission_id: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    tool_name: str | None = Query(default=None),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    safe_project_id = gateway_main._validate_path_identifier(project_id, "project_id")
    params: dict[str, Any] = {"limit": limit}
    if mission_id:
        params["mission_id"] = mission_id
    if agent_id:
        params["agent_id"] = agent_id
    if tool_name:
        params["tool_name"] = tool_name
    return cast(
        list[dict[str, Any]],
        await gateway_main._proxy_get_internal(
            f"/internal/operations/projects/{safe_project_id}/audit-events",
            params=params,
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
    return cast(
        dict[str, Any],
        await gateway_main._proxy_get_internal(
            f"/internal/operations/projects/{safe_project_id}/decisions",
            params={
                "include_suggested": include_suggested,
                "include_superseded": include_superseded,
            },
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
    return cast(
        dict[str, Any],
        await gateway_main._proxy_post_internal(
            f"/internal/operations/projects/{safe_project_id}/decisions",
            json_body=payload.model_dump(),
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
    return cast(
        dict[str, Any],
        await gateway_main._proxy_patch_internal(
            f"/internal/operations/projects/{safe_project_id}/decisions/{safe_decision_id}",
            json_body=payload.model_dump(),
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
    return cast(
        dict[str, Any],
        await gateway_main._proxy_get_internal(
            f"/internal/operations/projects/{safe_project_id}/decisions/export",
        ),
    )


async def get_project_versions(
    project_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    safe_project_id = gateway_main._validate_path_identifier(project_id, "project_id")
    return cast(
        list[dict[str, Any]],
        await gateway_main._proxy_get_internal(
            f"/internal/operations/projects/{safe_project_id}/versions",
            params={"limit": limit},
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
    return cast(
        dict[str, Any],
        await gateway_main._proxy_post_internal(
            f"/internal/operations/projects/{safe_project_id}/versions/{safe_version_id}/restore",
            json_body=payload.model_dump(),
        ),
    )


async def get_operations_alerts(
    limit: int = Query(default=50, ge=1, le=200),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    return cast(
        list[dict[str, Any]],
        await gateway_main._proxy_get_internal(
            "/internal/operations/alerts", params={"limit": limit}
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
    return cast(
        dict[str, Any],
        await gateway_main._proxy_post_internal(
            f"/internal/operations/alerts/{safe_alert_id}/state",
            json_body=payload.model_dump(),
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
