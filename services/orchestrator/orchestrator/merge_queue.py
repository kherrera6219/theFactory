"""AGENT-07-VC Automated Rebase + Preservation-Gate Merge Queue.

Serializes merges per project via Redis distributed lease (`shared_runtime.distributed_lock`),
rebases each verified mission branch onto the current integration head inside a disposable
`git worktree` (never mutating the mission's original workspace), re-runs baseline
preservation, runtime QC, and digest-bound requirement/security checks whenever the base
advanced, and atomically fast-forwards via CAS `git update-ref`.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shared_runtime.distributed_lock import (
    LeaseHandle,
    acquire_distributed_lease,
    renew_distributed_lease,
)
from shared_runtime.structured_logging import (
    correlation_log_context,
    mission_log_context,
    project_log_context,
)
from shared_runtime.tracing import start_linked_span

from . import storage_missions, storage_projects, storage_sprints
from .audit_events import record_audit_event
from .baseline_verification import evaluate_preservation_gate, load_workspace_baseline
from .expanded_roles import compute_artifact_digest, run_independent_requirement_validation
from .github_pr_exporter import generate_vc_changelog
from .merge_queue_checks import (
    keep_merged_commit_in_workspace,
    merge_ineligibility_reason,
    publish_merge_to_mirror,
    recheck_rebased_code,
    require_matching_sprint_ticket,
)
from .merge_queue_repair import spawn_conflict_resolution_mission
from .metrics_v310 import record_merge_queue_outcome
from .models import MissionRecord
from .project_identity import normalize_project_id
from .security_compliance import build_security_compliance_report
from .settings import Settings
from .workspace import MissionWorkspace, WorkspaceError, _run_git, workspace_from_mission_metadata
from .workspace_git_worktree import (
    cas_update_hub_branch,
    ensure_project_bare_hub,
    project_repo_hub_lock,
    prune_abandoned_worktrees,
    remove_worktree_workspace,
    resolve_project_hub_paths,
    validate_factory_push_branch,
)

LOGGER = logging.getLogger(__name__)


async def _maybe_await(val: Any) -> Any:
    return await val if inspect.isawaitable(val) else val


def enqueue_verified_mission(
    settings: Settings,
    *,
    project_id: str,
    mission_id: str,
    sprint_id: str | None = None,
    sprint_item_id: str | None = None,
    target_branch: str | None = None,
    approval_receipt: dict[str, Any] | None = None,
    enqueued_by: str = "operator",
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """Validate mission completion gates and append its workspace branch to the Merge Queue."""
    pid = normalize_project_id(project_id)
    mission = storage_missions.fetch_mission(settings, mission_id)
    if mission is None:
        raise LookupError(f"Mission {mission_id!r} not found")
    meta = mission.metadata if isinstance(mission.metadata, dict) else {}
    refusal = merge_ineligibility_reason(mission, pid)
    if refusal:
        raise ValueError(refusal)
    if sprint_id and sprint_item_id:
        require_matching_sprint_ticket(
            settings,
            project_id=pid,
            mission_id=mission_id,
            sprint_id=sprint_id,
            sprint_item_id=sprint_item_id,
        )
    ws = workspace_from_mission_metadata(meta, settings=settings)
    if ws is None:
        raise ValueError(f"Mission {mission_id!r} has no Git-backed workspace to merge.")

    resolved_target = str(target_branch or "").strip()
    if not resolved_target and sprint_id:
        sprint = storage_sprints.fetch_project_sprint(settings, pid, sprint_id)
        if isinstance(sprint, dict):
            resolved_target = str(sprint.get("integration_branch") or "").strip()
    resolved_target = validate_factory_push_branch(resolved_target or "factory/main")

    queue_item = storage_sprints.enqueue_merge_queue_item(
        settings,
        project_id=pid,
        mission_id=mission_id,
        source_branch=ws.branch_name,
        source_commit=ws.current_head(),
        target_branch=resolved_target,
        sprint_id=sprint_id,
        sprint_item_id=sprint_item_id,
        tenant_id=tenant_id or str(meta.get("tenant_id") or "") or None,
        enqueued_by=enqueued_by,
    )
    if sprint_id and sprint_item_id:
        storage_sprints.transition_sprint_item_column(
            settings,
            sprint_id,
            sprint_item_id,
            column_state="merge_queue",
            approval_receipt=approval_receipt,
            clear_blocker=True,
        )
    return queue_item


def _prepare_hub_for_queue_item(
    settings: Settings,
    *,
    project_id: str,
    source_ws: MissionWorkspace,
    target_branch: str,
    approved_commit: str,
) -> tuple[Path, str, str]:
    hub_dir, _cache_dir = resolve_project_hub_paths(project_id, settings=settings)
    if not (hub_dir / "HEAD").is_file():
        hub_dir, _base_sha = ensure_project_bare_hub(
            project_id,
            source_git_dir_or_ws=source_ws.workspace_dir,
            base_ref=source_ws.base_commit,
            integration_branch=target_branch,
            settings=settings,
        )
    # Merge the commit that was approved, not whatever the branch has moved to since.
    source_head = approved_commit or source_ws.current_head()
    mission_ref = f"refs/heads/thefactory/mq-src-{source_ws.workspace_id[:48]}"
    with project_repo_hub_lock(hub_dir):
        _run_git(
            hub_dir,
            [
                f"--git-dir={hub_dir}",
                "fetch",
                "--no-tags",
                str(source_ws.workspace_dir),
                f"+{source_head}:{mission_ref}",
            ],
        )
        t_proc = _run_git(
            hub_dir,
            [f"--git-dir={hub_dir}", "rev-parse", "--verify", "--quiet", f"refs/heads/{target_branch}"],
            check=False,
        )
        if t_proc.returncode != 0:
            _run_git(
                hub_dir,
                [f"--git-dir={hub_dir}", "update-ref", f"refs/heads/{target_branch}", source_ws.base_commit],
            )
            target_head = source_ws.base_commit
        else:
            target_head = str(t_proc.stdout).strip()
    return hub_dir, target_head, source_head


def _attempt_rebase_in_disposable_worktree(
    *,
    project_id: str,
    queue_id: str,
    hub_dir: Path,
    source_ws: MissionWorkspace,
    source_head: str,
    target_head: str,
    settings: Settings,
) -> tuple[MissionWorkspace | None, str | None, list[str]]:
    prune_abandoned_worktrees(hub_dir, name_prefix="ws-mq-", max_age_seconds=6 * 3600)
    mq_ws = MissionWorkspace.create_worktree_from_hub(
        project_id=project_id,
        hub_dir=hub_dir,
        base_commit=source_head,
        mission_id=f"mq-{queue_id}",
        workspace_id=f"ws-mq-{queue_id}",
        branch_name=f"thefactory/mq-{queue_id}",
        settings=settings,
    )
    if source_ws.base_commit == target_head:
        return mq_ws, mq_ws.current_head(), []

    try:
        _run_git(
            mq_ws.workspace_dir,
            ["rebase", "--onto", target_head, source_ws.base_commit],
        )
    except subprocess.CalledProcessError:
        u_proc = _run_git(
            mq_ws.workspace_dir,
            ["diff", "--name-only", "--diff-filter=U"],
            check=False,
        )
        conflicts = [
            line.strip() for line in str(u_proc.stdout or "").splitlines() if line.strip()
        ]
        if not conflicts:
            conflicts = source_ws.modified_files(source_ws.base_commit) or ["<conflict>"]
        _run_git(mq_ws.workspace_dir, ["rebase", "--abort"], check=False)
        remove_worktree_workspace(mq_ws)
        return None, None, conflicts

    return mq_ws, mq_ws.current_head(), []


def _collect_worktree_output_bundle(ws: MissionWorkspace, language: str) -> dict[str, Any]:
    files_list: list[dict[str, str]] = []
    bundle_chunks: list[str] = []
    for entry in ws.list_files():
        rel = str(entry["path"])
        try:
            content = ws.read_file(rel)
        except OSError:
            continue
        files_list.append({"path": rel, "content": content})
        bundle_chunks.append(f"## FILE {rel}\n{content}\n")
    joined = "\n".join(bundle_chunks)
    return {
        "language": language,
        "files": files_list,
        "generated_code": joined,
        "code": joined,
    }


async def _evaluate_mq_preservation(
    *,
    mq_ws: MissionWorkspace,
    source_ws: MissionWorkspace,
    meta: dict[str, Any],
    settings: Settings,
    preservation_runner: Callable[..., Any] | None,
) -> dict[str, Any]:
    baseline = meta.get("baseline")
    if not isinstance(baseline, dict):
        baseline = await asyncio.to_thread(load_workspace_baseline, source_ws)
    if preservation_runner is not None:
        res = await _maybe_await(preservation_runner(mq_ws, baseline=baseline, metadata=meta))
        return res if isinstance(res, dict) else {"verdict": "PRESERVED"}
    if isinstance(baseline, dict) and (
        baseline.get("command") or baseline.get("characterisation_files")
    ):
        deps_info = meta.get("dependency_provisioning")
        deps_dir = deps_info.get("dep_cache_dir") if isinstance(deps_info, dict) else None
        allowed = meta.get("behaviour_change_allowed")
        return await evaluate_preservation_gate(
            mq_ws,
            baseline=baseline,
            baseline_policy=str(meta.get("baseline_policy") or "must_pass_existing_tests"),
            behaviour_change_allowed=allowed if isinstance(allowed, list) else None,
            deps_dir=deps_dir,
            docker_bin=str(getattr(settings, "docker_bin", "docker") or "docker"),
            enforcement_enabled=True,
        )
    return {"verdict": "PRESERVED", "reason": "no_baseline_suite_configured"}


def _resolve_mq_equivalence_report(
    *,
    mission_id: str,
    meta: dict[str, Any],
    pres_res: dict[str, Any],
    rebased_digest: str,
    rebased_needed: bool,
) -> dict[str, Any]:
    raw_equiv = meta.get("equivalence_report")
    if isinstance(raw_equiv, dict) and raw_equiv:
        if not rebased_needed or raw_equiv.get("artifact_digest") == rebased_digest:
            return raw_equiv
        return {
            "report_id": f"mq-equivalence-stale-{mission_id}",
            "passed": False,
            "blocking": True,
            "status": "stale_rebased_equivalence",
            "expected_digest": rebased_digest,
            "observed_digest": raw_equiv.get("artifact_digest"),
        }
    pres_verdict = str(pres_res.get("verdict") or "PRESERVED").upper()
    return {
        "report_id": f"mq-preservation-{mission_id}",
        "passed": pres_verdict != "REGRESSED" and pres_res.get("blocking") is not True,
        "blocking": bool(pres_res.get("blocking")),
        "status": pres_verdict.lower(),
    }


def _evaluate_mq_validator_and_security(
    *,
    mission_id: str,
    bundle: dict[str, Any],
    meta: dict[str, Any],
    pres_res: dict[str, Any],
    rqca_res: dict[str, Any] | None,
    rebased_digest: str,
    settings: Settings,
    custom_val: Any = None,
    rebased_needed: bool = False,
) -> tuple[bool, dict[str, Any], dict[str, Any]]:
    raw_fc = meta.get("feature_contract")
    raw_mc = meta.get("mission_contract")
    effective_rqc = rqca_res if isinstance(rqca_res, dict) else meta.get("runtime_qc_report")
    raw_equiv = meta.get("equivalence_report")
    raw_behav = meta.get("behavioural_report") or (
        raw_equiv.get("behavioural") if isinstance(raw_equiv, dict) else None
    )
    rqc_fresh = (
        isinstance(effective_rqc, dict)
        and effective_rqc.get("artifact_digest") == rebased_digest
    )
    # A mission without a behavioural oracle has none to refresh; runtime QC still must be fresh.
    behav_fresh = not isinstance(raw_behav, dict) or (
        raw_behav.get("artifact_digest") == rebased_digest
    )
    has_rebased_oracle = rqc_fresh and behav_fresh
    req_enforcement = bool(getattr(settings, "requirement_validation_enforcement_enabled", False))
    if not isinstance(custom_val, dict) and rebased_needed and req_enforcement and not has_rebased_oracle:
        stale_val = {
            "verdict": "BLOCKED",
            "blocking": True,
            "reason": "stale_rebased_oracle",
            "runtime_qc_digest_fresh": rqc_fresh,
            "behavioural_digest_fresh": behav_fresh,
            "rebased_artifact_digest": rebased_digest,
        }
        return False, stale_val, {"failure_gate": "stale_rebased_oracle"}

    if not isinstance(custom_val, dict):
        from . import llm_delegation as _preload_llm  # noqa: PLC0415

        _ = _preload_llm
    val_res = (
        custom_val
        if isinstance(custom_val, dict)
        else run_independent_requirement_validation(
            mission_id=mission_id,
            generated_output=bundle,
            feature_contract=raw_fc if isinstance(raw_fc, dict) else {},
            mission_contract=raw_mc if isinstance(raw_mc, dict) else {},
            runtime_qc_report=effective_rqc if isinstance(effective_rqc, dict) else None,
            behavioural_report=raw_behav if isinstance(raw_behav, dict) else None,
            enforcement_enabled=req_enforcement,
        )
    )
    if val_res.get("blocking") is True:
        return False, val_res, {"failure_gate": "requirement_validation"}

    equiv = _resolve_mq_equivalence_report(
        mission_id=mission_id,
        meta=meta,
        pres_res=pres_res,
        rebased_digest=rebased_digest,
        rebased_needed=rebased_needed,
    )
    if equiv.get("status") == "stale_rebased_equivalence":
        return False, val_res, {"equivalence_report": equiv, "failure_gate": "stale_rebased_equivalence"}
    sec_res = build_security_compliance_report(
        mission_id=mission_id,
        metadata={**meta, "generated_output": bundle, "equivalence_report": equiv},
        enforcement_enabled=bool(
            getattr(settings, "mission_security_compliance_enforcement_enabled", True)
        ),
    )
    sec_summary = {
        "status": sec_res.get("status"),
        "passed": sec_res.get("passed"),
        "blocking": sec_res.get("blocking"),
    }
    if sec_res.get("blocking") is True:
        return False, val_res, {"security_compliance": sec_summary, "failure_gate": "security_compliance"}
    return True, val_res, {"security_compliance": sec_summary}


async def _run_post_rebase_gates(
    *,
    mq_ws: MissionWorkspace,
    source_ws: MissionWorkspace,
    mission: MissionRecord,
    rebased_needed: bool,
    settings: Settings,
    preservation_runner: Callable[..., Any] | None,
    rqca_runner: Callable[..., Any] | None,
    validator_runner: Callable[..., Any] | None,
) -> tuple[bool, dict[str, Any]]:
    meta = dict(mission.metadata) if isinstance(mission.metadata, dict) else {}
    lang = str(mission.requested_target_language or "python")
    bundle = await asyncio.to_thread(_collect_worktree_output_bundle, mq_ws, lang)
    report: dict[str, Any] = {
        "rebased": rebased_needed,
        "rebased_artifact_digest": compute_artifact_digest(bundle),
    }
    if not rebased_needed and not any((preservation_runner, rqca_runner, validator_runner)):
        report["fast_forward_verified"] = True
        return True, report

    pres_res = await _evaluate_mq_preservation(
        mq_ws=mq_ws, source_ws=source_ws, meta=meta,
        settings=settings, preservation_runner=preservation_runner,
    )
    report["preservation_gate"] = pres_res
    if str(pres_res.get("verdict") or "").upper() == "REGRESSED" or pres_res.get("blocking") is True:
        report["failure_gate"] = "preservation_gate"
        return False, report

    rqca_res: dict[str, Any] | None = None
    if rebased_needed:
        rqca_res = await recheck_rebased_code(
            mission=mission,
            metadata=meta,
            bundle=bundle,
            rebased_digest=str(report["rebased_artifact_digest"]),
            settings=settings,
            run_qc=rqca_runner is None,
        )
    if rqca_runner is not None:
        rqca_res = await _maybe_await(rqca_runner(mq_ws, bundle=bundle, metadata=meta))
    if rqca_res is not None:
        report["runtime_qc"] = rqca_res
        if str((rqca_res or {}).get("verdict") or "").upper() in {"FAIL", "BLOCKED"}:
            report["failure_gate"] = "runtime_qc"
            return False, report

    custom_val = (
        await _maybe_await(validator_runner(mq_ws, bundle=bundle, metadata=meta))
        if validator_runner is not None
        else None
    )
    ok, val_res, extra = _evaluate_mq_validator_and_security(
        mission_id=mission.mission_id,
        bundle=bundle,
        meta=meta,
        pres_res=pres_res,
        rqca_res=rqca_res,
        rebased_digest=str(report["rebased_artifact_digest"]),
        settings=settings,
        custom_val=custom_val,
        rebased_needed=rebased_needed,
    )
    report["requirement_validation"] = val_res
    report.update(extra)
    return ok, report


async def _emit_mq_audit(
    app: Any,
    mission: MissionRecord,
    event_type: str,
    queue_id: str,
    summary: dict[str, Any],
) -> None:
    if app is None:
        return
    await record_audit_event(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id="AGENT-07-VC",
        service_name="orchestrator",
        event_type=event_type,
        object_type="merge_queue_item",
        object_id=queue_id,
        payload_summary=summary,
    )


async def _promote_verified_queue_item(
    *,
    settings: Settings,
    app: Any,
    pid: str,
    item: dict[str, Any],
    mission: MissionRecord,
    source_ws: MissionWorkspace,
    mq_ws: MissionWorkspace,
    hub_dir: Path,
    target_branch: str,
    target_head: str,
    rebased_sha: str,
    gate_report: dict[str, Any],
) -> dict[str, Any]:
    qid = str(item["queue_id"])
    mid = str(item["mission_id"])
    promoted_sha = await asyncio.to_thread(
        cas_update_hub_branch,
        hub_dir,
        branch_name=target_branch,
        new_commit=rebased_sha,
        expected_old_commit=target_head,
    )
    await asyncio.to_thread(
        keep_merged_commit_in_workspace,
        source_ws,
        hub_dir=hub_dir,
        commit=promoted_sha,
        queue_id=qid,
    )
    gate_report["mirror"] = await asyncio.to_thread(
        publish_merge_to_mirror,
        settings,
        project_id=pid,
        merged_ws=mq_ws,
        branch_name=target_branch,
        commit=promoted_sha,
    )
    gate_report["vc_changelog"] = await asyncio.to_thread(
        generate_vc_changelog, mid, mission.metadata, ws=mq_ws
    )
    ver = await asyncio.to_thread(
        storage_projects.record_accepted_version,
        settings,
        project_id=pid,
        mission_id=mid,
        workspace_id=source_ws.workspace_id,
        git_commit=promoted_sha,
        bundle_digest=gate_report.get("rebased_artifact_digest"),
        promote_current=True,
        accepted_by="AGENT-07-VC",
        metadata={"queue_id": qid, "target_branch": target_branch},
    )
    await asyncio.to_thread(
        storage_projects.mark_work_items_done_for_mission,
        settings,
        project_id=pid,
        mission_id=mid,
        evidence_ref=f"merge_queue:{qid}:{promoted_sha[:12]}",
    )
    if item.get("sprint_id"):
        await asyncio.to_thread(
            storage_sprints.update_project_sprint,
            settings, pid, str(item["sprint_id"]), head_commit=promoted_sha,
        )
    if item.get("sprint_id") and item.get("sprint_item_id"):
        await asyncio.to_thread(
            storage_sprints.transition_sprint_item_column,
            settings, str(item["sprint_id"]), str(item["sprint_item_id"]),
            column_state="shipped", clear_blocker=True,
        )
    merged_item = await asyncio.to_thread(
        storage_sprints.update_merge_queue_item,
        settings, pid, qid, status="merged", rebased_commit=promoted_sha,
        gate_report={**gate_report, "version_id": ver["version_id"]}, mark_completed=True,
    )
    await _emit_mq_audit(
        app, mission, "MERGE_QUEUE_MERGED", qid,
        {"promoted_commit": promoted_sha, "target_branch": target_branch},
    )
    return {"processed": True, "item": merged_item, "status": "merged"}


async def _handle_conflict_or_gate_failure(
    *,
    settings: Settings,
    app: Any,
    pid: str,
    item: dict[str, Any],
    mission: MissionRecord,
    status: str,
    event_type: str,
    blocker_text: str,
    conflicts: list[str] | None = None,
    rebased_sha: str | None = None,
    gate_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    qid = str(item["queue_id"])
    updated = await asyncio.to_thread(
        storage_sprints.update_merge_queue_item,
        settings, pid, qid, status=status,
        rebased_commit=rebased_sha, conflict_files=conflicts,
        gate_report=gate_report, mark_completed=True,
    )
    if item.get("sprint_id") and item.get("sprint_item_id"):
        await asyncio.to_thread(
            storage_sprints.transition_sprint_item_column,
            settings, str(item["sprint_id"]), str(item["sprint_item_id"]),
            column_state="cto_review", blocker_reason=blocker_text,
        )
    summary = {"conflict_files": conflicts} if conflicts is not None else (gate_report or {})
    await _emit_mq_audit(app, mission, event_type, qid, summary)
    return {"processed": True, "item": updated, "status": status}


async def _fail_queue_item(
    *,
    settings: Settings,
    app: Any,
    pid: str,
    item: dict[str, Any],
    mission: MissionRecord,
    failure_gate: str,
    detail: str,
) -> dict[str, Any]:
    """Close an item that cannot be merged, so the rest of the queue can move on."""
    record_merge_queue_outcome("gate_failed")
    LOGGER.warning(
        "merge queue item could not be merged",
        extra={"project_id": pid, "queue_id": item["queue_id"], "failure_gate": failure_gate},
    )
    raw_gate = item.get("gate_report")
    return await _handle_conflict_or_gate_failure(
        settings=settings,
        app=app,
        pid=pid,
        item=item,
        mission=mission,
        status="gate_failed",
        event_type="MERGE_QUEUE_GATE_FAILED",
        blocker_text=f"Not merged: {detail[:300]}",
        gate_report={
            **(raw_gate if isinstance(raw_gate, dict) else {}),
            "failure_gate": failure_gate,
            "detail": detail[:1000],
        },
    )


_MERGE_QUEUE_LEASE_TTL_SECONDS = 180
_MERGE_QUEUE_LEASE_GRACE_SECONDS = 60


def _parse_iso_utc(raw: Any) -> datetime | None:
    text = str(raw or "").strip()
    if not text or text == "None":
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.astimezone(UTC) if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


async def _recover_stale_merge_queue_items(
    settings: Settings,
    pid: str,
    *,
    max_age_seconds: int = _MERGE_QUEUE_LEASE_TTL_SECONDS + _MERGE_QUEUE_LEASE_GRACE_SECONDS,
) -> int:
    now = datetime.now(UTC)
    recovered = 0
    for stale_status in ("rebasing", "verifying"):
        rows = await asyncio.to_thread(
            storage_sprints.list_merge_queue_items, settings, pid, status=stale_status, limit=50
        )
        for row in rows:
            raw_gate = row.get("gate_report")
            gate: dict[str, Any] = raw_gate if isinstance(raw_gate, dict) else {}
            started = _parse_iso_utc(gate.get("lease_started_at") or row.get("enqueued_at"))
            if started is None or (now - started).total_seconds() < float(max_age_seconds):
                continue
            updated_gate = {**gate, "recovered_from_status": stale_status, "recovered_at": now.isoformat()}
            await asyncio.to_thread(
                storage_sprints.update_merge_queue_item,
                settings,
                pid,
                str(row["queue_id"]),
                status="queued",
                gate_report=updated_gate,
            )
            recovered += 1
    if recovered:
        LOGGER.warning("recovered %d stale merge queue item(s) for project %s", recovered, pid)
    return recovered


async def _run_under_lease_renewal(
    redis_client: Any,
    lease: LeaseHandle,
    coro: Any,
    *,
    ttl_seconds: int = _MERGE_QUEUE_LEASE_TTL_SECONDS,
) -> Any:
    if lease.mode == "local" or redis_client is None:
        return await coro
    renew_interval = max(1.0, float(ttl_seconds) / 3.0)
    work: asyncio.Task[Any] = asyncio.create_task(coro)
    try:
        while not work.done():
            done, _ = await asyncio.wait({work}, timeout=renew_interval)
            if done:
                break
            try:
                renewed = await asyncio.wait_for(
                    renew_distributed_lease(redis_client, lease, ttl_seconds),
                    timeout=renew_interval,
                )
            except (TimeoutError, Exception):  # noqa: BLE001
                renewed = False
            if not renewed:
                LOGGER.warning("lost merge-queue lease %s during gate verification", lease.name)
                work.cancel()
                await asyncio.gather(work, return_exceptions=True)
                return None
        return await work
    finally:
        if not work.done():
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)


async def _still_holds_lease(redis_client: Any, lease: LeaseHandle) -> bool:
    """Renew the lease, so another worker cannot start on this project while we promote."""
    if lease.mode == "local" or redis_client is None:
        return True
    try:
        return bool(
            await asyncio.wait_for(
                renew_distributed_lease(redis_client, lease, _MERGE_QUEUE_LEASE_TTL_SECONDS),
                timeout=10.0,
            )
        )
    except Exception:  # noqa: BLE001
        LOGGER.warning("could not renew merge-queue lease %s", lease.name, exc_info=True)
        return False


async def _process_leased_merge_queue_item(
    *,
    settings: Settings,
    pid: str,
    item: dict[str, Any],
    app: Any,
    redis_client: Any,
    lease: LeaseHandle,
    preservation_runner: Callable[..., Any] | None,
    rqca_runner: Callable[..., Any] | None,
    validator_runner: Callable[..., Any] | None,
) -> dict[str, Any]:
    qid, mid = str(item["queue_id"]), str(item["mission_id"])
    with mission_log_context(mid), correlation_log_context(f"mq:{qid}"):
        mission = await asyncio.to_thread(storage_missions.fetch_mission, settings, mid)
        if mission is None:
            await asyncio.to_thread(
                storage_sprints.update_merge_queue_item,
                settings,
                pid,
                qid,
                status="cancelled",
                mark_completed=True,
            )
            record_merge_queue_outcome("cancelled")
            LOGGER.warning("cancelled merge queue item with missing mission", extra={"queue_id": qid, "mission_id": mid})
            return {"processed": True, "queue_id": qid, "status": "cancelled"}

        source_ws = await asyncio.to_thread(
            workspace_from_mission_metadata, mission.metadata, settings=settings
        )
        refusal = merge_ineligibility_reason(mission, pid)
        if refusal is None and source_ws is None:
            refusal = "The mission's workspace no longer exists."
        if source_ws is None or refusal is not None:
            return await _fail_queue_item(
                settings=settings, app=app, pid=pid, item=item, mission=mission,
                failure_gate="eligibility", detail=str(refusal),
            )
        try:
            return await _merge_eligible_item(
                settings=settings,
                pid=pid,
                item=item,
                mission=mission,
                source_ws=source_ws,
                app=app,
                redis_client=redis_client,
                lease=lease,
                preservation_runner=preservation_runner,
                rqca_runner=rqca_runner,
                validator_runner=validator_runner,
            )
        except (WorkspaceError, subprocess.CalledProcessError) as exc:
            detail = str(getattr(exc, "stderr", "") or exc)
            return await _fail_queue_item(
                settings=settings, app=app, pid=pid, item=item, mission=mission,
                failure_gate="git_operation", detail=detail,
            )


async def _merge_eligible_item(
    *,
    settings: Settings,
    pid: str,
    item: dict[str, Any],
    mission: MissionRecord,
    source_ws: MissionWorkspace,
    app: Any,
    redis_client: Any,
    lease: LeaseHandle,
    preservation_runner: Callable[..., Any] | None,
    rqca_runner: Callable[..., Any] | None,
    validator_runner: Callable[..., Any] | None,
) -> dict[str, Any]:
    """Rebase, verify and promote one eligible item."""
    qid, mid, target_branch = (
        str(item["queue_id"]),
        str(item["mission_id"]),
        str(item["target_branch"]),
    )
    hub_dir, target_head, source_head = await asyncio.to_thread(
        _prepare_hub_for_queue_item,
        settings,
        project_id=pid,
        source_ws=source_ws,
        target_branch=target_branch,
        approved_commit=str(item.get("source_commit") or "").strip(),
    )
    raw_existing_gate = item.get("gate_report")
    existing_gate: dict[str, Any] = (
        raw_existing_gate if isinstance(raw_existing_gate, dict) else {}
    )
    await asyncio.to_thread(
        storage_sprints.update_merge_queue_item,
        settings,
        pid,
        qid,
        status="rebasing",
        base_commit_before=target_head,
        gate_report={**existing_gate, "lease_started_at": datetime.now(UTC).isoformat()},
    )
    # Git has its own time limits, all shorter than the lease.
    mq_ws, rebased_sha, conflicts = await asyncio.to_thread(
        _attempt_rebase_in_disposable_worktree,
        project_id=pid,
        queue_id=qid,
        hub_dir=hub_dir,
        source_ws=source_ws,
        source_head=source_head,
        target_head=target_head,
        settings=settings,
    )
    if not await _still_holds_lease(redis_client, lease):
        if mq_ws is not None:
            await asyncio.to_thread(remove_worktree_workspace, mq_ws)
        record_merge_queue_outcome("lease_lost")
        return {"processed": False, "queue_id": qid, "reason": "merge_queue_lease_lost"}
    if mq_ws is None or rebased_sha is None:
        record_merge_queue_outcome("conflict_escalated")
        LOGGER.warning(
            "merge queue conflict escalated",
            extra={"project_id": pid, "queue_id": qid, "mission_id": mid, "conflict_count": len(conflicts)},
        )
        return await _handle_conflict_or_gate_failure(
            settings=settings,
            app=app,
            pid=pid,
            item=item,
            mission=mission,
            status="conflict_escalated",
            event_type="MERGE_QUEUE_CONFLICT_ESCALATED",
            blocker_text=f"Merge conflict: {', '.join(conflicts[:4])}",
            conflicts=conflicts,
        )

    try:
        await asyncio.to_thread(
            storage_sprints.update_merge_queue_item,
            settings,
            pid,
            qid,
            status="verifying",
            gate_report={**existing_gate, "lease_started_at": datetime.now(UTC).isoformat()},
        )
        gate_result = await _run_under_lease_renewal(
            redis_client,
            lease,
            _run_post_rebase_gates(
                mq_ws=mq_ws,
                source_ws=source_ws,
                mission=mission,
                rebased_needed=(source_ws.base_commit != target_head),
                settings=settings,
                preservation_runner=preservation_runner,
                rqca_runner=rqca_runner,
                validator_runner=validator_runner,
            ),
        )
        if gate_result is None or not await _still_holds_lease(redis_client, lease):
            record_merge_queue_outcome("lease_lost")
            LOGGER.warning("merge queue lease lost", extra={"project_id": pid, "queue_id": qid})
            return {"processed": False, "queue_id": qid, "reason": "merge_queue_lease_lost"}
        gates_ok, gate_report = gate_result
        if not gates_ok:
            record_merge_queue_outcome("gate_failed")
            LOGGER.warning(
                "merge queue post-rebase gate failed",
                extra={"project_id": pid, "queue_id": qid, "failure_gate": gate_report.get("failure_gate")},
            )
            return await _handle_conflict_or_gate_failure(
                settings=settings,
                app=app,
                pid=pid,
                item=item,
                mission=mission,
                status="gate_failed",
                event_type="MERGE_QUEUE_GATE_FAILED",
                blocker_text=f"Post-rebase {gate_report.get('failure_gate', 'gate')} failed",
                rebased_sha=rebased_sha,
                gate_report=gate_report,
            )
        res = await _promote_verified_queue_item(
            settings=settings,
            app=app,
            pid=pid,
            item=item,
            mission=mission,
            source_ws=source_ws,
            mq_ws=mq_ws,
            hub_dir=hub_dir,
            target_branch=target_branch,
            target_head=target_head,
            rebased_sha=rebased_sha,
            gate_report=gate_report,
        )
        record_merge_queue_outcome("merged")
        LOGGER.info(
            "merge queue item merged",
            extra={"project_id": pid, "queue_id": qid, "mission_id": mid, "target_branch": target_branch},
        )
        return res
    finally:
        await asyncio.to_thread(remove_worktree_workspace, mq_ws)


async def process_next_merge_queue_item(
    settings: Settings,
    *,
    project_id: str,
    app: Any = None,
    redis_client: Any = None,
    preservation_runner: Callable[..., Any] | None = None,
    rqca_runner: Callable[..., Any] | None = None,
    validator_runner: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Process the next FIFO Merge Queue item for *project_id* under a distributed project lease."""
    pid = normalize_project_id(project_id)
    with (
        project_log_context(pid),
        correlation_log_context(f"merge-queue:{pid}"),
        start_linked_span("merge_queue.process_next", attributes={"project_id": pid}),
    ):
        async with acquire_distributed_lease(
            redis_client,
            f"merge-queue:{pid}",
            owner_id="AGENT-07-VC",
            ttl_seconds=_MERGE_QUEUE_LEASE_TTL_SECONDS,
        ) as lease:
            if not lease.acquired:
                record_merge_queue_outcome("lease_busy")
                LOGGER.info("merge queue lease busy", extra={"project_id": pid})
                return {"processed": False, "reason": "merge_queue_lease_busy"}
            await _recover_stale_merge_queue_items(settings, pid)
            queued = await asyncio.to_thread(
                storage_sprints.list_merge_queue_items, settings, pid, status="queued", limit=1
            )
            if not queued:
                record_merge_queue_outcome("queue_empty")
                return {"processed": False, "reason": "queue_empty"}
            return await _process_leased_merge_queue_item(
                settings=settings,
                pid=pid,
                item=queued[0],
                app=app,
                redis_client=redis_client,
                lease=lease,
                preservation_runner=preservation_runner,
                rqca_runner=rqca_runner,
                validator_runner=validator_runner,
            )


__all__ = [
    "enqueue_verified_mission",
    "process_next_merge_queue_item",
    "spawn_conflict_resolution_mission",
]
