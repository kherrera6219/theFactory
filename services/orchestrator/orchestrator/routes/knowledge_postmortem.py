"""Internal authenticated routes for AGENT-06-IS post-mortem draft Knowledge Pack promotion."""

from __future__ import annotations

import asyncio
import hashlib
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..auth import AuthContext
from ..knowledge_postmortem import (
    discover_postmortem_candidates,
    resolve_custom_packs_dir,
    resolve_project_pack_owner,
    synthesize_and_stage_postmortem_pack,
)
from ..project_audit import record_project_event
from ._deps import ADMIN_AUTH_DEP, INTERNAL_AUTH_DEP, require_admin_role
from .knowledge_packs import (
    _actor_id,
    _build_scope_authorizer,
    _build_service,
    _handle_domain_error,
)

router = APIRouter(prefix="/internal/knowledge-packs/postmortem", tags=["knowledge-packs"])


class PromotePostmortemRequest(BaseModel):
    """Payload to synthesize and stage a project-scoped draft Knowledge Pack."""

    project_id: str = Field(..., min_length=1, max_length=128)
    candidate_id: str | None = Field(default=None, max_length=128)
    title: str | None = Field(default=None, max_length=200)
    summary: str | None = Field(default=None, max_length=1000)
    language: str = Field(default="general", max_length=32)
    topic: str = Field(default="repair_pattern", max_length=64)
    category: str = Field(default="rqca_verified_repair", max_length=64)
    idempotency_key: str = Field(default="", max_length=256)


def _ensure_postmortem_enabled(request: Request) -> Any:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        from ..settings import load_settings

        settings = load_settings()
    if not getattr(settings, "postmortem_playbook_drafts_enabled", True):
        raise HTTPException(
            status_code=503,
            detail="Post-mortem playbook drafts are disabled (POSTMORTEM_PLAYBOOK_DRAFTS_ENABLED=false)",
        )
    return settings


@router.get("/candidates")
def list_postmortem_candidates(
    request: Request,
    project_id: str = Query(..., min_length=1, max_length=128),
    min_recurrence: int = Query(default=2, ge=1, le=20),
    auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """List recurring RQCA repair and CTO review patterns eligible for draft playbooks."""
    settings = _ensure_postmortem_enabled(request)
    tenant_id = str(getattr(auth, "tenant_id", "") or "").strip()
    owner = resolve_project_pack_owner(project_id, tenant_id)
    authorize_fn = _build_scope_authorizer(auth, settings)
    if not authorize_fn("project", owner):
        raise HTTPException(status_code=403, detail="cross-tenant postmortem candidate access denied")

    candidates = discover_postmortem_candidates(
        settings,
        project_id=project_id,
        tenant_id=tenant_id,
        min_recurrence=min_recurrence,
    )
    return {
        "project_id": project_id,
        "owner": owner,
        "count": len(candidates),
        "candidates": candidates,
    }


@router.post("/promote")
def promote_postmortem_candidate(
    body: PromotePostmortemRequest,
    request: Request,
    auth: AuthContext = ADMIN_AUTH_DEP,
) -> dict[str, Any]:
    """Synthesize a custom project draft Knowledge Pack and stage it (`state='staged'`)."""
    require_admin_role(auth, action="postmortem pack promotion")
    settings = _ensure_postmortem_enabled(request)
    tenant_id = str(getattr(auth, "tenant_id", "") or "").strip()
    owner = resolve_project_pack_owner(body.project_id, tenant_id)
    authorize_fn = _build_scope_authorizer(auth, settings)
    if not authorize_fn("project", owner):
        raise HTTPException(status_code=403, detail="cross-tenant postmortem pack staging denied")

    service = _build_service(request)
    custom_dir = resolve_custom_packs_dir(settings)
    if custom_dir not in service.extra_catalog_dirs:
        service.extra_catalog_dirs = (*service.extra_catalog_dirs, custom_dir)

    selected_cand: dict[str, Any] | None = None
    if body.candidate_id:
        discovered = discover_postmortem_candidates(
            settings,
            project_id=body.project_id,
            tenant_id=tenant_id,
            min_recurrence=1,
        )
        selected_cand = next(
            (c for c in discovered if c.get("candidate_id") == body.candidate_id),
            None,
        )
    if selected_cand is None:
        if not (body.title and body.summary):
            raise HTTPException(
                status_code=404,
                detail="candidate_id not found; supply title and summary for direct draft synthesis.",
            )
        selected_cand = {
            "candidate_id": body.candidate_id
            or "pmc-manual-"
            + hashlib.sha256(f"{body.title}\n{body.summary}".encode()).hexdigest()[:12],
            "title": body.title,
            "summary": body.summary,
            "language": body.language,
            "topic": body.topic,
            "category": body.category,
            "recurrence_count": 1,
            "mission_ids": [],
        }

    try:
        staged = synthesize_and_stage_postmortem_pack(
            service=service,
            candidate=selected_cand,
            project_id=body.project_id,
            tenant_id=tenant_id,
            operator_id=_actor_id(auth, request),
            idempotency_key=body.idempotency_key,
            settings=settings,
        )
    except Exception as exc:  # noqa: BLE001
        raise _handle_domain_error(exc) from exc
    # This route runs in a worker thread, which has no event loop of its own.
    asyncio.run(
        record_project_event(
            request.app,
            project_id=body.project_id,
            event_type="POSTMORTEM_PLAYBOOK_STAGED",
            object_type="knowledge_pack",
            object_id=str(staged["pack_id"]),
            agent_id="AGENT-06-IS",
            tenant_id=tenant_id or None,
            payload_summary={"actor": _actor_id(auth, request), "entry_id": staged["entry_id"]},
        )
    )
    return staged
