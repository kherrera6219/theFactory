from __future__ import annotations

import asyncio
import logging
import os
import re
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from shared_runtime.pagination import (
    apply_collection_query,
    attach_pagination_headers,
    decode_cursor,
)

from .. import audit_events, compliance_dsar, feature_flags, storage
from ..auth import AuthContext, enforce_mission_tenant_access, require_roles
from ._deps import INTERNAL_AUTH_DEP, MUTATION_AUTH_DEP, READ_AUTH_DEP, SETTINGS

LOGGER = logging.getLogger(__name__)

ADMIN_AUTH = require_roles(SETTINGS, {"admin"})
ADMIN_AUTH_DEP = Depends(ADMIN_AUTH)
COMPLIANCE_READ_AUTH = require_roles(SETTINGS, {"admin", "compliance_auditor"})
COMPLIANCE_READ_AUTH_DEP = Depends(COMPLIANCE_READ_AUTH)
COMPLIANCE_ERASE_AUTH = require_roles(SETTINGS, {"admin"})
COMPLIANCE_ERASE_AUTH_DEP = Depends(COMPLIANCE_ERASE_AUTH)

router = APIRouter()


def _audit_min_retention_days() -> int:
    raw = os.getenv("AUDIT_MIN_RETENTION_DAYS", "7").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        LOGGER.warning("invalid AUDIT_MIN_RETENTION_DAYS=%r; defaulting to 7", raw)
        return 7


class ProjectDecisionCreate(BaseModel):
    decision_key: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1, max_length=300)
    value: str = Field(min_length=1, max_length=2000)
    rationale: str | None = Field(default=None, max_length=2000)
    source: str = Field(default="owner", max_length=64)
    owner: str = Field(default="operator", max_length=160)
    effective_revision: str | None = Field(default=None, max_length=160)
    status: str = Field(default="approved", max_length=64)
    supersede_active: bool = False


class ProjectDecisionPatch(BaseModel):
    status: str = Field(min_length=1, max_length=64)
    value: str | None = Field(default=None, max_length=2000)
    title: str | None = Field(default=None, max_length=300)
    rationale: str | None = Field(default=None, max_length=2000)
    effective_revision: str | None = Field(default=None, max_length=160)


class ProjectVersionRestoreRequest(BaseModel):
    new_workspace_id: str | None = Field(default=None, max_length=120)
    tested_recovery_migrations: list[str] = Field(default_factory=list)


_SAFE_ROUTE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _validate_route_id(raw: str, label: str) -> str:
    cleaned = str(raw or "").strip()
    if not _SAFE_ROUTE_ID_RE.fullmatch(cleaned) or ".." in cleaned:
        raise HTTPException(status_code=400, detail=f"invalid {label}")
    return cleaned


_PROJECT_SORT_FIELDS = (
    "last_updated_at",
    "project_id",
    "project_name",
    "mission_count",
    "status",
    "failed_count",
    "complete_count",
)
_MAX_PROJECTS_FETCH = 1000


def _opt_str(value: Any) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return None


@router.get("/internal/operations/projects")
async def get_operations_projects(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    response: Response = None,  # type: ignore[assignment]
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    eff_offset = offset if isinstance(offset, int) and not isinstance(offset, bool) else 0
    eff_cursor = cursor if isinstance(cursor, str) else None
    eff_sort_by = _opt_str(sort_by)
    eff_sort_dir = _opt_str(sort_dir)
    try:
        start = decode_cursor(eff_cursor).offset if eff_cursor is not None else eff_offset
        non_default_sort = bool(
            (eff_sort_by and eff_sort_by != "last_updated_at") or eff_sort_dir == "asc"
        )
        use_lookahead = (
            response is not None
            or eff_offset > 0
            or eff_cursor is not None
            or bool(eff_sort_by or eff_sort_dir)
        )
        fetch_limit = (
            _MAX_PROJECTS_FETCH
            if non_default_sort
            else (min(_MAX_PROJECTS_FETCH, start + limit + 1) if use_lookahead else limit)
        )
        rows = await asyncio.to_thread(storage.summarize_projects, app.state.settings, fetch_limit)
        page = apply_collection_query(
            rows,
            limit=limit,
            offset=eff_offset,
            cursor=eff_cursor,
            sort_by=eff_sort_by,
            sort_dir=eff_sort_dir,
            allowed_sort_fields=_PROJECT_SORT_FIELDS,
            default_sort_field="last_updated_at",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if response is not None:
        attach_pagination_headers(response, request.url, page, limit=limit)
    return page.items


@router.get("/internal/operations/projects/{project_id}/audit-events")
async def get_project_audit_events(
    request: Request,
    project_id: str,
    limit: int = Query(default=200, ge=1, le=1000),
    mission_id: str | None = Query(default=None, min_length=1),
    agent_id: str | None = Query(default=None, min_length=1),
    tool_name: str | None = Query(default=None, min_length=1),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    return await asyncio.to_thread(
        storage.list_project_agent_action_events,
        app.state.settings,
        project_id,
        limit,
        mission_id=mission_id,
        agent_id=agent_id,
        tool_name=tool_name,
    )


@router.get("/internal/operations/projects/{project_id}/decisions")
async def get_project_decisions(
    request: Request,
    project_id: str,
    include_suggested: bool = Query(default=True),
    include_superseded: bool = Query(default=False),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    safe_pid = _validate_route_id(project_id, "project_id")
    app = request.app
    await _main._ensure_db_ready(app)
    active = await asyncio.to_thread(
        storage.list_project_decisions,
        app.state.settings,
        safe_pid,
        include_superseded=include_superseded,
    )
    suggested = (
        await asyncio.to_thread(
            storage.list_project_decisions,
            app.state.settings,
            safe_pid,
            status="suggested",
        )
        if include_suggested
        else []
    )
    return {
        "project_id": safe_pid,
        "active_decisions": active,
        "pending_suggestions": suggested,
    }


@router.post("/internal/operations/projects/{project_id}/decisions")
async def create_project_decision(
    request: Request,
    project_id: str,
    payload: ProjectDecisionCreate,
    _: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    safe_pid = _validate_route_id(project_id, "project_id")
    app = request.app
    await _main._ensure_db_ready(app)
    return await asyncio.to_thread(
        storage.upsert_project_decision,
        app.state.settings,
        project_id=safe_pid,
        decision_key=payload.decision_key,
        title=payload.title,
        value=payload.value,
        rationale=payload.rationale,
        source=payload.source,
        owner=payload.owner,
        effective_revision=payload.effective_revision,
        status=payload.status,
        supersede_active=payload.supersede_active,
    )


@router.patch("/internal/operations/projects/{project_id}/decisions/{decision_id}")
async def patch_project_decision(
    request: Request,
    project_id: str,
    decision_id: str,
    payload: ProjectDecisionPatch,
    _: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    safe_pid = _validate_route_id(project_id, "project_id")
    safe_did = _validate_route_id(decision_id, "decision_id")
    app = request.app
    await _main._ensure_db_ready(app)
    try:
        updated = await asyncio.to_thread(
            storage.update_project_decision_status,
            app.state.settings,
            safe_pid,
            safe_did,
            status=payload.status,
            value=payload.value,
            title=payload.title,
            rationale=payload.rationale,
            effective_revision=payload.effective_revision,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="decision not found")
    return updated


@router.get("/internal/operations/projects/{project_id}/decisions/export")
async def export_project_decisions_endpoint(
    request: Request,
    project_id: str,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    safe_pid = _validate_route_id(project_id, "project_id")
    app = request.app
    await _main._ensure_db_ready(app)
    return await asyncio.to_thread(storage.export_project_decisions, app.state.settings, safe_pid)


@router.get("/internal/operations/projects/{project_id}/versions")
async def get_project_versions(
    request: Request,
    project_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    safe_pid = _validate_route_id(project_id, "project_id")
    app = request.app
    await _main._ensure_db_ready(app)
    return await asyncio.to_thread(
        storage.list_accepted_versions, app.state.settings, safe_pid, limit=limit
    )


@router.post("/internal/operations/projects/{project_id}/versions/{version_id}/restore")
async def restore_project_version(
    request: Request,
    project_id: str,
    version_id: str,
    payload: ProjectVersionRestoreRequest,
    _: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    from ..workspace import MissionWorkspace, WorkspaceError, build_version_restore_plan

    safe_pid = _validate_route_id(project_id, "project_id")
    safe_vid = _validate_route_id(version_id, "version_id")
    app = request.app
    await _main._ensure_db_ready(app)
    ver = await asyncio.to_thread(
        storage.get_accepted_version, app.state.settings, safe_pid, safe_vid
    )
    if ver is None:
        raise HTTPException(status_code=404, detail="accepted version not found")

    restored_workspace: dict[str, Any] | None = None
    ws_id = str(ver.get("workspace_id") or "").strip()
    git_commit = str(ver.get("git_commit") or "").strip()
    if ws_id and git_commit:
        try:
            source_ws = await asyncio.to_thread(
                MissionWorkspace.open, ws_id, settings=app.state.settings
            )
            new_ws = await asyncio.to_thread(
                MissionWorkspace.restore_version_to_new_workspace,
                source_ws,
                target_commit=git_commit,
                new_workspace_id=payload.new_workspace_id,
                settings=app.state.settings,
            )
            restored_workspace = {
                "workspace_id": new_ws.workspace_id,
                "base_commit": new_ws.base_commit,
            }
        except WorkspaceError as exc:
            LOGGER.warning(
                "workspace restore failed for project=%s version=%s: %s",
                safe_pid,
                safe_vid,
                exc,
            )
            restored_workspace = {"error": "Workspace restore failed"}

    plans = build_version_restore_plan(
        version_record=ver,
        migration_files=(ver.get("data_plan") or {}).get("migration_files"),
        tested_recovery_migrations=payload.tested_recovery_migrations or None,
        external_effects=(ver.get("external_effects") or {}).get("effects"),
    )
    return {
        "project_id": safe_pid,
        "version_id": safe_vid,
        "preserves_current_pointer": True,
        "restored_workspace": restored_workspace,
        **plans,
    }


@router.post("/v1/maintenance/prune-audit")
async def prune_audit(
    request: Request,
    retention_days: int | None = Query(default=None, ge=1, le=3650),
    _: AuthContext = ADMIN_AUTH_DEP,
) -> dict[str, Any]:
    """Delete audit rows older than the retention window (admin-only).

    Invokes the SECURITY DEFINER ``prune_audit_tables()`` SQL function so it keeps
    working after DELETE is revoked from the application role (immutable audit).
    ``retention_days`` overrides the configured AUDIT_RETENTION_DAYS for this run
    and must meet ``AUDIT_MIN_RETENTION_DAYS`` (default 7).
    """
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    effective_days = retention_days or app.state.settings.audit_retention_days
    min_days = _audit_min_retention_days()
    if effective_days < min_days:
        raise HTTPException(
            status_code=400,
            detail=f"retention_days must be >= {min_days}",
        )
    results = await asyncio.to_thread(
        storage.prune_audit_tables,
        app.state.settings,
        effective_days,
    )
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "retention_days": effective_days,
        "total_rows_deleted": sum(int(item["rows_deleted"]) for item in results),
        "tables": results,
    }


_DSAR_MISSION_SCOPED_KEYS: tuple[str, ...] = (
    "state_events",
    "events",
    "audit_reports",
    "agent_action_events",
    "llm_usage_events",
    "knowledge",
)
_DSAR_PROJECT_SCOPED_KEYS: tuple[str, ...] = (
    "project_decisions",
    "project_accepted_versions",
)


def _extract_allowed_dsar_missions(
    missions: list[Any],
    tenant_id: str,
) -> tuple[list[dict[str, Any]], set[str], set[str]]:
    allowed_missions: list[dict[str, Any]] = []
    allowed_ids: set[str] = set()
    allowed_project_ids: set[str] = set()
    for item in missions:
        if not isinstance(item, dict):
            continue
        raw_meta = item.get("metadata")
        meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
        raw_t = meta.get("tenant_id")
        if not (isinstance(raw_t, str) and raw_t.strip() == tenant_id):
            continue
        allowed_missions.append(item)
        mid = item.get("mission_id")
        if isinstance(mid, str) and mid.strip():
            allowed_ids.add(mid.strip())
        pid = item.get("project_id") or meta.get("project_id")
        if isinstance(pid, str) and pid.strip():
            allowed_project_ids.add(pid.strip())
    return allowed_missions, allowed_ids, allowed_project_ids


def _filter_dsar_export_for_tenant(
    bundle: dict[str, Any],
    *,
    settings: Any,
    auth: AuthContext,
) -> dict[str, Any]:
    if not getattr(settings, "tenant_isolation_enabled", False):
        return bundle
    if "admin" in auth.roles and not auth.tenant_id:
        return bundle
    if not auth.tenant_id:
        raise HTTPException(status_code=403, detail="cross-tenant DSAR access denied")
    missions = bundle.get("missions")
    if not isinstance(missions, list):
        return bundle
    allowed_missions, allowed_ids, allowed_project_ids = _extract_allowed_dsar_missions(
        missions, auth.tenant_id
    )
    filtered = dict(bundle)
    filtered["missions"] = allowed_missions
    for key in _DSAR_MISSION_SCOPED_KEYS:
        rows = filtered.get(key)
        if isinstance(rows, list):
            filtered[key] = [
                r for r in rows if isinstance(r, dict) and r.get("mission_id") in allowed_ids
            ]
    for key in _DSAR_PROJECT_SCOPED_KEYS:
        rows = filtered.get(key)
        if isinstance(rows, list):
            filtered[key] = [
                r
                for r in rows
                if isinstance(r, dict) and r.get("project_id") in allowed_project_ids
            ]
    return filtered


@router.get("/v1/audit/verify")
async def verify_audit_chain_endpoint(
    request: Request,
    project_id: str | None = Query(default=None, min_length=1, max_length=128),
    _auth: AuthContext = COMPLIANCE_READ_AUTH_DEP,
) -> dict[str, Any]:
    """Verify SHA-256 hash-chain integrity across ``agent_action_events``."""
    import orchestrator.main as _main

    safe_pid = _validate_route_id(project_id, "project_id") if project_id else None
    app = request.app
    await _main._ensure_db_ready(app)
    if (
        getattr(app.state.settings, "tenant_isolation_enabled", False)
        and not ("admin" in _auth.roles and not _auth.tenant_id)
        and not _auth.tenant_id
    ):
        raise HTTPException(status_code=403, detail="cross-tenant audit verification denied")
    return await asyncio.to_thread(
        audit_events.verify_audit_chain,
        app.state.settings,
        safe_pid,
    )


@router.get("/v1/compliance/dsar/export")
async def dsar_export_endpoint(
    request: Request,
    subject_id: str | None = Query(default=None, min_length=1, max_length=128),
    mission_id: str | None = Query(default=None, min_length=1, max_length=128),
    project_id: str | None = Query(default=None, min_length=1, max_length=128),
    _auth: AuthContext = COMPLIANCE_READ_AUTH_DEP,
) -> dict[str, Any]:
    """Export a GDPR Art. 15/20 data bundle for matching selectors (tenant-enforced)."""
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    if mission_id:
        mission = await _main._fetch_existing_mission(app, _validate_route_id(mission_id, "mission_id"))
        enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    elif getattr(app.state.settings, "tenant_isolation_enabled", False):
        if not ("admin" in _auth.roles and not _auth.tenant_id) and not _auth.tenant_id:
            raise HTTPException(status_code=403, detail="cross-tenant DSAR access denied")
    try:
        bundle = await asyncio.to_thread(
            compliance_dsar.export_subject_data,
            app.state.settings,
            subject_id=subject_id,
            mission_id=mission_id,
            project_id=project_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _filter_dsar_export_for_tenant(bundle, settings=app.state.settings, auth=_auth)


@router.delete("/v1/compliance/missions/{mission_id}")
async def dsar_erase_mission_endpoint(
    request: Request,
    mission_id: str,
    _auth: AuthContext = COMPLIANCE_ERASE_AUTH_DEP,
) -> dict[str, Any]:
    """Erase mission data across stores and write a tamper-evident tombstone event."""
    import orchestrator.main as _main

    safe_mid = _validate_route_id(mission_id, "mission_id")
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await asyncio.to_thread(storage.fetch_mission, app.state.settings, safe_mid)
    if mission is not None:
        enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    elif getattr(app.state.settings, "tenant_isolation_enabled", False):
        if not ("admin" in _auth.roles and not _auth.tenant_id):
            raise HTTPException(status_code=403, detail="cross-tenant mission erasure denied")
    verified_actor = str(_auth.operator_id or "admin").strip() or "admin"
    return await asyncio.to_thread(
        compliance_dsar.erase_mission_data,
        app.state.settings,
        safe_mid,
        actor_id=verified_actor,
    )


@router.get("/v1/operations/feature-flags")
async def get_operations_feature_flags(
    request: Request,
    _: AuthContext = READ_AUTH_DEP,
) -> dict[str, Any]:
    """Return all boolean feature and enforcement flags and their active state."""
    return feature_flags.list_feature_flags(request.app.state.settings)
