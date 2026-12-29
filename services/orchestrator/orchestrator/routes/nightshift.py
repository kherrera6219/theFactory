"""routes/nightshift.py — Orchestrator endpoints for Night Shift & Executive Decision Inbox.

Exposes per-project CFO-capped maintenance policy configuration, manual read-only dry-run
triggers, Executive Decision Inbox queries, and human CTO approval/dismissal actions.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import storage_nightshift, storage_projects
from ..auth import AuthContext
from ..models import MissionCreate, MissionType, OutputMode
from ..nightshift_scheduler import execute_project_nightshift_run
from ..review_policy import _review_approval_digest
from ..tools_types import wrap_untrusted_content
from ._deps import INTERNAL_AUTH_DEP, MUTATION_AUTH_DEP
from .missions_crud import create_mission

router = APIRouter()
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _clean_id(value: str, label: str) -> str:
    cleaned = str(value or "").strip()
    if not _SAFE_ID_RE.fullmatch(cleaned) or ".." in cleaned:
        raise HTTPException(status_code=400, detail=f"invalid {label}")
    return cleaned


class NightShiftPolicyUpsertRequest(BaseModel):
    """Request payload for updating a project's opt-in Night Shift policy."""

    enabled: bool = False
    manual_path_verified: bool | None = None
    cron_expr: str = Field(default="0 2 * * *", min_length=5, max_length=64)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    nightly_cap_usd: float = Field(default=0.5, ge=0.0, le=500.0)
    weekly_cap_usd: float = Field(default=2.5, ge=0.0, le=2500.0)
    routing_mode: str = Field(default="tier4_economy", max_length=32)
    ollama_model: str | None = Field(default=None, max_length=120)
    enabled_jobs: list[str] | None = None
    pause_when_active_missions: bool = True
    emergency_stopped: bool = False


class ProposalApproveRequest(BaseModel):
    """Request payload for human CTO approval of a Night Shift proposal."""

    decided_by: str = Field(default="cto-operator", min_length=1, max_length=120)
    target_language: str = Field(default="python", min_length=1, max_length=32)
    spend_cap_usd: float | None = Field(default=None, ge=0.05, le=250.0)
    operator_note: str | None = Field(default=None, max_length=1000)


class ProposalDismissRequest(BaseModel):
    """Request payload for snoozing or dismissing a Night Shift proposal."""

    action: str = Field(default="dismissed", pattern="^(dismissed|snoozed)$")
    decided_by: str = Field(default="cto-operator", min_length=1, max_length=120)
    suppress_future_duplicates: bool = True


async def append_nightshift_operational_alerts(
    app: Any,
    alerts: list[dict[str, Any]],
    *,
    ack_states: dict[str, str],
) -> None:
    """Append aggregated Night Shift inbox / CFO cap alerts to the operations alert feed."""
    digest = await asyncio.to_thread(
        storage_nightshift.get_nightshift_global_digest, app.state.settings
    )
    now = datetime.now(UTC).isoformat()
    pending = int(digest.get("pending_proposals_count") or 0)
    high_crit = int(digest.get("high_critical_pending_count") or 0)
    if pending > 0:
        alerts.append(
            {
                "alert_id": "nightshift-proposals-pending",
                "severity": "high" if high_crit > 0 else "low",
                "state": ack_states.get("nightshift-proposals-pending", "open"),
                "title": f"{pending} Night Shift proposal(s) awaiting CTO decision",
                "source": "nightshift-department",
                "created_at": now,
                "recommendation": (
                    "Open the Executive Decision Inbox to review diffs, evidence, "
                    "and approve or dismiss morning proposals."
                ),
            }
        )
    if int(digest.get("budget_capped_runs_24h") or 0) > 0:
        alerts.append(
            {
                "alert_id": "nightshift-budget-cap-reached",
                "severity": "medium",
                "state": ack_states.get("nightshift-budget-cap-reached", "open"),
                "title": "Night Shift run paused at CFO spend cap",
                "source": "AGENT-04-ACCOUNTANT",
                "created_at": now,
                "recommendation": (
                    "Review 24h/7d Night Shift spend ($0 local Ollama or TIER_4 "
                    "economy routing available)."
                ),
            }
        )


@router.get("/internal/projects/{project_id}/nightshift-policy")
async def get_project_nightshift_policy(
    request: Request,
    project_id: str,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Return the persisted Night Shift maintenance policy for *project_id*."""
    import orchestrator.main as _main

    pid = _clean_id(project_id, "project_id")
    await _main._ensure_db_ready(request.app)
    return await asyncio.to_thread(
        storage_nightshift.get_nightshift_policy, request.app.state.settings, pid
    )


@router.put("/internal/projects/{project_id}/nightshift-policy")
@router.post("/internal/projects/{project_id}/nightshift-policy", include_in_schema=False)
async def put_project_nightshift_policy(
    request: Request,
    project_id: str,
    payload: NightShiftPolicyUpsertRequest,
    _: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Create or update a project's opt-in CFO-capped Night Shift policy."""
    import orchestrator.main as _main

    pid = _clean_id(project_id, "project_id")
    await _main._ensure_db_ready(request.app)
    settings = request.app.state.settings
    verified = payload.manual_path_verified
    if verified is None:
        versions = await asyncio.to_thread(
            storage_projects.list_accepted_versions, settings, pid, limit=1
        )
        verified = len(versions) > 0
    try:
        return await asyncio.to_thread(
            storage_nightshift.upsert_nightshift_policy,
            settings,
            project_id=pid,
            enabled=payload.enabled,
            manual_path_verified=bool(verified),
            cron_expr=payload.cron_expr,
            timezone=payload.timezone,
            nightly_cap_usd=payload.nightly_cap_usd,
            weekly_cap_usd=payload.weekly_cap_usd,
            routing_mode=payload.routing_mode,
            ollama_model=payload.ollama_model,
            enabled_jobs=payload.enabled_jobs,
            pause_when_active_missions=payload.pause_when_active_missions,
            emergency_stopped=payload.emergency_stopped,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/internal/projects/{project_id}/nightshift/trigger-dry-run")
async def trigger_project_nightshift_dry_run(
    request: Request,
    project_id: str,
    _: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Trigger an immediate read-only Night Shift maintenance sweep for *project_id*."""
    import orchestrator.main as _main

    pid = _clean_id(project_id, "project_id")
    await _main._ensure_db_ready(request.app)
    return await execute_project_nightshift_run(
        request.app,
        project_id=pid,
        ignore_active_missions=True,
    )


@router.get("/internal/nightshift/inbox")
async def get_nightshift_inbox(
    request: Request,
    project_id: str | None = Query(default=None, max_length=128),
    state: str = Query(default="pending_cto", max_length=40),
    limit: int = Query(default=50, ge=1, le=200),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Return the aggregated Executive Decision Inbox digest and proposal list."""
    import orchestrator.main as _main

    await _main._ensure_db_ready(request.app)
    clean_pid = _clean_id(project_id, "project_id") if project_id else None
    proposals, digest = await asyncio.gather(
        asyncio.to_thread(
            storage_nightshift.list_nightshift_proposals,
            request.app.state.settings,
            project_id=clean_pid,
            state=state,
            limit=limit,
        ),
        asyncio.to_thread(
            storage_nightshift.get_nightshift_global_digest,
            request.app.state.settings,
        ),
    )
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "digest": digest,
        "proposals": proposals,
    }


def _mission_type_for_proposal(kind: str) -> tuple[MissionType, OutputMode]:
    if kind == "dep_absorption_patch":
        return MissionType.reduce_dependencies, OutputMode.dependency_reduction
    if kind in {"security_license_finding", "cve_dep_hygiene"}:
        return MissionType.security_harden, OutputMode.apply_patch
    return MissionType.debug_repair, OutputMode.apply_patch


def _compute_approval_hmac(proposal: dict[str, Any], decided_by: str) -> str:
    payload_digest = _review_approval_digest(
        {
            "proposal_id": proposal["proposal_id"],
            "project_id": proposal["project_id"],
            "finding_fingerprint": proposal["finding_fingerprint"],
            "base_git_commit": proposal.get("base_git_commit"),
            "decided_by": decided_by,
        }
    )
    secret = os.getenv("APPROVAL_HMAC_SECRET", "").strip()
    if not secret:
        return payload_digest
    return hmac.new(secret.encode("utf-8"), payload_digest.encode("utf-8"), hashlib.sha256).hexdigest()


@router.post("/internal/nightshift/proposals/{proposal_id}/approve")
async def approve_nightshift_proposal(
    request: Request,
    proposal_id: str,
    payload: ProposalApproveRequest,
    _auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Approve a read-only Night Shift proposal and launch a standard brownfield fix mission."""
    import orchestrator.main as _main

    pid_clean = _clean_id(proposal_id, "proposal_id")
    await _main._ensure_db_ready(request.app)
    settings = request.app.state.settings
    proposal = await asyncio.to_thread(
        storage_nightshift.get_nightshift_proposal, settings, pid_clean
    )
    if proposal is None:
        raise HTTPException(status_code=404, detail="Night Shift proposal not found")
    if proposal["state"] == "approved_mission_launched":
        raise HTTPException(
            status_code=409,
            detail=f"Proposal already launched mission {proposal.get('spawned_mission_id')}",
        )

    m_type, out_mode = _mission_type_for_proposal(proposal["proposal_kind"])
    cap_usd = (
        float(payload.spend_cap_usd)
        if payload.spend_cap_usd is not None
        else max(0.25, float(proposal["estimated_fix_cost_usd"] or 0.50) * 1.5)
    )
    wrapped_patch = (
        wrap_untrusted_content(
            str(proposal["proposed_patch_text"])[:16_000],
            source=f"nightshift_trial:{proposal['proposal_id']}",
            kind="disposable_trial_diff",
        )
        if proposal.get("proposed_patch_text")
        else ""
    )
    prompt_lines = [
        f"Remediate CTO-approved Night Shift proposal {proposal['proposal_id']}: {proposal['title']}",
        f"Summary: {proposal['summary']}",
    ]
    if payload.operator_note:
        prompt_lines.append(f"CTO direction: {payload.operator_note}")
    if wrapped_patch:
        prompt_lines.append(f"Verified disposable trial diff context:\n{wrapped_patch}")

    mission_req = MissionCreate(
        mission_id=f"mission-nsfix-{uuid.uuid4().hex[:12]}",
        project_id=proposal["project_id"],
        prompt="\n\n".join(prompt_lines),
        requested_target_language=payload.target_language,
        mission_type=m_type,
        output_mode=out_mode,
        metadata={
            "project_id": proposal["project_id"],
            "nightshift_proposal_id": proposal["proposal_id"],
            "nightshift_base_commit": proposal.get("base_git_commit"),
            "spend_cap_usd": round(cap_usd, 4),
            "spend_cap_policy": "pause",
        },
    )
    created_mission = await create_mission(request, mission_req, _auth=_auth)
    sig = _compute_approval_hmac(proposal, payload.decided_by)
    updated = await asyncio.to_thread(
        storage_nightshift.update_nightshift_proposal_decision,
        settings,
        proposal_id=pid_clean,
        state="approved_mission_launched",
        decided_by=payload.decided_by,
        spawned_mission_id=created_mission.mission_id,
        approval_hmac=sig,
        suppress_fingerprint=False,
    )
    return {
        "proposal": updated,
        "spawned_mission_id": created_mission.mission_id,
        "approval_hmac": sig,
    }


@router.post("/internal/nightshift/proposals/{proposal_id}/dismiss")
async def dismiss_nightshift_proposal(
    request: Request,
    proposal_id: str,
    payload: ProposalDismissRequest,
    _: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Record a human CTO snooze or dismissal decision on a Night Shift proposal."""
    import orchestrator.main as _main

    pid_clean = _clean_id(proposal_id, "proposal_id")
    await _main._ensure_db_ready(request.app)
    updated = await asyncio.to_thread(
        storage_nightshift.update_nightshift_proposal_decision,
        request.app.state.settings,
        proposal_id=pid_clean,
        state=payload.action,
        decided_by=payload.decided_by,
        suppress_fingerprint=(
            payload.action == "dismissed" and payload.suppress_future_duplicates
        ),
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Night Shift proposal not found")
    return {"proposal": updated}
