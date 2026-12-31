"""Repair missions for Merge Queue items that conflicted or failed a gate."""

from __future__ import annotations

import hashlib
import subprocess
from datetime import UTC, datetime
from typing import Any

from . import storage_missions, storage_sprints
from .mission_attention import is_completion_blocked
from .models import MissionRecord, MissionState
from .project_identity import normalize_project_id
from .settings import Settings
from .workspace import MissionWorkspace, WorkspaceError, _run_git
from .workspace_git_worktree import remove_worktree_workspace, resolve_project_hub_paths

# Carried over so the repair keeps the original's scope, limits and data handling.
_INHERITED_METADATA_KEYS = (
    "tenant_id",
    "__data_classification__",
    "data_classification",
    "mission_charter",
    "feature_contract",
    "approved_sow_id",
    "approved_sow_digest",
    "spend_cap_usd",
    "build_tier",
    "baseline",
    "baseline_policy",
)


def _next_repair_id(settings: Settings, queue_id: str, gate: dict[str, Any]) -> tuple[str, int]:
    attempt = int(gate.get("repair_attempt") or 0)
    previous_id = str(gate.get("repair_mission_id") or "").strip()
    if previous_id:
        previous = storage_missions.fetch_mission(settings, previous_id)
        if previous is not None and not (
            previous.state == MissionState.failed
            or is_completion_blocked(previous.state, previous.metadata)
        ):
            raise ValueError(
                f"Repair mission {previous_id} already exists ({previous.state.value})."
            )
    attempt += 1
    digest = hashlib.sha256(f"{queue_id}:{attempt}".encode()).hexdigest()
    return f"mission-mqfix-{digest[:10]}", attempt


def _create_repair_workspace(
    settings: Settings, *, project_id: str, q_item: dict[str, Any], repair_id: str
) -> tuple[MissionWorkspace, list[str]]:
    """Check out the target branch with the original change applied, conflicts included."""
    hub_dir, _ = resolve_project_hub_paths(project_id, settings=settings)
    base_commit = str(q_item.get("base_commit_before") or "").strip()
    source_commit = str(q_item.get("source_commit") or "").strip()
    if not (hub_dir / "HEAD").is_file() or not base_commit or not source_commit:
        raise ValueError("The queued change is no longer available, so it cannot be repaired.")
    try:
        ws = MissionWorkspace.create_worktree_from_hub(
            project_id=project_id,
            hub_dir=hub_dir,
            base_commit=base_commit,
            mission_id=repair_id,
            workspace_id=f"ws-{repair_id}",
            settings=settings,
        )
    except (WorkspaceError, subprocess.CalledProcessError) as exc:
        raise ValueError(f"The target branch could not be checked out: {exc}") from exc
    try:
        _run_git(ws.workspace_dir, ["merge", "--squash", source_commit], check=False)
        unmerged = _run_git(
            ws.workspace_dir, ["diff", "--name-only", "--diff-filter=U"], check=False
        )
        conflicts = [ln.strip() for ln in str(unmerged.stdout or "").splitlines() if ln.strip()]
        _run_git(ws.workspace_dir, ["add", "-A"])
        staged = _run_git(ws.workspace_dir, ["diff", "--cached", "--quiet"], check=False)
        if staged.returncode == 0:
            raise ValueError("The queued change could not be applied to the target branch.")
        _run_git(ws.workspace_dir, ["commit", "-m", f"merge queue: apply {source_commit[:12]}"])
    except (ValueError, WorkspaceError, subprocess.CalledProcessError) as exc:
        remove_worktree_workspace(ws)
        if isinstance(exc, ValueError):
            raise
        raise ValueError(f"The queued change could not be applied: {exc}") from exc
    return ws, conflicts


def _repair_prompt(q_item: dict[str, Any], original: MissionRecord, conflicts: list[str]) -> str:
    gate = q_item.get("gate_report") if isinstance(q_item.get("gate_report"), dict) else {}
    lines = [
        f"Finish merging the change from mission {original.mission_id} "
        f"into {q_item['target_branch']}.",
        "The workspace is the current target branch with that change already applied.",
    ]
    if conflicts:
        lines.append(
            "These files contain Git conflict markers (<<<<<<<, =======, >>>>>>>). Resolve every "
            f"one, keeping the intent of both sides: {', '.join(conflicts[:40])}."
        )
    else:
        failed_gate = str((gate or {}).get("failure_gate") or "a merge check")
        lines.append(f"It applied cleanly, but {failed_gate} failed. Fix the combined code.")
    lines.append(f"The original request was:\n{original.prompt}")
    return "\n".join(lines)


def spawn_conflict_resolution_mission(
    settings: Settings,
    *,
    project_id: str,
    queue_id: str,
) -> dict[str, Any]:
    """Start one single-specialist `DEBUG_REPAIR` mission for a conflicted or failed queue item."""
    pid = normalize_project_id(project_id)
    q_item = storage_sprints.fetch_merge_queue_item(settings, pid, queue_id)
    if q_item is None:
        raise LookupError(f"Merge queue item {queue_id!r} not found")
    if q_item["status"] not in {"conflict_escalated", "gate_failed"}:
        raise ValueError(f"Queue item {queue_id!r} is in status {q_item['status']!r}, not escalated")
    original = storage_missions.fetch_mission(settings, str(q_item["mission_id"]))
    if original is None:
        raise LookupError(f"Original mission {q_item['mission_id']!r} not found")

    raw_gate = q_item.get("gate_report")
    gate: dict[str, Any] = dict(raw_gate) if isinstance(raw_gate, dict) else {}
    repair_id, attempt = _next_repair_id(settings, queue_id, gate)
    if storage_missions.fetch_mission(settings, repair_id) is not None:
        raise ValueError(f"Repair mission {repair_id} already exists.")
    ws, conflicts = _create_repair_workspace(
        settings, project_id=pid, q_item=q_item, repair_id=repair_id
    )

    original_meta = original.metadata if isinstance(original.metadata, dict) else {}
    meta: dict[str, Any] = {
        key: original_meta[key] for key in _INHERITED_METADATA_KEYS if key in original_meta
    }
    meta.update(
        {
            "project_id": pid,
            "mission_type": "DEBUG_REPAIR",
            "user_intent": "finalize_plan",
            "continued_from_mission_id": original.mission_id,
            "merge_queue_repair_for": queue_id,
            "conflict_files": conflicts or list(q_item.get("conflict_files") or []),
            "workspace": {
                "workspace_id": ws.workspace_id,
                "base_commit": ws.base_commit,
                "head_commit": ws.current_head(),
                "branch": ws.branch_name,
                "is_worktree": True,
            },
        }
    )
    for key in ("sprint_id", "sprint_item_id"):
        if q_item.get(key):
            meta[key] = q_item[key]

    record = MissionRecord(
        mission_id=repair_id,
        prompt=_repair_prompt(q_item, original, conflicts),
        requested_target_language=original.requested_target_language,
        project_id=pid,
        metadata=meta,
        state=MissionState.queued,
        created_at=datetime.now(UTC),
    )
    if not storage_missions.persist_intake_mission(
        settings, record, f"merge-queue-repair:{queue_id}"
    ):
        raise ValueError(f"Repair mission {repair_id} already exists.")
    storage_sprints.update_merge_queue_item(
        settings,
        pid,
        queue_id,
        status=str(q_item["status"]),
        gate_report={**gate, "repair_mission_id": repair_id, "repair_attempt": attempt},
    )
    if q_item.get("sprint_id") and q_item.get("sprint_item_id"):
        storage_sprints.transition_sprint_item_column(
            settings,
            str(q_item["sprint_id"]),
            str(q_item["sprint_item_id"]),
            column_state="in_engineering",
            mission_id=repair_id,
            clear_blocker=True,
        )
    return {
        "repair_mission_id": repair_id,
        "queue_id": queue_id,
        "target_branch": q_item["target_branch"],
    }


__all__ = ["spawn_conflict_resolution_mission"]
