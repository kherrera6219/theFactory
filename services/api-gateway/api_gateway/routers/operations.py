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


def build_operations_router() -> APIRouter:
    router = APIRouter(tags=["operations"])

    @router.get("/v1/operations/summary")
    async def get_operations_summary(
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
        return cast(dict[str, Any], await gateway_main._proxy_get_internal("/internal/operations/summary"))

    @router.get("/v1/operations/agents")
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

    @router.get("/v1/operations/events")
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

    @router.get("/v1/operations/agent-events")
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

    @router.get("/v1/operations/agent-integrations")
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

    @router.get("/v1/operations/logicnodes")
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

    @router.get("/v1/operations/pod-assignments")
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

    @router.get("/v1/operations/projects")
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

    @router.get("/v1/operations/projects/{project_id}/audit-events")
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

    @router.get("/v1/operations/projects/{project_id}/decisions")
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

    @router.post("/v1/operations/projects/{project_id}/decisions")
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

    @router.patch("/v1/operations/projects/{project_id}/decisions/{decision_id}")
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

    @router.get("/v1/operations/projects/{project_id}/decisions/export")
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

    @router.get("/v1/operations/projects/{project_id}/versions")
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

    @router.post("/v1/operations/projects/{project_id}/versions/{version_id}/restore")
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

    @router.get("/v1/operations/alerts")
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

    @router.post("/v1/operations/alerts/{alert_id}/state")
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

    return router
