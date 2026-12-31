"""FastAPI routes for Consented Visual Workflow Recording & Sandbox Replay (Pillar 4B)."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import storage_epics, workflow_playwright
from ..auth import AuthContext
from ._deps import INTERNAL_AUTH_DEP, MUTATION_AUTH_DEP, enforce_project_tenant_access

router = APIRouter()

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _clean_id(raw: str, label: str) -> str:
    cleaned = str(raw or "").strip()
    if not _SAFE_ID_RE.fullmatch(cleaned) or ".." in cleaned:
        raise HTTPException(status_code=400, detail=f"invalid {label}")
    return cleaned


class WorkflowRecordCreatePayload(BaseModel):
    """Consented workflow recording captured from LivePreviewPane."""

    workflow_name: str = Field(min_length=1, max_length=200)
    mission_id: str | None = Field(default=None, max_length=128)
    steps: list[dict[str, Any]] = Field(min_length=1, max_length=64)
    expected_outcomes: dict[str, Any] = Field(default_factory=dict)
    fixture_identity: str = Field(default="default-fixture", max_length=120)
    consent_granted: bool = False
    retention_days: int = Field(default=30, ge=1, le=365)
    backend_mode: str = Field(default="fixture", max_length=64)
    claimed_real_integration: bool = False


class WorkflowReplayRequestPayload(BaseModel):
    """Parameters for replaying a recorded workflow inside ``thefactory/sandbox-browser:1``."""

    mission_id: str | None = Field(default=None, max_length=128)
    remap_confirmed: bool = False
    commit_spec_to_workspace: bool = False


@router.get("/internal/projects/{project_id}/workflows")
async def list_project_workflows_endpoint(
    request: Request,
    project_id: str,
    mission_id: str | None = Query(default=None, max_length=128),
    include_deleted: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    auth: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main  # noqa: PLC0415

    safe_pid = _clean_id(project_id, "project_id")
    safe_mid = _clean_id(mission_id, "mission_id") if mission_id else None
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access,
        request.app.state.settings,
        auth,
        safe_pid,
        resource_label="workflow",
    )
    return await asyncio.to_thread(
        storage_epics.list_workflow_recordings,
        request.app.state.settings,
        safe_pid,
        mission_id=safe_mid,
        include_deleted=include_deleted,
        limit=limit,
    )


@router.post("/internal/projects/{project_id}/workflows", status_code=201)
async def create_project_workflow_endpoint(
    request: Request,
    project_id: str,
    payload: WorkflowRecordCreatePayload,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main  # noqa: PLC0415

    safe_pid = _clean_id(project_id, "project_id")
    safe_mid = _clean_id(payload.mission_id, "mission_id") if payload.mission_id else None
    settings = request.app.state.settings
    if not bool(getattr(settings, "preview_inspector_recorder_enabled", True)):
        raise HTTPException(
            status_code=409,
            detail="Live Preview workflow recorder is disabled by PREVIEW_INSPECTOR_RECORDER_ENABLED.",
        )
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access,
        settings,
        auth,
        safe_pid,
        resource_label="workflow",
    )
    try:
        return await workflow_playwright.sanitize_and_record_workflow(
            app=request.app,
            settings=settings,
            project_id=safe_pid,
            mission_id=safe_mid,
            workflow_name=payload.workflow_name,
            steps=payload.steps,
            expected_outcomes=payload.expected_outcomes,
            fixture_identity=payload.fixture_identity,
            consent_granted=payload.consent_granted,
            retention_days=payload.retention_days,
            backend_mode=payload.backend_mode,
            claimed_real_integration=payload.claimed_real_integration,
        )
    except workflow_playwright.WorkflowMissionMismatch as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/internal/projects/{project_id}/workflows/{recording_id}")
async def get_project_workflow_endpoint(
    request: Request,
    project_id: str,
    recording_id: str,
    auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main  # noqa: PLC0415

    safe_pid = _clean_id(project_id, "project_id")
    safe_rid = _clean_id(recording_id, "recording_id")
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access,
        request.app.state.settings,
        auth,
        safe_pid,
        resource_label="workflow",
    )
    rec = await asyncio.to_thread(
        storage_epics.fetch_workflow_recording, request.app.state.settings, safe_pid, safe_rid
    )
    if rec is None:
        raise HTTPException(status_code=404, detail="workflow recording not found")
    return rec


@router.post("/internal/projects/{project_id}/workflows/{recording_id}/replay")
async def replay_project_workflow_endpoint(
    request: Request,
    project_id: str,
    recording_id: str,
    payload: WorkflowReplayRequestPayload,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main  # noqa: PLC0415

    safe_pid = _clean_id(project_id, "project_id")
    safe_rid = _clean_id(recording_id, "recording_id")
    safe_mid = _clean_id(payload.mission_id, "mission_id") if payload.mission_id else None
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access,
        request.app.state.settings,
        auth,
        safe_pid,
        resource_label="workflow",
    )
    try:
        return await workflow_playwright.execute_workflow_in_browser_sandbox(
            app=request.app,
            settings=request.app.state.settings,
            project_id=safe_pid,
            recording_id=safe_rid,
            mission_id=safe_mid,
            remap_confirmed=payload.remap_confirmed,
            commit_spec_to_workspace=payload.commit_spec_to_workspace,
        )
    except workflow_playwright.WorkflowMissionMismatch as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="workflow recording not found") from exc


@router.delete("/internal/projects/{project_id}/workflows/{recording_id}")
async def delete_project_workflow_endpoint(
    request: Request,
    project_id: str,
    recording_id: str,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main  # noqa: PLC0415

    safe_pid = _clean_id(project_id, "project_id")
    safe_rid = _clean_id(recording_id, "recording_id")
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access,
        request.app.state.settings,
        auth,
        safe_pid,
        resource_label="workflow",
    )
    try:
        return await workflow_playwright.purge_workflow_recording(
            settings=request.app.state.settings,
            project_id=safe_pid,
            recording_id=safe_rid,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="workflow recording not found") from exc
