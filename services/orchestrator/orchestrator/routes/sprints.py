"""FastAPI routes for Pillar 1 local Git branch push and Pillar 2 Sprint Board & Merge Queue."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .. import merge_queue, sprint_dispatcher, sprint_planner, storage_missions, storage_sprints
from ..auth import AuthContext, enforce_mission_tenant_access
from ..project_audit import record_project_event
from ..project_identity import normalize_project_id
from ..workspace_binding_api import (
    bind_or_sync_local_mirror_sync,
    confirm_host_git_branch_push,
    push_verified_mission_branch,
)
from ..workspace_git_worktree import validate_factory_push_branch
from ._deps import (
    INTERNAL_AUTH_DEP,
    MUTATION_AUTH_DEP,
    enforce_project_tenant_access,
    enforce_tenant_access,
)

router = APIRouter()

_SAFE_ROUTE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _validate_id(raw: str, label: str) -> str:
    cleaned = str(raw or "").strip()
    if not _SAFE_ROUTE_ID_RE.fullmatch(cleaned) or ".." in cleaned:
        raise HTTPException(status_code=400, detail=f"invalid {label}")
    return cleaned


def _start_mission_lifecycles(app: Any, settings: Any, mission_ids: list[str]) -> None:
    """Start lifecycle tasks on the FastAPI event loop for newly launched missions."""
    if (
        not mission_ids
        or not bool(getattr(settings, "auto_transition_enabled", False))
        or getattr(getattr(app, "state", None), "lifecycle_tasks", None) is None
    ):
        return
    import orchestrator.main as _main

    for mid in mission_ids:
        cleaned = str(mid or "").strip()
        if cleaned:
            _main.start_lifecycle_task(app, cleaned)


def _require_sprints_enabled(settings: Any) -> None:
    if not bool(getattr(settings, "sprint_board_enabled", False)):
        raise HTTPException(
            status_code=409,
            detail="Sprint Board is disabled (set SPRINT_BOARD_ENABLED=true to activate).",
        )


def _require_merge_queue_enabled(settings: Any) -> None:
    if not bool(getattr(settings, "merge_queue_enabled", False)):
        raise HTTPException(
            status_code=409,
            detail="Merge Queue is disabled (set MERGE_QUEUE_ENABLED=true to activate).",
        )


class RepoBindingUpsertBody(BaseModel):
    binding_id: str | None = Field(default=None, max_length=120)
    mirror_rel_path: str = Field(min_length=3, max_length=140)
    display_path: str = Field(default="", max_length=260)
    display_name: str | None = Field(default=None, max_length=160)
    default_branch: str = Field(default="main", max_length=120)
    dirty_tree_detected: bool = False
    subdirectory: str = Field(default="/", max_length=250)


class RepoBindingSyncBody(BaseModel):
    """Strict allowlist of caller-mutable fields when delta-syncing a bound Git mirror."""

    model_config = ConfigDict(extra="forbid")

    dirty_tree_detected: bool | None = None
    subdirectory: str | None = Field(default=None, max_length=250)
    max_files: int | None = Field(default=None, ge=1, le=800)
    ref: str | None = Field(default=None, max_length=160)
    display_name: str | None = Field(default=None, max_length=160)
    display_path: str | None = Field(default=None, max_length=260)


class PushLocalBranchBody(BaseModel):
    branch_name: str | None = Field(default=None, max_length=140)
    force_update: bool = False


class PushLocalBranchConfirmBody(BaseModel):
    """Strict payload confirming host-side push of a prepared ``factory/*`` branch."""

    model_config = ConfigDict(extra="forbid")

    branch_name: str = Field(min_length=1, max_length=140)
    pushed_commit: str = Field(min_length=1, max_length=128)
    binding_id: str = Field(min_length=1, max_length=128)
    host_pushed: bool
    version_id: str | None = Field(default=None, max_length=128)
    failure_reason: str | None = Field(default=None, max_length=300)

    @field_validator("branch_name")
    @classmethod
    def _validate_branch_name(cls, value: str) -> str:
        return validate_factory_push_branch(str(value).strip())


class SprintCreateBody(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    epic_prompt: str = Field(default="", max_length=10000)
    tickets: list[dict[str, Any]] | None = None
    default_language: str = Field(default="python", max_length=64)
    base_branch: str = Field(default="main", max_length=120)
    base_commit: str | None = Field(default=None, max_length=120)
    budget_cap_usd: float | None = Field(default=None, gt=0)
    auto_enqueue_merge: bool = False
    build_tier: str = Field(default="full_v1", max_length=64)


class SprintApproveSowBody(BaseModel):
    unpriced_ack: bool = False
    dispatch_wave: bool = True


class SprintItemPatchBody(BaseModel):
    column_state: str = Field(min_length=1, max_length=64)
    approval_receipt: dict[str, Any] | None = None
    blocker_reason: str | None = Field(default=None, max_length=500)
    clear_blocker: bool = False


class MergeQueueEnqueueBody(BaseModel):
    mission_id: str = Field(min_length=1, max_length=128)
    sprint_id: str | None = Field(default=None, max_length=128)
    sprint_item_id: str | None = Field(default=None, max_length=128)
    target_branch: str | None = Field(default=None, max_length=140)
    approval_receipt: dict[str, Any] | None = None
    process_now: bool = False

    @field_validator("target_branch")
    @classmethod
    def _validate_target_branch(cls, value: str | None) -> str | None:
        if value is None or not str(value).strip():
            return None
        return validate_factory_push_branch(str(value).strip())


@router.get("/internal/projects/{project_id}/repo-binding")
async def get_project_repo_binding(
    request: Request,
    project_id: str,
    auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Return the active local Git mirror binding for *project_id*."""
    import orchestrator.main as _main

    safe_pid = _validate_id(project_id, "project_id")
    await _main._ensure_db_ready(request.app)
    binding = await asyncio.to_thread(
        storage_sprints.fetch_project_repo_binding, request.app.state.settings, safe_pid
    )
    if binding is not None:
        enforce_tenant_access(
            request.app.state.settings,
            auth,
            binding.get("tenant_id"),
            resource_label="repo_binding",
        )
    else:
        await asyncio.to_thread(
            enforce_project_tenant_access,
            request.app.state.settings,
            auth,
            safe_pid,
            resource_label="repo_binding",
        )
    return {"project_id": safe_pid, "bound": binding is not None, "binding": binding}


@router.post("/internal/projects/{project_id}/repo-binding")
async def upsert_project_repo_binding_route(
    request: Request,
    project_id: str,
    payload: RepoBindingUpsertBody,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Bind or update a local Git mirror for *project_id* and run delta indexing."""
    import orchestrator.main as _main

    safe_pid = _validate_id(project_id, "project_id")
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access,
        request.app.state.settings,
        auth,
        safe_pid,
        resource_label="repo_binding",
    )
    body = {**payload.model_dump(), "project_id": safe_pid}
    return await asyncio.to_thread(
        bind_or_sync_local_mirror_sync,
        body,
        settings=request.app.state.settings,
        tenant_id=auth.tenant_id,
    )


@router.post("/internal/projects/{project_id}/repo-binding/sync")
async def sync_project_repo_binding_route(
    request: Request,
    project_id: str,
    payload: RepoBindingSyncBody | None = None,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Incrementally delta-sync a project's bound local Git mirror."""
    import orchestrator.main as _main

    safe_pid = _validate_id(project_id, "project_id")
    await _main._ensure_db_ready(request.app)
    existing = await asyncio.to_thread(
        storage_sprints.fetch_project_repo_binding, request.app.state.settings, safe_pid
    )
    if existing is None:
        raise HTTPException(status_code=404, detail="project has no bound local Git repository")
    enforce_tenant_access(
        request.app.state.settings,
        auth,
        existing.get("tenant_id"),
        resource_label="repo_binding",
    )
    safe_updates = payload.model_dump(exclude_none=True) if payload is not None else {}
    merged = {
        "display_path": existing["display_path"],
        **safe_updates,
        # Server-owned identifiers are always applied LAST to prevent tenant/binding override.
        "project_id": safe_pid,
        "binding_id": existing["binding_id"],
        "mirror_rel_path": existing["mirror_rel_path"],
        "default_branch": existing["default_branch"],
    }
    return await asyncio.to_thread(
        bind_or_sync_local_mirror_sync,
        merged,
        settings=request.app.state.settings,
        tenant_id=auth.tenant_id,
    )


@router.post("/missions/{mission_id}/push-local-branch")
async def push_mission_local_branch_route(
    request: Request,
    mission_id: str,
    payload: PushLocalBranchBody | None = None,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Verify completion gates and push `factory/<slug>` into the bound local Git mirror."""
    import orchestrator.main as _main

    safe_mid = _validate_id(mission_id, "mission_id")
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, safe_mid)
    enforce_mission_tenant_access(app.state.settings, auth, mission.metadata)
    req = payload or PushLocalBranchBody()
    actor = str(auth.operator_id or "operator").strip() or "operator"
    return await push_verified_mission_branch(
        app=app,
        settings=app.state.settings,
        mission=mission,
        branch_name=req.branch_name,
        force_update=req.force_update,
        actor_id=actor,
    )


@router.post("/missions/{mission_id}/push-local-branch/confirm")
async def confirm_mission_local_branch_push_route(
    request: Request,
    mission_id: str,
    payload: PushLocalBranchConfirmBody,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Confirm the host-side outcome of pushing a prepared ``factory/*`` branch."""
    import orchestrator.main as _main

    safe_mid = _validate_id(mission_id, "mission_id")
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, safe_mid)
    enforce_mission_tenant_access(app.state.settings, auth, mission.metadata)
    actor = str(auth.operator_id or "operator").strip() or "operator"
    return await confirm_host_git_branch_push(
        app=app,
        settings=app.state.settings,
        mission=mission,
        branch_name=payload.branch_name,
        pushed_commit=payload.pushed_commit,
        binding_id=payload.binding_id,
        host_pushed=payload.host_pushed,
        version_id=payload.version_id,
        failure_reason=payload.failure_reason,
        actor_id=actor,
    )


@router.get("/internal/projects/{project_id}/sprints")
async def list_project_sprints_route(
    request: Request,
    project_id: str,
    status: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    auth: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    """List multi-mission Sprints for *project_id*."""
    import orchestrator.main as _main

    safe_pid = _validate_id(project_id, "project_id")
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access,
        request.app.state.settings,
        auth,
        safe_pid,
        resource_label="sprint",
    )
    return await asyncio.to_thread(
        storage_sprints.list_project_sprints,
        request.app.state.settings,
        safe_pid,
        status=status,
        limit=limit,
    )


@router.post("/internal/projects/{project_id}/sprints")
async def create_project_sprint_route(
    request: Request,
    project_id: str,
    payload: SprintCreateBody,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Decompose an Epic/Backlog via CEO + PM into a wave-scheduled, SOW-quoted Sprint."""
    import orchestrator.main as _main

    settings = request.app.state.settings
    _require_sprints_enabled(settings)
    safe_pid = _validate_id(project_id, "project_id")
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access, settings, auth, safe_pid, resource_label="sprint"
    )
    try:
        planned = await asyncio.to_thread(
            sprint_planner.plan_and_quote_sprint,
            settings,
            project_id=safe_pid,
            title=payload.title,
            epic_prompt=payload.epic_prompt,
            raw_tickets=payload.tickets,
            default_language=payload.default_language,
            base_branch=payload.base_branch,
            base_commit=payload.base_commit,
            budget_cap_usd=payload.budget_cap_usd,
            auto_enqueue_merge=payload.auto_enqueue_merge,
            build_tier=payload.build_tier,
            tenant_id=auth.tenant_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    sprint = planned.get("sprint")
    await record_project_event(
        request.app,
        project_id=safe_pid,
        event_type="SPRINT_CREATED",
        object_type="sprint",
        object_id=str(sprint.get("sprint_id") or "") if isinstance(sprint, dict) else None,
        tenant_id=auth.tenant_id,
        payload_summary={"actor": str(auth.operator_id or "operator"), "title": payload.title},
    )
    return planned


@router.get("/internal/projects/{project_id}/sprints/{sprint_id}")
async def get_project_sprint_board_route(
    request: Request,
    project_id: str,
    sprint_id: str,
    auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Return full 6-column Sprint Board state reconciled with live child missions."""
    import orchestrator.main as _main

    safe_pid = _validate_id(project_id, "project_id")
    safe_sid = _validate_id(sprint_id, "sprint_id")
    await _main._ensure_db_ready(request.app)
    try:
        board = await asyncio.to_thread(
            sprint_dispatcher.reconcile_sprint_board_state,
            request.app.state.settings,
            project_id=safe_pid,
            sprint_id=safe_sid,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await asyncio.to_thread(
        enforce_project_tenant_access,
        request.app.state.settings,
        auth,
        safe_pid,
        record_tenant=board["sprint"].get("tenant_id"),
        resource_label="sprint",
    )
    return board


@router.post("/internal/projects/{project_id}/sprints/{sprint_id}/approve-sow")
async def approve_project_sprint_sow_route(
    request: Request,
    project_id: str,
    sprint_id: str,
    payload: SprintApproveSowBody | None = None,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Approve Sprint SOW quotes and optionally dispatch Wave-1 worktree squad missions."""
    import orchestrator.main as _main

    settings = request.app.state.settings
    _require_sprints_enabled(settings)
    safe_pid = _validate_id(project_id, "project_id")
    safe_sid = _validate_id(sprint_id, "sprint_id")
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access, settings, auth, safe_pid, resource_label="sprint"
    )
    req = payload or SprintApproveSowBody()
    actor = str(auth.operator_id or "operator").strip() or "operator"
    try:
        approved = await asyncio.to_thread(
            sprint_dispatcher.approve_sprint_sow,
            settings,
            project_id=safe_pid,
            sprint_id=safe_sid,
            approved_by=actor,
            unpriced_ack=req.unpriced_ack,
        )
        await record_project_event(
            request.app,
            project_id=safe_pid,
            event_type="SPRINT_APPROVED",
            object_type="sprint",
            object_id=safe_sid,
            tenant_id=auth.tenant_id,
            payload_summary={"actor": actor, "unpriced_ack": bool(req.unpriced_ack)},
        )
        dispatch_res = (
            await sprint_dispatcher.dispatch_ready_sprint_wave_guarded(
                settings,
                project_id=safe_pid,
                sprint_id=safe_sid,
                redis_client=getattr(request.app.state, "redis", None),
            )
            if req.dispatch_wave
            else {"launched": [], "launched_mission_ids": [], "active_in_engineering": 0}
        )
        raw_mids = dispatch_res.get("launched_mission_ids")
        _start_mission_lifecycles(
            request.app, settings, list(raw_mids) if isinstance(raw_mids, list) else []
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {**approved, "dispatch": dispatch_res}


@router.post("/internal/projects/{project_id}/sprints/{sprint_id}/dispatch")
async def dispatch_project_sprint_wave_route(
    request: Request,
    project_id: str,
    sprint_id: str,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Dispatch the next ready dependency-satisfied wave of Sprint tickets."""
    import orchestrator.main as _main

    settings = request.app.state.settings
    _require_sprints_enabled(settings)
    safe_pid = _validate_id(project_id, "project_id")
    safe_sid = _validate_id(sprint_id, "sprint_id")
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access, settings, auth, safe_pid, resource_label="sprint"
    )
    try:
        dispatch_res = await sprint_dispatcher.dispatch_ready_sprint_wave_guarded(
            settings,
            project_id=safe_pid,
            sprint_id=safe_sid,
            redis_client=getattr(request.app.state, "redis", None),
        )
        raw_mids = dispatch_res.get("launched_mission_ids")
        _start_mission_lifecycles(
            request.app, settings, list(raw_mids) if isinstance(raw_mids, list) else []
        )
        return dispatch_res
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/internal/projects/{project_id}/sprints/{sprint_id}/items/{sprint_item_id}")
async def patch_project_sprint_item_route(
    request: Request,
    project_id: str,
    sprint_id: str,
    sprint_item_id: str,
    payload: SprintItemPatchBody,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Transition a Sprint Board ticket across columns or attach a CTO approval receipt."""
    import orchestrator.main as _main

    safe_pid = _validate_id(project_id, "project_id")
    safe_sid = _validate_id(sprint_id, "sprint_id")
    safe_iid = _validate_id(sprint_item_id, "sprint_item_id")
    settings = request.app.state.settings
    await _main._ensure_db_ready(request.app)
    sprint = await asyncio.to_thread(
        storage_sprints.fetch_project_sprint, settings, safe_pid, safe_sid
    )
    if sprint is None or normalize_project_id(str(sprint.get("project_id") or "")) != normalize_project_id(safe_pid):
        raise HTTPException(status_code=404, detail="sprint not found for project")
    await asyncio.to_thread(
        enforce_project_tenant_access,
        settings,
        auth,
        safe_pid,
        record_tenant=sprint.get("tenant_id"),
        resource_label="sprint",
    )
    if payload.column_state == "sow_quoted":
        item = await asyncio.to_thread(
            storage_sprints.fetch_sprint_item, settings, safe_sid, safe_iid
        )
        if item is not None and item.get("mission_id"):
            # Moving a launched ticket back means "try again"; only a failed one may.
            try:
                return await asyncio.to_thread(
                    sprint_dispatcher.retry_sprint_item,
                    settings,
                    project_id=safe_pid,
                    sprint_id=safe_sid,
                    sprint_item_id=safe_iid,
                )
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
    try:
        updated = await asyncio.to_thread(
            storage_sprints.transition_sprint_item_column,
            settings,
            safe_sid,
            safe_iid,
            column_state=payload.column_state,
            approval_receipt=payload.approval_receipt,
            blocker_reason=payload.blocker_reason,
            clear_blocker=payload.clear_blocker,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="sprint item not found")
    return updated


@router.get("/internal/projects/{project_id}/merge-queue")
async def list_project_merge_queue_route(
    request: Request,
    project_id: str,
    status: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=100, ge=1, le=300),
    auth: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    """List Merge Queue entries for *project_id*."""
    import orchestrator.main as _main

    safe_pid = _validate_id(project_id, "project_id")
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access,
        request.app.state.settings,
        auth,
        safe_pid,
        resource_label="merge_queue",
    )
    return await asyncio.to_thread(
        storage_sprints.list_merge_queue_items,
        request.app.state.settings,
        safe_pid,
        status=status,
        limit=limit,
    )


@router.post("/internal/projects/{project_id}/merge-queue")
async def enqueue_project_merge_queue_route(
    request: Request,
    project_id: str,
    payload: MergeQueueEnqueueBody,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Enqueue a verified mission branch into the `AGENT-07-VC` Merge Queue."""
    import orchestrator.main as _main

    settings = request.app.state.settings
    _require_merge_queue_enabled(settings)
    safe_pid = _validate_id(project_id, "project_id")
    safe_mid = _validate_id(payload.mission_id, "mission_id")
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access, settings, auth, safe_pid, resource_label="merge_queue"
    )
    mission = await asyncio.to_thread(storage_missions.fetch_mission, settings, safe_mid)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")
    enforce_mission_tenant_access(settings, auth, mission.metadata)
    actor = str(auth.operator_id or "operator").strip() or "operator"
    try:
        queued = await asyncio.to_thread(
            merge_queue.enqueue_verified_mission,
            settings,
            project_id=safe_pid,
            mission_id=safe_mid,
            sprint_id=payload.sprint_id,
            sprint_item_id=payload.sprint_item_id,
            target_branch=payload.target_branch,
            approval_receipt=payload.approval_receipt,
            enqueued_by=actor,
            tenant_id=auth.tenant_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    await record_project_event(
        request.app,
        project_id=safe_pid,
        mission=mission,
        event_type="MERGE_QUEUE_ENQUEUED",
        object_type="merge_queue",
        object_id=str(queued.get("queue_id") or "") or None,
        payload_summary={"actor": actor, "target_branch": payload.target_branch},
    )

    if payload.process_now:
        proc_res = await merge_queue.process_next_merge_queue_item(
            settings,
            project_id=safe_pid,
            app=request.app,
            redis_client=getattr(request.app.state, "redis", None),
        )
        return {"enqueued": queued, "processed": proc_res}
    return {"enqueued": queued}


@router.post("/internal/projects/{project_id}/merge-queue/process-next")
async def process_next_project_merge_queue_route(
    request: Request,
    project_id: str,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Run `AGENT-07-VC` Automated Rebase + Preservation-Gate verification on the queue head."""
    import orchestrator.main as _main

    settings = request.app.state.settings
    _require_merge_queue_enabled(settings)
    safe_pid = _validate_id(project_id, "project_id")
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access, settings, auth, safe_pid, resource_label="merge_queue"
    )
    return await merge_queue.process_next_merge_queue_item(
        settings,
        project_id=safe_pid,
        app=request.app,
        redis_client=getattr(request.app.state, "redis", None),
    )


@router.post("/internal/projects/{project_id}/merge-queue/{queue_id}/resolve-conflict")
async def resolve_merge_queue_conflict_route(
    request: Request,
    project_id: str,
    queue_id: str,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Spawn a single-specialist `DEBUG_REPAIR` mission for an escalated Merge Queue item."""
    import orchestrator.main as _main

    settings = request.app.state.settings
    _require_merge_queue_enabled(settings)
    safe_pid = _validate_id(project_id, "project_id")
    safe_qid = _validate_id(queue_id, "queue_id")
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access, settings, auth, safe_pid, resource_label="merge_queue"
    )
    try:
        res = await asyncio.to_thread(
            merge_queue.spawn_conflict_resolution_mission,
            settings,
            project_id=safe_pid,
            queue_id=safe_qid,
        )
        repair_mid = str(res.get("repair_mission_id") or "").strip()
        if repair_mid:
            _start_mission_lifecycles(request.app, settings, [repair_mid])
        return res
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
