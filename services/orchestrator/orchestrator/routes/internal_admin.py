"""Internal agent heartbeat, prompt-registry, and maintenance routes."""

from __future__ import annotations

import importlib
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ..audit_events import summarize_mapping
from ..auth import AuthContext
from ..models import AgentHeartbeatUpsert
from ._deps import INTERNAL_AUTH_DEP

LOGGER = logging.getLogger(__name__)
router = APIRouter()


def _internal() -> Any:
    """Resolve the public ``routes.internal`` façade so test monkeypatches apply."""
    return importlib.import_module(f"{__package__}.internal")


@router.post("/internal/agents/heartbeat")
async def upsert_agent_heartbeat(
    request: Request,
    payload: AgentHeartbeatUpsert,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    record = await _main._upsert_agent_heartbeat(app, payload, emit_stream_event=True)
    if record.get("state_changed") or payload.active_mission_ids:
        for mission_id in payload.active_mission_ids[:10]:
            try:
                mission = await _main._fetch_existing_mission(app, mission_id)
            except HTTPException:
                continue
            await internal.record_audit_event(
                app,
                mission_id=mission_id,
                mission=mission,
                agent_id=payload.agent_id,
                service_name="orchestrator",
                event_type="AGENT_HEARTBEAT_UPDATED",
                status="SUCCESS",
                object_type="heartbeat",
                object_id=payload.agent_id,
                payload_summary={
                    "state": payload.state,
                    "queue_depth": payload.queue_depth,
                    "workload_pct": payload.workload_pct,
                    "metadata": summarize_mapping(payload.metadata),
                    "state_changed": bool(record.get("state_changed")),
                },
            )
    return record


@router.get("/internal/prompt-registry", dependencies=[INTERNAL_AUTH_DEP])
async def get_prompt_registry() -> Any:
    """Return all registered versioned prompt assets."""
    from ..prompt_registry import list_prompts

    return {"prompts": list_prompts(), "count": len(list_prompts())}


@router.post("/internal/maintenance/diagnostics")
async def create_diagnostics(
    request: Request,
    mission_id: str | None = None,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Generate a sanitized diagnostic bundle."""
    from ..system_maintenance import get_maintenance_manager

    manager = get_maintenance_manager(request.app)
    path = await manager.create_diagnostic_bundle(mission_id=mission_id)
    return {"ok": True, "bundle_path": path}


@router.post("/internal/maintenance/backup")
async def trigger_backup(
    request: Request,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Trigger a full stateful backup."""
    from ..system_maintenance import get_maintenance_manager

    manager = get_maintenance_manager(request.app)
    path = await manager.run_full_backup()
    if path.startswith("ERROR"):
        LOGGER.error("maintenance backup failed: %s", path)
        raise HTTPException(status_code=500, detail="backup failed")
    return {"ok": True, "backup_path": path}
