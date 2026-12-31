"""routes/nightshift.py — Orchestrator endpoints for Night Shift & Executive Decision Inbox.

Exposes per-project CFO-capped maintenance policy configuration, manual read-only dry-run
triggers, Executive Decision Inbox queries, and human CTO approval/dismissal actions.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import os
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import storage_nightshift, storage_projects
from ..audit_events import record_audit_event
from ..auth import AuthContext
from ..models import MissionCreate, MissionType, OutputMode
from ..nightshift_approval import (
    ProposalCodeUnavailableError,
    discard_proposal_workspace,
    prepare_proposal_workspace,
)
from ..nightshift_scheduler import (
    execute_project_nightshift_run,
    resolve_source_classification,
)
from ..project_audit import record_project_event
from ..review_policy import _review_approval_digest
from ..tools_types import wrap_untrusted_content
from ._deps import (
    INTERNAL_AUTH_DEP,
    MUTATION_AUTH_DEP,
    _actor_label,
    enforce_project_tenant_access,
    is_tenant_scoped_caller,
    resolve_project_tenant_id,
)
from .missions_crud import create_mission

LOGGER = logging.getLogger(__name__)
router = APIRouter()
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_STRICT_ENVS = frozenset({"production", "prod", "staging"})
_MAX_PROPOSAL_LOCKS = 256
_PROPOSAL_CLAIM_LOCKS: dict[str, asyncio.Lock] = {}
_PROPOSAL_COLS_SQL = (
    "proposal_id, run_id, project_id, base_version_id, base_git_commit, finding_fingerprint, "
    "proposal_kind, severity, title, summary, agent_id, evidence_json, proposed_patch_text, "
    "estimated_fix_cost_usd, run_spent_usd, state, spawned_mission_id, decided_by, decided_at, "
    "approval_hmac, created_at, updated_at"
)


def _get_proposal_claim_lock(proposal_id: str) -> asyncio.Lock:
    existing = _PROPOSAL_CLAIM_LOCKS.get(proposal_id)
    if existing is not None:
        return existing
    if len(_PROPOSAL_CLAIM_LOCKS) >= _MAX_PROPOSAL_LOCKS:
        for key, lock in list(_PROPOSAL_CLAIM_LOCKS.items()):
            if not lock.locked():
                _PROPOSAL_CLAIM_LOCKS.pop(key, None)
                if len(_PROPOSAL_CLAIM_LOCKS) < _MAX_PROPOSAL_LOCKS:
                    break
    lock = asyncio.Lock()
    _PROPOSAL_CLAIM_LOCKS[proposal_id] = lock
    return lock


def _is_native_proposal_update_fn() -> bool:
    fn = getattr(storage_nightshift, "update_nightshift_proposal_decision", None)
    return callable(fn) and getattr(fn, "__module__", None) == storage_nightshift.__name__


def _claim_proposal_sync(
    settings: Any,
    *,
    proposal_id: str,
    actor: str,
    mission_id: str,
    approval_hmac: str,
) -> dict[str, Any] | None:
    """Atomically transition a ``pending_cto`` proposal to claimed before launching a mission."""
    if _is_native_proposal_update_fn():
        with (
            storage_nightshift.get_connection() as conn,
            conn.transaction(),
            conn.cursor() as cur,
        ):
            cur.execute(
                f"UPDATE nightshift_proposals SET state = 'approved_mission_launched', "  # nosec B608
                f"spawned_mission_id = %s, decided_by = %s, decided_at = NOW(), "
                f"approval_hmac = %s, updated_at = NOW() "
                f"WHERE proposal_id = %s AND state = 'pending_cto' "
                f"RETURNING {_PROPOSAL_COLS_SQL}",
                (
                    mission_id,
                    str(actor or "operator").strip()[:160],
                    approval_hmac,
                    proposal_id,
                ),
            )
            row = cur.fetchone()
        return storage_nightshift._row_to_proposal(row) if row is not None else None
    return storage_nightshift.update_nightshift_proposal_decision(
        settings,
        proposal_id=proposal_id,
        state="approved_mission_launched",
        decided_by=actor,
        spawned_mission_id=mission_id,
        approval_hmac=approval_hmac,
        suppress_fingerprint=False,
    )


def _rollback_proposal_claim_sync(
    settings: Any,
    *,
    proposal_id: str,
    claimed_mission_id: str,
) -> None:
    """Release an approval claim back to ``pending_cto`` if mission creation fails."""
    if _is_native_proposal_update_fn():
        with (
            storage_nightshift.get_connection() as conn,
            conn.transaction(),
            conn.cursor() as cur,
        ):
            cur.execute(
                "UPDATE nightshift_proposals SET state = 'pending_cto', "
                "spawned_mission_id = NULL, decided_by = NULL, decided_at = NULL, "
                "approval_hmac = NULL, updated_at = NOW() "
                "WHERE proposal_id = %s AND state = 'approved_mission_launched' "
                "AND spawned_mission_id = %s",
                (proposal_id, claimed_mission_id),
            )
        return
    storage_nightshift.update_nightshift_proposal_decision(
        settings,
        proposal_id=proposal_id,
        state="pending_cto",
        decided_by="system-rollback",
        spawned_mission_id=None,
        approval_hmac=None,
        suppress_fingerprint=False,
    )


def _reconcile_spawned_mission_id_sync(
    settings: Any,
    *,
    proposal_id: str,
    claimed_mission_id: str,
    actual_mission_id: str,
    actor: str,
    approval_hmac: str,
) -> dict[str, Any] | None:
    """Keep ``spawned_mission_id`` aligned if ``create_mission`` returns a different ID."""
    if _is_native_proposal_update_fn():
        with (
            storage_nightshift.get_connection() as conn,
            conn.transaction(),
            conn.cursor() as cur,
        ):
            cur.execute(
                f"UPDATE nightshift_proposals SET spawned_mission_id = %s, updated_at = NOW() "  # nosec B608
                f"WHERE proposal_id = %s AND spawned_mission_id = %s "
                f"RETURNING {_PROPOSAL_COLS_SQL}",
                (actual_mission_id, proposal_id, claimed_mission_id),
            )
            row = cur.fetchone()
        return storage_nightshift._row_to_proposal(row) if row is not None else None
    return storage_nightshift.update_nightshift_proposal_decision(
        settings,
        proposal_id=proposal_id,
        state="approved_mission_launched",
        decided_by=actor,
        spawned_mission_id=actual_mission_id,
        approval_hmac=approval_hmac,
        suppress_fingerprint=False,
    )


async def _emit_nightshift_audit(
    app: Any,
    *,
    event_type: str,
    project_id: str,
    actor: str,
    mission_id: str | None = None,
    mission: Any = None,
    status: str = "SUCCESS",
    summary: dict[str, Any] | None = None,
) -> None:
    payload_summary = {"project_id": project_id, "actor": actor, **(summary or {})}
    LOGGER.info(
        "nightshift_audit event=%s project_id=%s actor=%s status=%s mission_id=%s",
        event_type,
        project_id,
        actor,
        status,
        mission_id or "",
    )
    target_mid = mission_id or (getattr(mission, "mission_id", None) if mission is not None else None)
    if not target_mid:
        await record_project_event(
            app,
            project_id=project_id,
            event_type=event_type,
            status=status,
            object_type="nightshift",
            object_id=project_id,
            payload_summary=payload_summary,
        )
        return
    try:
        await record_audit_event(
            app,
            mission_id=str(target_mid),
            mission=mission,
            agent_id="AGENT-02-CEO",
            service_name="orchestrator",
            event_type=event_type,
            status=status,
            object_type="nightshift",
            object_id=project_id,
            payload_summary=payload_summary,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "nightshift_audit_write_failed event=%s project_id=%s err=%s",
            event_type,
            project_id,
            exc,
        )


def _filter_inbox_for_tenant(
    settings: Any,
    auth: AuthContext,
    proposals: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Filter inbox proposals and build tenant-scoped digest counts when isolation is active."""
    if not is_tenant_scoped_caller(settings, auth):
        return proposals, None
    if not auth.tenant_id:
        raise HTTPException(status_code=403, detail="cross-tenant nightshift inbox access denied")
    tenant_cache: dict[str, str | None] = {}
    visible: list[dict[str, Any]] = []
    for item in proposals:
        item_pid = str(item.get("project_id") or "").strip()
        if item_pid not in tenant_cache:
            tenant_cache[item_pid] = resolve_project_tenant_id(settings, item_pid)
        if tenant_cache[item_pid] == auth.tenant_id:
            visible.append(item)
    pending = [p for p in visible if p.get("state") == "pending_cto"]
    high_crit = [p for p in pending if str(p.get("severity") or "").lower() in {"critical", "high"}]
    approved = [p for p in visible if p.get("state") == "approved_mission_launched"]
    scoped_digest: dict[str, Any] = {
        "tenant_scoped": True,
        "tenant_id": auth.tenant_id,
        "scheduler_enabled": bool(getattr(settings, "nightshift_scheduler_enabled", False)),
        "pending_proposals_count": len(pending),
        "high_critical_pending_count": len(high_crit),
        "approved_missions_count": len(approved),
    }
    return visible, scoped_digest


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
    # Detected from the project when omitted.
    target_language: str | None = Field(default=None, min_length=1, max_length=32)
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
    await asyncio.to_thread(
        enforce_project_tenant_access,
        request.app.state.settings,
        _,
        pid,
        resource_label="nightshift_policy",
    )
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
    await asyncio.to_thread(
        enforce_project_tenant_access,
        settings,
        _,
        pid,
        resource_label="nightshift_policy",
    )
    verified = payload.manual_path_verified
    if verified is None:
        versions = await asyncio.to_thread(
            storage_projects.list_accepted_versions, settings, pid, limit=1
        )
        verified = len(versions) > 0
    try:
        updated = await asyncio.to_thread(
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
    event_type = "nightshift.emergency_stop" if payload.emergency_stopped else "nightshift.policy_updated"
    await _emit_nightshift_audit(
        request.app,
        event_type=event_type,
        project_id=pid,
        actor=_actor_label(_),
        summary={
            "enabled": payload.enabled,
            "emergency_stopped": payload.emergency_stopped,
            "nightly_cap_usd": payload.nightly_cap_usd,
            "weekly_cap_usd": payload.weekly_cap_usd,
            "routing_mode": payload.routing_mode,
        },
    )
    return updated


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
    await asyncio.to_thread(
        enforce_project_tenant_access,
        request.app.state.settings,
        _,
        pid,
        resource_label="nightshift",
    )
    result = await execute_project_nightshift_run(
        request.app,
        project_id=pid,
        ignore_active_missions=True,
    )
    raw_run = result.get("run") if isinstance(result, dict) else None
    run_info: dict[str, Any] = raw_run if isinstance(raw_run, dict) else {}
    await _emit_nightshift_audit(
        request.app,
        event_type="nightshift.dry_run",
        project_id=pid,
        actor=_actor_label(_),
        mission_id=str(run_info.get("system_mission_id") or "") or None,
        status="SUCCESS" if result.get("executed") else "SKIPPED",
        summary={"reason": result.get("reason"), "executed": bool(result.get("executed"))},
    )
    return result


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
    settings = request.app.state.settings
    clean_pid = _clean_id(project_id, "project_id") if project_id else None
    if clean_pid:
        await asyncio.to_thread(
            enforce_project_tenant_access,
            settings,
            _,
            clean_pid,
            resource_label="nightshift_inbox",
        )
    proposals = await asyncio.to_thread(
        storage_nightshift.list_nightshift_proposals,
        settings,
        project_id=clean_pid,
        state=state,
        limit=limit,
    )
    visible_proposals, scoped_digest = await asyncio.to_thread(
        _filter_inbox_for_tenant, settings, _, proposals
    )
    if scoped_digest is None:
        digest = await asyncio.to_thread(storage_nightshift.get_nightshift_global_digest, settings)
    else:
        digest = scoped_digest
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "digest": digest,
        "proposals": visible_proposals,
    }


def _mission_type_for_proposal(kind: str) -> tuple[MissionType, OutputMode]:
    if kind == "dep_absorption_patch":
        return MissionType.reduce_dependencies, OutputMode.dependency_reduction
    if kind in {"security_license_finding", "cve_dep_hygiene"}:
        return MissionType.security_harden, OutputMode.apply_patch
    return MissionType.debug_repair, OutputMode.apply_patch


def _compute_approval_hmac(
    proposal: dict[str, Any],
    decided_by: str,
    *,
    settings: Any = None,
) -> str:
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
        env = str(
            getattr(settings, "environment", None) or os.getenv("ENVIRONMENT", "development")
        ).strip().lower()
        if env in _STRICT_ENVS:
            raise HTTPException(
                status_code=503,
                detail="APPROVAL_HMAC_SECRET must be configured in non-development environments",
            )
        LOGGER.warning(
            "APPROVAL_HMAC_SECRET unset in %s; emitting explicit unsigned dev digest for proposal %s",
            env,
            proposal.get("proposal_id"),
        )
        return f"unsigned-dev-sha256:{payload_digest}"
    return hmac.new(secret.encode("utf-8"), payload_digest.encode("utf-8"), hashlib.sha256).hexdigest()


def _build_approval_mission_request(
    proposal: dict[str, Any],
    payload: ProposalApproveRequest,
    auth: AuthContext,
    mission_id: str,
    workspace: dict[str, Any],
    data_classification: str | None,
    language: str,
) -> MissionCreate:
    m_type, out_mode = _mission_type_for_proposal(proposal["proposal_kind"])
    cap_usd = (
        float(payload.spend_cap_usd)
        if payload.spend_cap_usd is not None
        else max(0.25, float(proposal["estimated_fix_cost_usd"] or 0.50) * 1.5)
    )
    wrapped_title = wrap_untrusted_content(
        str(proposal.get("title") or "")[:300],
        source=f"nightshift_proposal:{proposal['proposal_id']}",
        kind="proposal_title",
    )
    wrapped_summary = wrap_untrusted_content(
        str(proposal.get("summary") or "")[:2000],
        source=f"nightshift_proposal:{proposal['proposal_id']}",
        kind="proposal_summary",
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
        f"Remediate CTO-approved Night Shift proposal {proposal['proposal_id']}:\n{wrapped_title}",
        f"Summary:\n{wrapped_summary}",
    ]
    if payload.operator_note:
        wrapped_note = wrap_untrusted_content(
            str(payload.operator_note)[:1000],
            source=f"nightshift_operator_note:{proposal['proposal_id']}",
            kind="operator_note",
        )
        prompt_lines.append(f"CTO direction:\n{wrapped_note}")
    if wrapped_patch:
        prompt_lines.append(f"Verified disposable trial diff context:\n{wrapped_patch}")

    return MissionCreate(
        mission_id=mission_id,
        project_id=proposal["project_id"],
        prompt="\n\n".join(prompt_lines),
        requested_target_language=payload.target_language or language,
        mission_type=m_type,
        output_mode=out_mode,
        metadata={
            "project_id": proposal["project_id"],
            "nightshift_proposal_id": proposal["proposal_id"],
            "nightshift_base_commit": proposal.get("base_git_commit"),
            "spend_cap_usd": round(cap_usd, 4),
            "spend_cap_policy": "pause",
            "workspace": workspace,
            **({"data_classification": data_classification} if data_classification else {}),
            **({"tenant_id": auth.tenant_id} if auth.tenant_id else {}),
        },
    )


def _raise_for_non_pending_proposal(proposal: dict[str, Any]) -> None:
    state = str(proposal.get("state") or "")
    if state == "approved_mission_launched":
        raise HTTPException(
            status_code=409,
            detail=f"Proposal already launched mission {proposal.get('spawned_mission_id')}",
        )
    if state != "pending_cto":
        raise HTTPException(
            status_code=409,
            detail=f"Proposal is in state '{state}' and cannot be approved",
        )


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
    await asyncio.to_thread(
        enforce_project_tenant_access,
        settings,
        _auth,
        str(proposal["project_id"]),
        resource_label="nightshift_proposal",
    )
    _raise_for_non_pending_proposal(proposal)

    actor = _actor_label(_auth, payload.decided_by)
    # Verify HMAC configuration BEFORE claiming or spawning so strict envs fail closed cleanly.
    sig = _compute_approval_hmac(proposal, actor, settings=settings)
    claimed_mission_id = f"mission-nsfix-{uuid.uuid4().hex[:12]}"
    try:
        ws, language = await asyncio.to_thread(
            prepare_proposal_workspace, settings, proposal, mission_id=claimed_mission_id
        )
    except ProposalCodeUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    mission_req = _build_approval_mission_request(
        proposal,
        payload,
        _auth,
        claimed_mission_id,
        workspace={
            "workspace_id": ws.workspace_id,
            "base_commit": ws.base_commit,
            "branch": ws.branch_name,
        },
        language=language,
        data_classification=await asyncio.to_thread(
            resolve_source_classification,
            settings,
            str(proposal["project_id"]),
            proposal.get("base_version_id"),
        ),
    )
    try:
        return await _launch_approved_proposal(
            request, proposal, mission_req, actor=actor, sig=sig, auth=_auth
        )
    except BaseException:
        await asyncio.to_thread(discard_proposal_workspace, ws)
        raise


async def _launch_approved_proposal(
    request: Request,
    proposal: dict[str, Any],
    mission_req: MissionCreate,
    *,
    actor: str,
    sig: str,
    auth: AuthContext,
) -> dict[str, Any]:
    """Claim the proposal, create its mission, and release the claim if that fails."""
    settings = request.app.state.settings
    pid_clean = str(proposal["proposal_id"])
    claimed_mission_id = mission_req.mission_id
    lock = _get_proposal_claim_lock(pid_clean)
    async with lock:
        fresh = await asyncio.to_thread(
            storage_nightshift.get_nightshift_proposal, settings, pid_clean
        )
        if fresh is None:
            raise HTTPException(status_code=404, detail="Night Shift proposal not found")
        _raise_for_non_pending_proposal(fresh)
        updated = await asyncio.to_thread(
            _claim_proposal_sync,
            settings,
            proposal_id=pid_clean,
            actor=actor,
            mission_id=claimed_mission_id,
            approval_hmac=sig,
        )
        if updated is None:
            conflict = await asyncio.to_thread(
                storage_nightshift.get_nightshift_proposal, settings, pid_clean
            )
            if conflict is not None:
                _raise_for_non_pending_proposal(conflict)
            raise HTTPException(
                status_code=409,
                detail="Proposal was already claimed by another approval request",
            )
        try:
            created_mission = await create_mission(request, mission_req, _auth=auth)
        except BaseException:
            try:
                await asyncio.to_thread(
                    _rollback_proposal_claim_sync,
                    settings,
                    proposal_id=pid_clean,
                    claimed_mission_id=claimed_mission_id,
                )
            except Exception as rollback_exc:  # noqa: BLE001
                LOGGER.warning(
                    "nightshift proposal rollback failed proposal_id=%s mission_id=%s err=%s",
                    pid_clean,
                    claimed_mission_id,
                    rollback_exc,
                )
            raise
        if created_mission.mission_id != claimed_mission_id:
            reconciled = await asyncio.to_thread(
                _reconcile_spawned_mission_id_sync,
                settings,
                proposal_id=pid_clean,
                claimed_mission_id=claimed_mission_id,
                actual_mission_id=created_mission.mission_id,
                actor=actor,
                approval_hmac=sig,
            )
            if reconciled is not None:
                updated = reconciled

    await _emit_nightshift_audit(
        request.app,
        event_type="NIGHTSHIFT_PROPOSAL_APPROVED",
        project_id=str(proposal["project_id"]),
        actor=actor,
        mission=created_mission,
        summary={
            "proposal_id": pid_clean,
            "spawned_mission_id": created_mission.mission_id,
            "approval_hmac_signed": not sig.startswith("unsigned-dev-sha256:"),
        },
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
    settings = request.app.state.settings
    existing = await asyncio.to_thread(
        storage_nightshift.get_nightshift_proposal, settings, pid_clean
    )
    if existing is None:
        raise HTTPException(status_code=404, detail="Night Shift proposal not found")
    await asyncio.to_thread(
        enforce_project_tenant_access,
        settings,
        _,
        str(existing["project_id"]),
        resource_label="nightshift_proposal",
    )
    actor = _actor_label(_, payload.decided_by)
    updated = await asyncio.to_thread(
        storage_nightshift.update_nightshift_proposal_decision,
        settings,
        proposal_id=pid_clean,
        state=payload.action,
        decided_by=actor,
        suppress_fingerprint=(
            payload.action == "dismissed" and payload.suppress_future_duplicates
        ),
    )
    if updated is None:
        raise HTTPException(status_code=409, detail="Proposal already launched a fix mission")
    await _emit_nightshift_audit(
        request.app,
        event_type=f"nightshift.proposal_{payload.action}",
        project_id=str(existing["project_id"]),
        actor=actor,
        summary={
            "proposal_id": pid_clean,
            "action": payload.action,
            "suppress_future_duplicates": bool(payload.suppress_future_duplicates),
        },
    )
    return {"proposal": updated}
