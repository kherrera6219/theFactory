from __future__ import annotations

from fastapi import APIRouter

from ..protocol_bus_producer import fetch_lane_activity
from .operations_agents import (
    ALERT_ACK_REDIS_PREFIX,
    ALERT_ACK_TTL_SECONDS,
    KNOWN_ALERT_IDS,
    _alert_ack_redis_key,
    _blocked_mission_ids,
    _build_operational_alerts,
    _build_operations_agents_snapshot,
    _load_alert_ack_states,
    _normalize_pod_name,
    _parse_iso_datetime,
    _save_alert_ack_state,
    get_operations_agent_events,
    get_operations_agent_integrations,
    get_operations_agents,
    get_operations_alerts,
    get_operations_events,
    get_operations_logicnodes,
    get_operations_pod_assignments,
    get_operations_summary,
    update_operations_alert_state,
)
from .operations_agents import router as _agents_router
from .operations_projects import (
    _SAFE_ROUTE_ID_RE,
    ProjectDecisionCreate,
    ProjectDecisionPatch,
    ProjectVersionRestoreRequest,
    _validate_route_id,
    create_project_decision,
    export_project_decisions_endpoint,
    get_operations_projects,
    get_project_audit_events,
    get_project_decisions,
    get_project_versions,
    patch_project_decision,
    prune_audit,
    restore_project_version,
)
from .operations_projects import router as _projects_router

router = APIRouter()
router.include_router(_agents_router)
router.include_router(_projects_router)

__all__ = [
    "router",
    "fetch_lane_activity",
    "ALERT_ACK_REDIS_PREFIX",
    "ALERT_ACK_TTL_SECONDS",
    "KNOWN_ALERT_IDS",
    "_alert_ack_redis_key",
    "_load_alert_ack_states",
    "_save_alert_ack_state",
    "_normalize_pod_name",
    "_parse_iso_datetime",
    "_build_operational_alerts",
    "_build_operations_agents_snapshot",
    "_blocked_mission_ids",
    "get_operations_summary",
    "get_operations_agents",
    "get_operations_agent_integrations",
    "get_operations_events",
    "get_operations_agent_events",
    "get_operations_logicnodes",
    "get_operations_pod_assignments",
    "get_operations_alerts",
    "update_operations_alert_state",
    "ProjectDecisionCreate",
    "ProjectDecisionPatch",
    "ProjectVersionRestoreRequest",
    "_SAFE_ROUTE_ID_RE",
    "_validate_route_id",
    "get_operations_projects",
    "get_project_audit_events",
    "get_project_decisions",
    "create_project_decision",
    "patch_project_decision",
    "export_project_decisions_endpoint",
    "get_project_versions",
    "restore_project_version",
    "prune_audit",
]
