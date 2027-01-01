"""nightshift_scheduler.py — Opt-in leader-leased Night Shift maintenance orchestrator.

Default ``OFF`` globally (``NIGHTSHIFT_SCHEDULER_ENABLED=false``) and per project.
Runs scheduled checks inside disposable worktrees under AGENT-04-ACCOUNTANT CFO
budget caps and writes strictly read-only proposals to the Executive Decision Inbox.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import os
import socket
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from shared_runtime.distributed_lock import acquire_distributed_lease, renew_distributed_lease
from shared_runtime.structured_logging import (
    correlation_log_context,
    mission_log_context,
    project_log_context,
)
from shared_runtime.tracing import start_linked_span

from . import audit_events, storage, storage_epics, storage_nightshift, storage_projects
from .metrics_v310 import record_nightshift_run
from .mission_attention import is_system_mission
from .mission_flow_v2.base import _resolve_data_classification
from .models import MissionState
from .nightshift_budget import bind_nightshift_budget_context, summarize_nightshift_cfo_spend
from .nightshift_jobs import (
    _collect_workspace_generated_output,
    cleanup_disposable_nightshift_root,
    create_disposable_nightshift_worktree,
    run_cve_and_dep_hygiene_job,
    run_dep_absorption_trial_job,
    run_issue_reproduction_job,
    run_security_and_license_job,
    run_workflow_replay_job,
)
from .nightshift_schedule import next_scheduled_run
from .runtime import ensure_runtime_ready
from .workflow_playwright import execute_workflow_in_browser_sandbox
from .workspace import MissionWorkspace

LOGGER = logging.getLogger(__name__)


_LEASE_TTL_SECONDS = 60
_LEASE_RENEW_INTERVAL_SECONDS = 20.0
_YIELD_RETRY = timedelta(minutes=30)
_MAX_REPLAYS_PER_RUN = 5


def _owner_id() -> str:
    return (
        os.getenv("ORCHESTRATOR_INSTANCE_ID", "").strip()
        or f"{socket.gethostname()}:{os.getpid()}"
    )


def has_active_daytime_missions(settings: Any) -> bool:
    """Return True if any non-system user mission is currently queued or running."""
    summary_fn = getattr(storage, "list_missions_summary", None)
    try:
        if callable(summary_fn):
            try:
                missions = summary_fn(settings, limit=100, exclude_system=True)
            except TypeError:
                missions = summary_fn(settings, limit=100)
        else:
            missions = storage.list_missions(settings, 100)
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("failed to inspect active daytime missions: %s", type(exc).__name__)
        return False
    active_states = {
        MissionState.intake,
        MissionState.queued,
        MissionState.pm_intake,
        MissionState.fetch,
        MissionState.ceo_delegated,
        MissionState.pod_assigned,
        MissionState.specialist_assigned,
        MissionState.running,
        MissionState.gating,
        MissionState.fusion,
    }
    return any(
        not is_system_mission(m.mission_id) and m.state in active_states for m in missions
    )


def _resolve_project_source_workspace(
    settings: Any,
    project_id: str,
) -> tuple[MissionWorkspace | None, str | None, str | None]:
    versions = storage_projects.list_accepted_versions(settings, project_id, limit=10)
    for ver in versions:
        ws_id = str(ver.get("workspace_id") or "").strip()
        commit = str(ver.get("git_commit") or "").strip()
        if not ws_id:
            continue
        try:
            ws = MissionWorkspace.open(ws_id, settings=settings)
            resolved_commit = commit or ws.current_head()
            return ws, str(ver.get("version_id") or ""), resolved_commit
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Night Shift skipped accepted workspace %s for %s: %s", ws_id, project_id, exc)
    return None, None, None


def _policy_next_run(policy: dict[str, Any]) -> datetime:
    try:
        return next_scheduled_run(
            str(policy.get("cron_expr") or "0 2 * * *"), str(policy.get("timezone") or "UTC")
        )
    except ValueError as exc:
        LOGGER.warning("nightshift schedule unusable, retrying in a day: %s", exc)
        return datetime.now(UTC) + timedelta(hours=24)


async def _defer_skipped_policy(
    settings: Any, policy: dict[str, Any], outcome: dict[str, Any]
) -> None:
    """Give a project that could not run a later time instead of leaving it first in line."""
    if outcome.get("executed") or outcome.get("reason") == "run_failed":
        return
    yielded = outcome.get("reason") == "yielded_to_active_missions"
    await asyncio.to_thread(
        storage_nightshift.defer_nightshift_policy,
        settings,
        project_id=str(policy["project_id"]),
        next_run_at=datetime.now(UTC) + _YIELD_RETRY if yielded else _policy_next_run(policy),
    )


def resolve_source_classification(
    settings: Any, project_id: str, base_version_id: str | None
) -> str | None:
    """Return the data classification of the mission that produced the accepted version."""
    if not base_version_id:
        return None
    version = storage_projects.get_accepted_version(settings, project_id, base_version_id)
    mission_id = str((version or {}).get("mission_id") or "").strip()
    mission = storage.fetch_mission(settings, mission_id) if mission_id else None
    return _resolve_data_classification(mission, mission.metadata) if mission else None


async def _replay_saved_workflows(
    app: FastAPI, settings: Any, project_id: str
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Run the project's saved workflows in the sandbox browser."""
    stored = await asyncio.to_thread(
        storage_epics.list_workflow_recordings, settings, project_id, limit=_MAX_REPLAYS_PER_RUN
    )
    recordings: list[dict[str, Any]] = []
    outcomes: dict[str, dict[str, Any]] = {}
    for row in stored:
        rec_id = str(row["recording_id"])
        try:
            outcomes[rec_id] = await execute_workflow_in_browser_sandbox(
                app=app, settings=settings, project_id=project_id, recording_id=rec_id
            )
        except (LookupError, ValueError) as exc:
            LOGGER.warning("nightshift could not replay %s: %s", rec_id, exc)
            continue
        recordings.append({**row["recording"], "recording_id": rec_id})
    return recordings, outcomes


async def execute_project_nightshift_run(
    app: FastAPI,
    *,
    project_id: str,
    source_ws: MissionWorkspace | None = None,
    target_commit: str | None = None,
    workflow_recordings: list[dict[str, Any]] | None = None,
    open_issues: list[dict[str, Any]] | None = None,
    repro_runner: Any | None = None,
    ignore_active_missions: bool = False,
) -> dict[str, Any]:
    """Execute one read-only Night Shift maintenance sweep for *project_id*."""
    settings = app.state.settings
    policy = await asyncio.to_thread(
        storage_nightshift.get_nightshift_policy, settings, project_id
    )
    if policy.get("emergency_stopped"):
        record_nightshift_run(status="emergency_stopped", routing_mode="none")
        LOGGER.info("nightshift run skipped: emergency_stopped", extra={"project_id": project_id})
        return {"executed": False, "reason": "emergency_stopped", "project_id": project_id}

    should_yield = (
        not ignore_active_missions
        and bool(getattr(settings, "nightshift_yield_to_active_missions", True))
        and bool(policy.get("pause_when_active_missions", True))
        and await asyncio.to_thread(has_active_daytime_missions, settings)
    )
    if should_yield:
        record_nightshift_run(status="yielded_to_active_missions", routing_mode="none")
        LOGGER.info("nightshift run yielded to active missions", extra={"project_id": project_id})
        return {"executed": False, "reason": "yielded_to_active_missions", "project_id": project_id}

    ws = source_ws
    base_version_id: str | None = None
    commit = target_commit
    if ws is None:
        ws, base_version_id, commit = await asyncio.to_thread(
            _resolve_project_source_workspace, settings, project_id
        )
    if ws is None or not commit:
        record_nightshift_run(status="no_accepted_workspace", routing_mode="none")
        LOGGER.info("nightshift run skipped: no accepted workspace", extra={"project_id": project_id})
        return {"executed": False, "reason": "no_accepted_workspace", "project_id": project_id}

    run_record, budget_info = await asyncio.to_thread(
        storage_nightshift.create_nightshift_run_with_budget_lock,
        settings,
        project_id=project_id,
        base_version_id=base_version_id,
        base_git_commit=commit,
    )
    run_id = run_record["run_id"]
    sys_mission_id = run_record["system_mission_id"]
    allocated_cap = float(run_record["allocated_cap_usd"])
    routing_mode = str(run_record["routing_mode"])

    with (
        project_log_context(project_id),
        mission_log_context(sys_mission_id),
        correlation_log_context(f"nightshift:{run_id}"),
        start_linked_span(
            "nightshift.execute_run",
            attributes={"project_id": project_id, "run_id": run_id, "routing_mode": routing_mode},
        ),
    ):
        return await _execute_nightshift_run_body(
            app=app,
            settings=settings,
            project_id=project_id,
            policy=policy,
            ws=ws,
            base_version_id=base_version_id,
            commit=commit,
            run_id=run_id,
            sys_mission_id=sys_mission_id,
            allocated_cap=allocated_cap,
            routing_mode=routing_mode,
            budget_info=budget_info,
            workflow_recordings=workflow_recordings,
            open_issues=open_issues,
            repro_runner=repro_runner,
        )


async def _execute_nightshift_run_body(
    *,
    app: FastAPI,
    settings: Any,
    project_id: str,
    policy: dict[str, Any],
    ws: MissionWorkspace,
    base_version_id: str | None,
    commit: str,
    run_id: str,
    sys_mission_id: str,
    allocated_cap: float,
    routing_mode: str,
    budget_info: dict[str, Any],
    workflow_recordings: list[dict[str, Any]] | None,
    open_issues: list[dict[str, Any]] | None,
    repro_runner: Any | None,
) -> dict[str, Any]:
    disposable_root: Path | None = None
    proposals_created: list[dict[str, Any]] = []
    jobs_summary: dict[str, Any] = {"budget_snapshot": budget_info, "jobs_executed": []}
    eff_routing = routing_mode

    try:
        disposable_ws, disp_root = await asyncio.to_thread(
            create_disposable_nightshift_worktree,
            source_ws=ws,
            target_commit=commit,
            run_id=run_id,
            settings=settings,
        )
        disposable_root = disp_root
        generated_output, language = await asyncio.to_thread(
            _collect_workspace_generated_output, disposable_ws
        )
        allow_llm = routing_mode == "local_ollama" or allocated_cap > 0.0
        enabled_jobs = set(policy.get("enabled_jobs") or [])

        async with bind_nightshift_budget_context(
            settings=settings,
            system_mission_id=sys_mission_id,
            allocated_cap_usd=allocated_cap,
            routing_mode=routing_mode,
            ollama_model=policy.get("ollama_model"),
            project_data_classification=await asyncio.to_thread(
                resolve_source_classification, settings, project_id, base_version_id
            ),
        ) as ctx:
            eff_routing = str(ctx["effective_routing_mode"])
            replay_outcomes: dict[str, dict[str, Any]] = {}
            if workflow_recordings is None and "workflow_replay" in enabled_jobs:
                workflow_recordings, replay_outcomes = await _replay_saved_workflows(
                    app, settings, project_id
                )
            candidates = await _run_enabled_jobs(
                enabled_jobs=enabled_jobs,
                run_id=run_id,
                source_ws=ws,
                disposable_ws=disposable_ws,
                disposable_root=disp_root,
                generated_output=generated_output,
                language=language,
                settings=settings,
                allow_llm=allow_llm,
                workflow_recordings=workflow_recordings or [],
                replay_outcomes=replay_outcomes,
                open_issues=open_issues or [],
                release_commit=commit,
                repro_runner=repro_runner,
                jobs_summary=jobs_summary,
            )

        cfo_report = await summarize_nightshift_cfo_spend(
            settings=settings,
            system_mission_id=sys_mission_id,
            allocated_cap_usd=allocated_cap,
            routing_mode=eff_routing,
        )
        spent_usd = float(cfo_report["spent_usd"])
        for cand in candidates:
            saved = await asyncio.to_thread(
                storage_nightshift.insert_nightshift_proposal,
                settings,
                run_id=run_id,
                project_id=project_id,
                base_version_id=base_version_id,
                base_git_commit=commit,
                run_spent_usd=spent_usd,
                **cand,
            )
            if saved is not None:
                proposals_created.append(saved)
                await _record_proposal_created(app, sys_mission_id, saved)

        term_status = (
            "budget_capped"
            if cfo_report["spend_cap_blocked"]
            or (eff_routing != "local_ollama" and allocated_cap <= 0.0 and policy["nightly_cap_usd"] > 0)
            else "completed"
        )
        jobs_summary["cfo_report"] = cfo_report
        jobs_summary["proposals_created_count"] = len(proposals_created)
        final_run = await asyncio.to_thread(
            storage_nightshift.finalize_nightshift_run,
            settings,
            run_id=run_id,
            project_id=project_id,
            status=term_status,
            spent_usd=spent_usd,
            jobs_summary=jobs_summary,
            next_run_at=_policy_next_run(policy),
        )
        await _record_nightshift_audit_action(
            app=app,
            sys_mission_id=sys_mission_id,
            project_id=project_id,
            run_id=run_id,
            status=term_status,
            spent_usd=spent_usd,
            proposals_count=len(proposals_created),
        )
        record_nightshift_run(
            status=term_status, routing_mode=eff_routing, spent_usd=spent_usd
        )
        LOGGER.info(
            "nightshift run finished",
            extra={
                "project_id": project_id,
                "run_id": run_id,
                "status": term_status,
                "routing_mode": eff_routing,
                "spent_usd": spent_usd,
                "proposals_count": len(proposals_created),
            },
        )
        return {
            "executed": True,
            "read_only": True,
            "run": final_run,
            "cfo_report": cfo_report,
            "proposals": proposals_created,
        }
    except Exception as exc:
        err_type = type(exc).__name__
        LOGGER.exception("Night Shift run %s for project %s failed", run_id, project_id)
        cfo_report = await summarize_nightshift_cfo_spend(
            settings=settings,
            system_mission_id=sys_mission_id,
            allocated_cap_usd=allocated_cap,
            routing_mode=eff_routing,
        )
        spent_usd = float(cfo_report.get("spent_usd") or 0.0)
        failure_summary = {
            **jobs_summary,
            "error": err_type,
            "cfo_report": cfo_report,
        }
        await asyncio.to_thread(
            storage_nightshift.finalize_nightshift_run,
            settings,
            run_id=run_id,
            project_id=project_id,
            status="failed",
            spent_usd=spent_usd,
            jobs_summary=failure_summary,
            next_run_at=_policy_next_run(policy),
        )
        await _record_nightshift_audit_action(
            app=app,
            sys_mission_id=sys_mission_id,
            project_id=project_id,
            run_id=run_id,
            status="failed",
            spent_usd=spent_usd,
            proposals_count=len(proposals_created),
        )
        record_nightshift_run(
            status="failed", routing_mode=eff_routing, spent_usd=spent_usd
        )
        return {
            "executed": False,
            "reason": "run_failed",
            "error": err_type,
            "spent_usd": spent_usd,
            "cfo_report": cfo_report,
        }
    finally:
        await asyncio.to_thread(cleanup_disposable_nightshift_root, disposable_root)


async def _run_enabled_jobs(
    *,
    enabled_jobs: set[str],
    run_id: str,
    source_ws: MissionWorkspace,
    disposable_ws: MissionWorkspace,
    disposable_root: Path,
    generated_output: dict[str, Any],
    language: str,
    settings: Any,
    allow_llm: bool,
    workflow_recordings: list[dict[str, Any]],
    replay_outcomes: dict[str, dict[str, Any]],
    open_issues: list[dict[str, Any]],
    release_commit: str,
    repro_runner: Any | None,
    jobs_summary: dict[str, Any],
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    executed: list[str] = jobs_summary["jobs_executed"]
    if "cve_dep_hygiene" in enabled_jobs:
        executed.append("cve_dep_hygiene")
        candidates.extend(
            await asyncio.to_thread(
                run_cve_and_dep_hygiene_job,
                run_id=run_id,
                generated_output=generated_output,
                language=language,
            )
        )
    if "dep_absorption_trial" in enabled_jobs:
        executed.append("dep_absorption_trial")
        candidates.extend(
            await run_dep_absorption_trial_job(
                run_id=run_id,
                disposable_ws=disposable_ws,
                generated_output=generated_output,
                language=language,
                settings=settings,
                allow_llm=allow_llm,
            )
        )
    if "security_license_scan" in enabled_jobs:
        executed.append("security_license_scan")
        candidates.extend(
            await run_security_and_license_job(
                run_id=run_id,
                generated_output=generated_output,
                language=language,
                build_tier="full_v1",
                allow_llm=allow_llm,
            )
        )
    if "workflow_replay" in enabled_jobs and workflow_recordings:
        executed.append("workflow_replay")
        candidates.extend(
            run_workflow_replay_job(
                recordings=workflow_recordings, execution_results_by_id=replay_outcomes
            )
        )
    if "issue_reproduction" in enabled_jobs and open_issues:
        executed.append("issue_reproduction")
        candidates.extend(
            await asyncio.to_thread(
                run_issue_reproduction_job,
                open_issues=open_issues,
                source_ws=source_ws,
                release_commit=release_commit,
                disposable_root=disposable_root,
                repro_runner=repro_runner,
            )
        )
    skipped = {
        "workflow_replay": "no saved workflows for this project",
        "issue_reproduction": "no bug reports were supplied to this run",
    }
    jobs_summary["jobs_skipped"] = [
        {"job": job, "reason": reason}
        for job, reason in skipped.items()
        if job in enabled_jobs and job not in executed
    ]
    return candidates


async def _record_proposal_created(
    app: FastAPI | None, sys_mission_id: str, proposal: dict[str, Any]
) -> None:
    if app is None:
        return
    try:
        await audit_events.record_audit_event(
            app,
            mission_id=sys_mission_id,
            agent_id=str(proposal.get("agent_id") or "AGENT-04-ACCOUNTANT"),
            service_name="orchestrator",
            event_type="NIGHTSHIFT_PROPOSAL_CREATED",
            object_type="nightshift_proposal",
            object_id=str(proposal.get("proposal_id") or "") or None,
            payload_summary={
                "project_id": proposal.get("project_id"),
                "severity": proposal.get("severity"),
                "title": proposal.get("title"),
            },
        )
    except Exception:
        LOGGER.warning(
            "nightshift proposal event was not saved: %s", proposal.get("proposal_id"), exc_info=True
        )


async def _record_nightshift_audit_action(
    *,
    app: FastAPI | None,
    sys_mission_id: str,
    project_id: str,
    run_id: str,
    status: str,
    spent_usd: float,
    proposals_count: int,
) -> None:
    if app is None:
        LOGGER.warning(
            "nightshift audit event skipped for run %s (%s): app is None",
            run_id,
            project_id,
        )
        return
    record_fn = getattr(audit_events, "record_support_agent_action", None)
    if not callable(record_fn):
        LOGGER.warning(
            "nightshift audit event skipped for run %s (%s): record_support_agent_action unavailable",
            run_id,
            project_id,
        )
        return
    audit_status = "SUCCESS" if status == "completed" else status.upper()
    payload_summary = {
        "project_id": project_id,
        "run_id": run_id,
        "run_status": status,
        "spent_usd": spent_usd,
        "proposals_count": proposals_count,
        "read_only": True,
        "summary": (
            f"Night Shift run {run_id} ({status}): "
            f"${spent_usd:.4f}, {proposals_count} proposal(s)"
        ),
    }
    try:
        res = record_fn(
            app,
            mission_id=sys_mission_id,
            agent_id="AGENT-04-ACCOUNTANT",
            event_type="NIGHTSHIFT_RUN_COMPLETED",
            status=audit_status,
            payload_summary=payload_summary,
            object_type="nightshift_run",
        )
        if inspect.isawaitable(res):
            await res
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "nightshift audit event failed for run %s (%s): %s",
            run_id,
            project_id,
            exc,
        )


async def _renew_lease_loop(
    redis_client: Any,
    lease: Any,
    *,
    ttl_seconds: int = _LEASE_TTL_SECONDS,
    interval_seconds: float = _LEASE_RENEW_INTERVAL_SECONDS,
) -> None:
    """Periodically renew *lease* until cancelled or ownership is lost."""
    while True:
        await asyncio.sleep(interval_seconds)
        renewed = await renew_distributed_lease(redis_client, lease, ttl_seconds)
        if not renewed:
            LOGGER.warning(
                "nightshift scheduler lease renewal returned False for %s",
                getattr(lease, "name", "nightshift-scheduler"),
            )
            return


async def _run_project_with_lease_renewal(
    app: FastAPI,
    *,
    project_id: str,
    redis_client: Any,
    lease: Any,
    ttl_seconds: int = _LEASE_TTL_SECONDS,
    renew_interval_seconds: float = _LEASE_RENEW_INTERVAL_SECONDS,
) -> tuple[bool, dict[str, Any]]:
    """Run one project Night Shift sweep while continuously renewing its leader lease."""
    if redis_client is None or getattr(lease, "mode", "local") == "local":
        return True, await execute_project_nightshift_run(app, project_id=project_id)
    renewed = await renew_distributed_lease(redis_client, lease, ttl_seconds)
    if not renewed:
        LOGGER.warning("nightshift scheduler lost lease before starting %s", project_id)
        return False, {"executed": False, "reason": "lease_lost", "project_id": project_id}
    renewal_task = asyncio.create_task(
        _renew_lease_loop(
            redis_client,
            lease,
            ttl_seconds=ttl_seconds,
            interval_seconds=renew_interval_seconds,
        )
    )
    try:
        result = await execute_project_nightshift_run(app, project_id=project_id)
        return True, result
    finally:
        renewal_task.cancel()
        with suppress(asyncio.CancelledError):
            await renewal_task


async def nightshift_scheduler_loop(app: FastAPI) -> None:
    """Background leader-leased loop polling opted-in project Night Shift schedules."""
    while True:
        try:
            settings = app.state.settings
            interval = max(
                10.0, float(getattr(settings, "nightshift_tick_interval_seconds", 60) or 60)
            )
            await asyncio.sleep(interval)
            if not bool(getattr(settings, "nightshift_scheduler_enabled", False)):
                continue
            redis_client = getattr(app.state, "redis", None)
            async with acquire_distributed_lease(
                redis_client,
                "nightshift-scheduler",
                owner_id=_owner_id(),
                ttl_seconds=_LEASE_TTL_SECONDS,
            ) as lease:
                if not lease.acquired:
                    continue
                _, db_ready = await ensure_runtime_ready(app)
                if not db_ready:
                    continue
                due = await asyncio.to_thread(
                    storage_nightshift.list_due_nightshift_policies,
                    settings,
                    now=datetime.now(UTC),
                    limit=5,
                )
                for policy in due:
                    lease_ok, outcome = await _run_project_with_lease_renewal(
                        app,
                        project_id=str(policy["project_id"]),
                        redis_client=redis_client,
                        lease=lease,
                    )
                    if not lease_ok:
                        break
                    await _defer_skipped_policy(settings, policy, outcome)
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception("nightshift scheduler loop iteration failed")
