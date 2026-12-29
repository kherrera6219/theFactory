"""nightshift_scheduler.py — Opt-in leader-leased Night Shift maintenance orchestrator.

Default ``OFF`` globally (``NIGHTSHIFT_SCHEDULER_ENABLED=false``) and per project.
Runs scheduled checks inside disposable worktrees under AGENT-04-ACCOUNTANT CFO
budget caps and writes strictly read-only proposals to the Executive Decision Inbox.
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from shared_runtime.distributed_lock import acquire_distributed_lease, renew_distributed_lease

from . import audit_events, storage, storage_nightshift, storage_projects
from .mission_attention import is_system_mission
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
from .runtime import ensure_runtime_ready
from .workspace import MissionWorkspace

LOGGER = logging.getLogger(__name__)


def _owner_id() -> str:
    return (
        os.getenv("ORCHESTRATOR_INSTANCE_ID", "").strip()
        or f"{socket.gethostname()}:{os.getpid()}"
    )


def has_active_daytime_missions(settings: Any) -> bool:
    """Return True if any non-system user mission is currently queued or running."""
    try:
        missions = storage.list_missions(settings, 100)
    except Exception:  # noqa: BLE001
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
        return {"executed": False, "reason": "emergency_stopped", "project_id": project_id}

    should_yield = (
        not ignore_active_missions
        and bool(getattr(settings, "nightshift_yield_to_active_missions", True))
        and bool(policy.get("pause_when_active_missions", True))
        and await asyncio.to_thread(has_active_daytime_missions, settings)
    )
    if should_yield:
        return {"executed": False, "reason": "yielded_to_active_missions", "project_id": project_id}

    ws = source_ws
    base_version_id: str | None = None
    commit = target_commit
    if ws is None:
        ws, base_version_id, commit = await asyncio.to_thread(
            _resolve_project_source_workspace, settings, project_id
        )
    if ws is None or not commit:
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

    disposable_root: Path | None = None
    proposals_created: list[dict[str, Any]] = []
    jobs_summary: dict[str, Any] = {"budget_snapshot": budget_info, "jobs_executed": []}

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
        ) as ctx:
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
                open_issues=open_issues or [],
                release_commit=commit,
                repro_runner=repro_runner,
                jobs_summary=jobs_summary,
            )
            eff_routing = str(ctx["effective_routing_mode"])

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
        )
        await _record_nightshift_audit_action(
            settings=settings,
            sys_mission_id=sys_mission_id,
            project_id=project_id,
            run_id=run_id,
            status=term_status,
            spent_usd=spent_usd,
            proposals_count=len(proposals_created),
        )
        return {
            "executed": True,
            "read_only": True,
            "run": final_run,
            "cfo_report": cfo_report,
            "proposals": proposals_created,
        }
    except Exception as exc:
        LOGGER.exception("Night Shift run %s for project %s failed", run_id, project_id)
        await summarize_nightshift_cfo_spend(
            settings=settings,
            system_mission_id=sys_mission_id,
            allocated_cap_usd=allocated_cap,
            routing_mode=routing_mode,
        )
        await asyncio.to_thread(
            storage_nightshift.finalize_nightshift_run,
            settings,
            run_id=run_id,
            project_id=project_id,
            status="failed",
            spent_usd=0.0,
            jobs_summary={"error": type(exc).__name__},
        )
        return {"executed": False, "reason": "run_failed", "error": type(exc).__name__}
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
            run_cve_and_dep_hygiene_job(
                run_id=run_id, generated_output=generated_output, language=language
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
        candidates.extend(run_workflow_replay_job(recordings=workflow_recordings))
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
    return candidates


async def _record_nightshift_audit_action(
    *,
    settings: Any,
    sys_mission_id: str,
    project_id: str,
    run_id: str,
    status: str,
    spent_usd: float,
    proposals_count: int,
) -> None:
    record_fn = getattr(audit_events, "record_support_agent_action", None)
    if not callable(record_fn):
        return
    try:
        res = record_fn(
            settings=settings,
            mission_id=sys_mission_id,
            project_id=project_id,
            agent_id="AGENT-04-ACCOUNTANT",
            event_type="NIGHTSHIFT_RUN_COMPLETED",
            summary=f"Night Shift run {run_id} ({status}): ${spent_usd:.4f}, {proposals_count} proposal(s)",
            details={"run_id": run_id, "status": status, "spent_usd": spent_usd, "read_only": True},
        )
        if hasattr(res, "__await__"):
            await res
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("nightshift audit event skipped: %s", exc)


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
                ttl_seconds=60,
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
                    if redis_client is not None and lease.mode != "local":
                        await renew_distributed_lease(redis_client, lease, 60)
                    await execute_project_nightshift_run(
                        app, project_id=str(policy["project_id"])
                    )
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception("nightshift scheduler loop iteration failed")
