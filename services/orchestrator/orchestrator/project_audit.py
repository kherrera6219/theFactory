"""Audit events for decisions about a project rather than one mission.

``agent_action_events`` requires a real mission row. Planning a sprint or changing a Night
Shift policy has none, so each project gets one internal ``system-project-<id>`` row, hidden
from mission lists and counts by ``mission_attention.is_system_mission``.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from .audit_events import record_audit_event
from .mission_attention import PROJECT_AUDIT_MISSION_PREFIX
from .models import MissionRecord
from .project_identity import normalize_project_id
from .storage_core import get_connection, safe_pg_json_dumps

LOGGER = logging.getLogger("orchestrator.project_audit")


def ensure_project_audit_mission(project_id: str, tenant_id: str | None = None) -> str:
    """Create the project's internal audit row if needed and return its mission ID."""
    pid = normalize_project_id(project_id)
    mission_id = f"{PROJECT_AUDIT_MISSION_PREFIX}{pid}"
    metadata = {"system_kind": "project_audit", "read_only": True, "project_id": pid}
    if tenant_id:
        metadata["tenant_id"] = tenant_id
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "INSERT INTO missions (mission_id, prompt, requested_target_language, state, "
            "metadata_json, created_at, updated_at) "
            "VALUES (%s, %s, 'python', 'COMPLETE', %s::jsonb, NOW(), NOW()) "
            "ON CONFLICT (mission_id) DO NOTHING",
            (mission_id, f"[SYSTEM] Audit record for project {pid}", safe_pg_json_dumps(metadata)),
        )
    return mission_id


async def record_project_event(
    app: Any,
    *,
    project_id: str,
    event_type: str,
    object_type: str,
    object_id: str | None = None,
    status: str = "SUCCESS",
    agent_id: str = "AGENT-02-CEO",
    tenant_id: str | None = None,
    mission: MissionRecord | None = None,
    payload_summary: dict[str, Any] | None = None,
) -> None:
    """Record *event_type*, on *mission* when one exists. A failure is logged, never raised."""
    try:
        mission_id = (
            mission.mission_id
            if mission is not None
            else await asyncio.to_thread(ensure_project_audit_mission, project_id, tenant_id)
        )
        await record_audit_event(
            app,
            mission_id=mission_id,
            mission=mission,
            agent_id=agent_id,
            service_name="orchestrator",
            event_type=event_type,
            status=status,
            object_type=object_type,
            object_id=object_id,
            payload_summary={"project_id": project_id, **(payload_summary or {})},
        )
    except Exception:
        LOGGER.warning(
            "project audit event was not saved: event=%s project_id=%s",
            event_type,
            project_id,
            exc_info=True,
        )
