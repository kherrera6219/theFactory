"""Sprint SOW approval, bounded `git worktree` squad dispatch, and Kanban board reconciliation."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shared_runtime.distributed_lock import acquire_distributed_lease
from shared_runtime.structured_logging import (
    correlation_log_context,
    mission_log_context,
    project_log_context,
    sprint_log_context,
)
from shared_runtime.tracing import start_linked_span

from . import storage_missions, storage_projects, storage_sprints
from .broker_throttle import effective_parallel_workers
from .metrics_v310 import record_sprint_wave_dispatch
from .mission_attention import is_completion_blocked
from .models import MissionRecord, MissionState
from .project_identity import normalize_project_id
from .settings import Settings
from .sow_store import save_approved_sow
from .workspace import MissionWorkspace, WorkspaceError
from .workspace_git_worktree import (
    ensure_project_bare_hub,
    remove_worktree_workspace,
    resolve_mirror_git_dir,
    resolve_project_hub_paths,
)

LOGGER = logging.getLogger(__name__)


def approve_sprint_sow(
    settings: Settings,
    *,
    project_id: str,
    sprint_id: str,
    approved_by: str = "operator",
    unpriced_ack: bool = False,
) -> dict[str, Any]:
    """Persist approved SOW documents for all quoted Sprint tickets and activate the Sprint."""
    pid = normalize_project_id(project_id)
    sprint = storage_sprints.fetch_project_sprint(settings, pid, sprint_id)
    if sprint is None:
        raise LookupError(f"Sprint {sprint_id!r} not found for project {pid!r}")

    items = storage_sprints.list_sprint_items(settings, sprint_id)
    approved_items: list[dict[str, Any]] = []
    for item in items:
        raw_meta = item.get("metadata")
        meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
        fc = meta.get("feature_contract")
        if not isinstance(fc, dict):
            fc = {
                "title": item["title"],
                "scope": item["objective"],
                "deliverables": item.get("predicted_files") or [item["title"]],
                "acceptance_criteria": item.get("acceptance_criteria") or [item["title"]],
                "out_of_scope": ["Outside declared ticket scope"],
                "cost_estimate": {
                    "likely_usd": item.get("quoted_likely_usd") or 0.0,
                    "pricing_known": item.get("quoted_likely_usd") is not None,
                },
            }
        if item.get("sow_id") and item.get("sow_digest"):
            approved_items.append(item)
            continue
        sow_doc = save_approved_sow(
            settings,
            fc,
            approved_by=approved_by,
            unpriced_ack=unpriced_ack,
        )
        updated = storage_sprints.transition_sprint_item_column(
            settings,
            sprint_id,
            str(item["sprint_item_id"]),
            column_state="sow_quoted",
            sow_id=str(sow_doc["sow_id"]),
            sow_digest=str(sow_doc["digest"]),
            metadata={"sow_approved_by": approved_by, "sow_approved_at": sow_doc["approved_at"]},
        )
        approved_items.append(updated or item)

    updated_sprint = storage_sprints.update_project_sprint(
        settings,
        pid,
        sprint_id,
        status="active",
        metadata={"approved_by": approved_by, "approved_at": datetime.now(UTC).isoformat()},
    )
    return {"sprint": updated_sprint or sprint, "items": approved_items}


def _prepare_ticket_worktree(
    settings: Settings,
    *,
    project_id: str,
    sprint: dict[str, Any],
    mission_id: str,
) -> MissionWorkspace | None:
    if not bool(getattr(settings, "git_worktree_squads_enabled", False)):
        return None
    hub_dir, _cache_dir = resolve_project_hub_paths(project_id, settings=settings)
    base_commit = str(sprint.get("head_commit") or sprint.get("base_commit") or "").strip()

    if not (hub_dir / "HEAD").is_file():
        binding = storage_sprints.fetch_project_repo_binding(settings, project_id)
        if not isinstance(binding, dict) or not binding.get("mirror_rel_path"):
            return None
        try:
            mirror_dir = resolve_mirror_git_dir(str(binding["mirror_rel_path"]), settings=settings)
            hub_dir, resolved_sha = ensure_project_bare_hub(
                project_id,
                source_git_dir_or_ws=mirror_dir,
                base_ref=f"refs/heads/{binding.get('default_branch') or 'main'}",
                integration_branch=str(sprint.get("integration_branch") or ""),
                settings=settings,
            )
            base_commit = base_commit or resolved_sha
        except WorkspaceError as exc:
            LOGGER.warning("skipping worktree provisioning for %s: %s", mission_id, exc)
            return None

    if not base_commit:
        base_commit = "baseline"
    try:
        return MissionWorkspace.create_worktree_from_hub(
            project_id=project_id,
            hub_dir=hub_dir,
            base_commit=base_commit,
            mission_id=mission_id,
            workspace_id=f"ws-{mission_id}",
            display_name=str(sprint.get("title") or project_id),
            settings=settings,
        )
    except WorkspaceError as exc:
        LOGGER.warning("failed creating worktree for %s: %s", mission_id, exc)
        return None


def _build_sprint_child_mission(
    *,
    project_id: str,
    sprint: dict[str, Any],
    item: dict[str, Any],
    mission_id: str,
    ws: MissionWorkspace | None,
) -> MissionRecord:
    raw_item_meta = item.get("metadata")
    item_meta: dict[str, Any] = raw_item_meta if isinstance(raw_item_meta, dict) else {}
    raw_fc = item_meta.get("feature_contract")
    fc: dict[str, Any] = raw_fc if isinstance(raw_fc, dict) else {}
    reserved_cap = item_meta.get("reserved_spend_cap_usd")
    meta: dict[str, Any] = {
        "project_id": project_id,
        "project_name": sprint.get("title") or project_id,
        "sprint_id": sprint["sprint_id"],
        "sprint_item_id": item["sprint_item_id"],
        "sprint_wave_index": item["wave_index"],
        "mission_type": item["mission_type"],
        "name": item["title"],
        "feature_contract": fc,
        "user_intent": "finalize_plan",
    }
    if sprint.get("tenant_id"):
        meta["tenant_id"] = sprint["tenant_id"]
    if item.get("sow_id"):
        meta["approved_sow_id"] = item["sow_id"]
    if item.get("sow_digest"):
        meta["approved_sow_digest"] = item["sow_digest"]
    if isinstance(reserved_cap, (int, float)) and float(reserved_cap) > 0:
        meta["spend_cap_usd"] = float(reserved_cap)
    if ws is not None:
        meta["workspace"] = {
            "workspace_id": ws.workspace_id,
            "base_commit": ws.base_commit,
            "head_commit": ws.current_head(),
            "branch": ws.branch_name,
            "is_worktree": True,
            "hub_git_dir": str(Path(ws.metadata.get("hub_git_dir") or "")),
        }

    return MissionRecord(
        mission_id=mission_id,
        prompt=f"{item['title']}\n\n{item['objective']}",
        requested_target_language=str(item["requested_target_language"]),
        project_id=project_id,
        metadata=meta,
        state=MissionState.queued,
        created_at=datetime.now(UTC),
    )


def _select_ready_wave_items(
    items: list[dict[str, Any]],
    by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    ready: list[dict[str, Any]] = []
    for item in items:
        if item.get("column_state") != "sow_quoted" or item.get("mission_id") or not item.get("sow_id"):
            continue
        deps = [str(d) for d in (item.get("depends_on") or []) if str(d) in by_id]
        if all(by_id[d].get("column_state") == "shipped" for d in deps):
            ready.append(item)
    if not ready:
        return []
    earliest = min(int(i["wave_index"]) for i in ready)
    return [i for i in ready if int(i["wave_index"]) == earliest]


def _launch_single_sprint_item(
    settings: Settings,
    *,
    pid: str,
    sprint: dict[str, Any],
    item: dict[str, Any],
) -> dict[str, Any]:
    sprint_id = str(sprint["sprint_id"])
    mission_id = f"mission-{uuid.uuid4().hex[:12]}"
    with mission_log_context(mission_id), project_log_context(pid), sprint_log_context(sprint_id):
        ws = _prepare_ticket_worktree(settings, project_id=pid, sprint=sprint, mission_id=mission_id)
        record = _build_sprint_child_mission(
            project_id=pid, sprint=sprint, item=item, mission_id=mission_id, ws=ws
        )
        try:
            storage_missions.persist_intake_mission(
                settings, record, f"sprint:{sprint_id}:{item['sprint_item_id']}"
            )
            if item.get("work_item_id"):
                storage_projects.upsert_work_item(
                    settings,
                    project_id=pid,
                    work_item_id=str(item["work_item_id"]),
                    title=str(item["title"]),
                    status="in_progress",
                    source="sprint",
                    mission_id=mission_id,
                    sort_order=int(item.get("sort_order") or 0),
                )
            updated_item = storage_sprints.transition_sprint_item_column(
                settings,
                sprint_id,
                str(item["sprint_item_id"]),
                column_state="in_engineering",
                mission_id=mission_id,
                clear_blocker=True,
            )
        except Exception:
            if ws is not None:
                try:
                    remove_worktree_workspace(ws)
                except Exception as cleanup_exc:  # noqa: BLE001
                    LOGGER.warning(
                        "failed cleaning up worktree %s after dispatch error: %s",
                        ws.workspace_id,
                        cleanup_exc,
                    )
            raise
        LOGGER.info(
            "dispatched sprint ticket",
            extra={
                "project_id": pid,
                "sprint_id": sprint_id,
                "sprint_item_id": str(item["sprint_item_id"]),
                "mission_id": mission_id,
            },
        )
    return updated_item or {**item, "mission_id": mission_id, "column_state": "in_engineering"}


def dispatch_ready_sprint_wave(
    settings: Settings,
    *,
    project_id: str,
    sprint_id: str,
    app: Any = None,
    max_parallel_override: int | None = None,
) -> dict[str, Any]:
    """Launch ready single-specialist Sprint tickets up to the configured squad concurrency cap.

    Never invokes ``start_lifecycle_task`` inside this synchronous helper so it is
    safe to run via ``asyncio.to_thread``; async callers must start lifecycles on
    the event loop using the returned ``launched_mission_ids``.
    """
    del app
    pid = normalize_project_id(project_id)
    with (
        project_log_context(pid),
        sprint_log_context(sprint_id),
        correlation_log_context(f"sprint:{sprint_id}"),
        start_linked_span(
            "sprint.dispatch_wave",
            attributes={"project_id": pid, "sprint_id": sprint_id},
        ),
    ):
        sprint = storage_sprints.fetch_project_sprint(settings, pid, sprint_id)
        if sprint is None:
            raise LookupError(f"Sprint {sprint_id!r} not found for project {pid!r}")

        items = storage_sprints.list_sprint_items(settings, sprint_id)
        by_id = {str(i["sprint_item_id"]): i for i in items}
        active_count = sum(1 for i in items if i.get("column_state") == "in_engineering")
        raw_cap = (
            int(max_parallel_override)
            if max_parallel_override is not None
            else int(getattr(settings, "sprint_max_parallel_missions", 2) or 2)
        )
        bounded_cap = max(1, min(4, effective_parallel_workers(raw_cap, agent_target="AGENT-02-CEO")))
        available_slots = max(0, bounded_cap - active_count)
        if sprint.get("status") != "active" or available_slots == 0:
            outcome = "inactive" if sprint.get("status") != "active" else "empty"
            record_sprint_wave_dispatch(outcome)
            LOGGER.info(
                "sprint wave dispatch skipped",
                extra={"project_id": pid, "sprint_id": sprint_id, "outcome": outcome},
            )
            return {
                "launched": [],
                "launched_mission_ids": [],
                "active_in_engineering": active_count,
                "cap": bounded_cap,
            }

        wave_candidates = _select_ready_wave_items(items, by_id)
        launched = [
            _launch_single_sprint_item(settings, pid=pid, sprint=sprint, item=item)
            for item in wave_candidates[:available_slots]
        ]
        launched_mission_ids = [
            str(item["mission_id"]) for item in launched if str(item.get("mission_id") or "").strip()
        ]
        outcome = "dispatched" if launched else "empty"
        record_sprint_wave_dispatch(outcome)
        LOGGER.info(
            "sprint wave dispatch completed",
            extra={
                "project_id": pid,
                "sprint_id": sprint_id,
                "outcome": outcome,
                "launched_count": len(launched),
                "active_in_engineering": active_count + len(launched),
            },
        )
        return {
            "launched": launched,
            "launched_mission_ids": launched_mission_ids,
            "active_in_engineering": active_count + len(launched),
            "cap": bounded_cap,
        }


async def dispatch_ready_sprint_wave_guarded(
    settings: Settings,
    *,
    project_id: str,
    sprint_id: str,
    redis_client: Any = None,
    max_parallel_override: int | None = None,
    ttl_seconds: int = 60,
) -> dict[str, Any]:
    """Run ``dispatch_ready_sprint_wave`` under a distributed per-sprint lease."""
    pid = normalize_project_id(project_id)
    async with acquire_distributed_lease(
        redis_client,
        f"sprint-dispatch:{pid}:{sprint_id}",
        owner_id="AGENT-02-CEO",
        ttl_seconds=ttl_seconds,
    ) as lease:
        if not lease.acquired:
            record_sprint_wave_dispatch("lease_busy")
            LOGGER.info(
                "sprint wave dispatch lease busy",
                extra={"project_id": pid, "sprint_id": sprint_id},
            )
            return {
                "launched": [],
                "launched_mission_ids": [],
                "active_in_engineering": 0,
                "reason": "sprint_dispatch_lease_busy",
            }
        return await asyncio.to_thread(
            dispatch_ready_sprint_wave,
            settings,
            project_id=pid,
            sprint_id=sprint_id,
            max_parallel_override=max_parallel_override,
        )


def _reconcile_single_engineering_item(
    settings: Settings,
    sprint: dict[str, Any],
    item: dict[str, Any],
    mission: MissionRecord,
) -> dict[str, Any]:
    sprint_id = str(sprint["sprint_id"])
    iid = str(item["sprint_item_id"])
    meta = mission.metadata if isinstance(mission.metadata, dict) else {}
    blocked = is_completion_blocked(mission.state, meta)

    if mission.state == MissionState.complete and not blocked:
        auto_enq = bool(
            sprint.get("auto_enqueue_merge")
            and getattr(settings, "merge_queue_enabled", False)
            and getattr(settings, "merge_queue_auto_enqueue_enabled", False)
        )
        if auto_enq:
            from .merge_queue import enqueue_verified_mission

            enqueue_verified_mission(
                settings,
                project_id=str(sprint["project_id"]),
                mission_id=mission.mission_id,
                sprint_id=sprint_id,
                sprint_item_id=iid,
                target_branch=str(sprint["integration_branch"]),
                enqueued_by="AGENT-02-CEO",
            )
            refreshed = storage_sprints.fetch_sprint_item(settings, sprint_id, iid)
            return refreshed or item
        updated = storage_sprints.transition_sprint_item_column(
            settings, sprint_id, iid, column_state="cto_review", clear_blocker=True
        )
        return updated or item

    reason_str: str | None = None
    if blocked:
        reason_str = str(meta.get("block_reason") or "Completion gate blocked")
    elif mission.state == MissionState.clarifying:
        reason_str = "Awaiting PM clarification"
    elif mission.state == MissionState.failed:
        reason_str = str(meta.get("failure_reason") or "Mission failed")

    if reason_str != item.get("blocker_reason"):
        updated = storage_sprints.transition_sprint_item_column(
            settings,
            sprint_id,
            iid,
            column_state="in_engineering",
            blocker_reason=reason_str,
            clear_blocker=(reason_str is None),
        )
        return updated or item
    return item


def reconcile_sprint_board_state(
    settings: Settings,
    *,
    project_id: str,
    sprint_id: str,
) -> dict[str, Any]:
    """Sync live child mission states onto the 6-column Sprint Board."""
    pid = normalize_project_id(project_id)
    sprint = storage_sprints.fetch_project_sprint(settings, pid, sprint_id)
    if sprint is None:
        raise LookupError(f"Sprint {sprint_id!r} not found for project {pid!r}")

    items = storage_sprints.list_sprint_items(settings, sprint_id)
    summaries = storage_missions.list_missions_summary(settings, project_id=pid, limit=300)
    missions_by_id = {m.mission_id: m for m in summaries}

    reconciled_items: list[dict[str, Any]] = []
    for item in items:
        mid = str(item.get("mission_id") or "").strip()
        if item.get("column_state") == "in_engineering" and mid and mid in missions_by_id:
            item = _reconcile_single_engineering_item(settings, sprint, item, missions_by_id[mid])
        reconciled_items.append(item)

    if reconciled_items and all(i.get("column_state") == "shipped" for i in reconciled_items):
        if sprint.get("status") != "completed":
            sprint = (
                storage_sprints.update_project_sprint(settings, pid, sprint_id, status="completed")
                or sprint
            )

    columns: dict[str, list[dict[str, Any]]] = {
        col: []
        for col in ("backlog", "sow_quoted", "in_engineering", "cto_review", "merge_queue", "shipped")
    }
    mission_summaries_out: dict[str, dict[str, Any]] = {}
    for item in reconciled_items:
        col = str(item.get("column_state") or "backlog")
        columns.setdefault(col, []).append(item)
        mid = str(item.get("mission_id") or "").strip()
        if mid and mid in missions_by_id:
            m = missions_by_id[mid]
            mission_summaries_out[mid] = {
                "mission_id": m.mission_id,
                "state": m.state.value,
                "language": m.requested_target_language,
                "blocked": is_completion_blocked(m.state, m.metadata),
            }

    return {
        "sprint": sprint,
        "items": reconciled_items,
        "columns": columns,
        "missions": mission_summaries_out,
    }
