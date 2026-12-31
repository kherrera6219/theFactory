"""FastAPI routes for Multi-Department Contract-Locked Epics (Pillar 3)."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import epic_orchestrator, storage_epics
from ..auth import AuthContext
from ..project_bus import ComponentCycleError, UnresolvedContractChangeError
from ..sow_store import StaleBaseError
from ._deps import INTERNAL_AUTH_DEP, MUTATION_AUTH_DEP, enforce_project_tenant_access

router = APIRouter()

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _clean_id(raw: str, label: str) -> str:
    cleaned = str(raw or "").strip()
    if not _SAFE_ID_RE.fullmatch(cleaned) or ".." in cleaned:
        raise HTTPException(status_code=400, detail=f"invalid {label}")
    return cleaned


def _require_epics_enabled(settings: Any) -> None:
    if not bool(getattr(settings, "multi_department_epics_enabled", False)):
        raise HTTPException(
            status_code=409,
            detail=(
                "Multi-Department Contract Epics are disabled. "
                "Set MULTI_DEPARTMENT_EPICS_ENABLED=true to opt in."
            ),
        )


class EpicComponentCreatePayload(BaseModel):
    """Single-specialist component specification inside a Multi-Department Epic."""

    component_id: str = Field(min_length=1, max_length=120)
    title: str | None = Field(default=None, max_length=240)
    target_language: str = Field(default="python", min_length=1, max_length=64)
    subpath: str | None = Field(default=None, max_length=240)
    depends_on: list[Any] = Field(default_factory=list)
    estimated_usd: float = Field(default=0.35, ge=0.0, le=500.0)
    max_reservation_usd: float | None = Field(default=None, ge=0.0, le=500.0)
    prompt: str = Field(default="", max_length=4000)


class EpicCreatePayload(BaseModel):
    """Request payload for drafting a Multi-Department Epic RFC."""

    title: str = Field(min_length=2, max_length=300)
    prompt: str = Field(min_length=3, max_length=8000)
    components: list[EpicComponentCreatePayload] = Field(min_length=1, max_length=12)
    api_endpoints: list[dict[str, Any]] | None = None
    ui_consumers: list[dict[str, Any]] | None = None
    sql_migrations: list[dict[str, Any]] | None = None
    budget_cap_usd: float | None = Field(default=None, gt=0.0, le=2000.0)
    require_human_rfc_approval: bool = True
    enable_designer_prototype: bool = False
    prototype_views: list[dict[str, Any]] | None = None


class EpicRfcApprovePayload(BaseModel):
    """Approval request freezing an Architect RFC contract."""

    approved_by: str = Field(default="operator", min_length=1, max_length=160)
    spawn_children: bool = True
    start_lifecycle: bool = True


class EpicPrototypeReviewPayload(BaseModel):
    """Per-view approval/rejection payload for ``AGENT-42-DESIGNER`` prototype sign-off."""

    view_id: str = Field(min_length=1, max_length=120)
    decision: str = Field(pattern="^(approved|rejected)$")
    comment: str | None = Field(default=None, max_length=1000)
    reviewer: str = Field(default="operator", max_length=160)
    spawn_children: bool = True
    start_lifecycle: bool = True


class EpicContractAmendPayload(BaseModel):
    """Change-order request amending an Epic interface contract."""

    changed_component_id: str = Field(min_length=1, max_length=120)
    base_contract_digest: str = Field(min_length=8, max_length=128)
    proposed_endpoints: list[dict[str, Any]] = Field(min_length=1, max_length=30)


@router.get("/internal/projects/{project_id}/epics")
async def list_epics_endpoint(
    request: Request,
    project_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    auth: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main  # noqa: PLC0415

    safe_pid = _clean_id(project_id, "project_id")
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access,
        request.app.state.settings,
        auth,
        safe_pid,
        resource_label="epic",
    )
    return await asyncio.to_thread(
        storage_epics.list_project_epics, request.app.state.settings, safe_pid, limit=limit
    )


@router.post("/internal/projects/{project_id}/epics", status_code=201)
async def create_epic_endpoint(
    request: Request,
    project_id: str,
    payload: EpicCreatePayload,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main  # noqa: PLC0415

    safe_pid = _clean_id(project_id, "project_id")
    settings = request.app.state.settings
    _require_epics_enabled(settings)
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access, settings, auth, safe_pid, resource_label="epic"
    )
    try:
        return await epic_orchestrator.create_fullstack_epic(
            settings=settings,
            project_id=safe_pid,
            title=payload.title,
            prompt=payload.prompt,
            components=[c.model_dump() for c in payload.components],
            api_endpoints=payload.api_endpoints,
            ui_consumers=payload.ui_consumers,
            sql_migrations=payload.sql_migrations,
            budget_cap_usd=payload.budget_cap_usd,
            require_human_rfc_approval=payload.require_human_rfc_approval,
            enable_designer_prototype=payload.enable_designer_prototype,
            prototype_views=payload.prototype_views,
        )
    except (ComponentCycleError, UnresolvedContractChangeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/internal/projects/{project_id}/epics/{epic_id}")
async def get_epic_endpoint(
    request: Request,
    project_id: str,
    epic_id: str,
    auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main  # noqa: PLC0415

    safe_pid = _clean_id(project_id, "project_id")
    safe_eid = _clean_id(epic_id, "epic_id")
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access,
        request.app.state.settings,
        auth,
        safe_pid,
        resource_label="epic",
    )
    epic = await asyncio.to_thread(
        storage_epics.fetch_project_epic, request.app.state.settings, safe_pid, safe_eid
    )
    if epic is None:
        raise HTTPException(status_code=404, detail="epic not found")
    return epic


@router.post("/internal/projects/{project_id}/epics/{epic_id}/approve-rfc")
async def approve_epic_rfc_endpoint(
    request: Request,
    project_id: str,
    epic_id: str,
    payload: EpicRfcApprovePayload,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main  # noqa: PLC0415

    safe_pid = _clean_id(project_id, "project_id")
    safe_eid = _clean_id(epic_id, "epic_id")
    settings = request.app.state.settings
    _require_epics_enabled(settings)
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access, settings, auth, safe_pid, resource_label="epic"
    )
    actor = str(auth.operator_id or payload.approved_by or "operator").strip() or "operator"
    try:
        return await epic_orchestrator.approve_epic_rfc(
            app=request.app,
            settings=settings,
            project_id=safe_pid,
            epic_id=safe_eid,
            approved_by=actor,
            spawn_children=payload.spawn_children,
            start_lifecycle=payload.start_lifecycle,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="epic not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/internal/projects/{project_id}/epics/{epic_id}/prototype/review")
async def review_epic_prototype_endpoint(
    request: Request,
    project_id: str,
    epic_id: str,
    payload: EpicPrototypeReviewPayload,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main  # noqa: PLC0415

    safe_pid = _clean_id(project_id, "project_id")
    safe_eid = _clean_id(epic_id, "epic_id")
    settings = request.app.state.settings
    _require_epics_enabled(settings)
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access, settings, auth, safe_pid, resource_label="epic"
    )
    actor = str(auth.operator_id or payload.reviewer or "operator").strip() or "operator"
    try:
        return await epic_orchestrator.review_epic_prototype_view(
            app=request.app,
            settings=settings,
            project_id=safe_pid,
            epic_id=safe_eid,
            view_id=payload.view_id,
            decision=payload.decision,
            comment=payload.comment,
            reviewer=actor,
            spawn_children=payload.spawn_children,
            start_lifecycle=payload.start_lifecycle,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/internal/projects/{project_id}/epics/{epic_id}/amend-contract")
async def amend_epic_contract_endpoint(
    request: Request,
    project_id: str,
    epic_id: str,
    payload: EpicContractAmendPayload,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main  # noqa: PLC0415

    safe_pid = _clean_id(project_id, "project_id")
    safe_eid = _clean_id(epic_id, "epic_id")
    settings = request.app.state.settings
    _require_epics_enabled(settings)
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access, settings, auth, safe_pid, resource_label="epic"
    )
    try:
        return await epic_orchestrator.amend_epic_contract(
            settings=settings,
            project_id=safe_pid,
            epic_id=safe_eid,
            changed_component_id=payload.changed_component_id,
            proposed_endpoints=payload.proposed_endpoints,
            base_contract_digest=payload.base_contract_digest,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="epic not found") from exc
    except StaleBaseError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/internal/projects/{project_id}/epics/{epic_id}/verify-integration")
async def verify_epic_integration_endpoint(
    request: Request,
    project_id: str,
    epic_id: str,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main  # noqa: PLC0415

    safe_pid = _clean_id(project_id, "project_id")
    safe_eid = _clean_id(epic_id, "epic_id")
    settings = request.app.state.settings
    _require_epics_enabled(settings)
    await _main._ensure_db_ready(request.app)
    await asyncio.to_thread(
        enforce_project_tenant_access, settings, auth, safe_pid, resource_label="epic"
    )
    try:
        return await epic_orchestrator.verify_epic_integration(
            app=request.app,
            settings=settings,
            project_id=safe_pid,
            epic_id=safe_eid,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="epic not found") from exc
    except epic_orchestrator.EpicNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
