"""Internal agent heartbeat, prompt-registry, and maintenance routes."""

from __future__ import annotations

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
    from . import internal as mod

    return mod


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

    prompts = list_prompts()
    return {"prompts": prompts, "count": len(prompts)}


@router.post("/internal/prompt-registry/{prompt_id}/rollback")
async def rollback_prompt_registry_version(
    prompt_id: str,
    payload: dict[str, Any] | None = None,
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Roll back the active version of a registered prompt asset."""
    from .. import prompt_registry

    if "admin" not in _auth.roles and "internal" not in _auth.roles:
        raise HTTPException(status_code=403, detail="admin or internal role required")

    target_version = (
        str((payload or {}).get("version") or "").strip() or None
        if isinstance(payload, dict)
        else None
    )
    rollback_fn = getattr(prompt_registry, "rollback_prompt_version", None)
    if not callable(rollback_fn):
        raise HTTPException(
            status_code=501,
            detail="prompt version rollback is not enabled in this prompt_registry build",
        )
    try:
        asset = rollback_fn(prompt_id, target_version=target_version)
    except TypeError:
        asset = rollback_fn(prompt_id, target_version) if target_version else rollback_fn(prompt_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if asset is None:
        raise HTTPException(status_code=404, detail=f"prompt asset {prompt_id!r} not found")
    return {
        "ok": True,
        "prompt_id": getattr(asset, "prompt_id", prompt_id),
        "active_version": getattr(asset, "version", target_version),
        "sha256": getattr(asset, "sha256", None),
        "rolled_back_by": _auth.operator_id or "admin",
    }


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
