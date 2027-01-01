"""Eligibility, rebased-code checks and delivery helpers for the Merge Queue."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from . import storage_sprints
from .models import MissionRecord
from .project_identity import normalize_project_id
from .settings import Settings
from .workspace import MissionWorkspace, WorkspaceError, _run_git
from .workspace_binding_api import _assert_mission_verified_for_push
from .workspace_git_worktree import push_verified_commit_to_mirror, resolve_mirror_git_dir

LOGGER = logging.getLogger(__name__)


def merge_ineligibility_reason(mission: MissionRecord, project_id: str) -> str | None:
    """Explain why *mission* may not be merged into *project_id*, or None when it may.

    Uses the same gates as a branch push, so a mission that cannot be pushed to the user's
    repository cannot reach it through the queue either.
    """
    meta = mission.metadata if isinstance(mission.metadata, dict) else {}
    owner = str(mission.project_id or meta.get("project_id") or "").strip()
    if not owner or normalize_project_id(owner) != normalize_project_id(project_id):
        return f"Mission {mission.mission_id} does not belong to this project."
    try:
        _assert_mission_verified_for_push(mission, meta)
    except HTTPException as exc:
        return str(exc.detail)
    return None


def require_matching_sprint_ticket(
    settings: Settings, *, project_id: str, mission_id: str, sprint_id: str, sprint_item_id: str
) -> None:
    """Reject a sprint ticket that belongs to another project or another mission."""
    if storage_sprints.fetch_project_sprint(settings, project_id, sprint_id) is None:
        raise ValueError(f"Sprint {sprint_id!r} does not belong to this project.")
    item = storage_sprints.fetch_sprint_item(settings, sprint_id, sprint_item_id)
    if item is None or str(item.get("mission_id") or "") != mission_id:
        raise ValueError(f"Sprint ticket {sprint_item_id!r} was not delivered by {mission_id}.")


async def recheck_rebased_code(
    *,
    mission: MissionRecord,
    metadata: dict[str, Any],
    bundle: dict[str, Any],
    rebased_digest: str,
    settings: Settings,
    run_qc: bool,
) -> dict[str, Any] | None:
    """Rebuild the equivalence and runtime QC reports for the rebased code.

    Updates *metadata* (a copy owned by the caller) and returns the QC report, or None when
    runtime QC is disabled. The reports saved with the mission describe the code before the
    rebase, so they say nothing about the combination with other merged work.
    """
    from .cto_review_repair import _rebuild_equivalence_report  # noqa: PLC0415
    from .mission_flow_v2.base import (  # noqa: PLC0415
        _data_classification_scope,
        _resolve_data_classification,
    )
    from .rqca_agent import run_runtime_qc  # noqa: PLC0415

    metadata["generated_output"] = bundle
    metadata.pop("equivalence_report", None)
    with _data_classification_scope(_resolve_data_classification(mission, metadata)):
        await _rebuild_equivalence_report(mission=mission, metadata=metadata, settings=settings)
    equivalence = metadata.get("equivalence_report")
    if isinstance(equivalence, dict):
        equivalence["artifact_digest"] = rebased_digest

    if not run_qc or not bool(getattr(settings, "rqca_agent_enabled", False)):
        return None
    raw_manifest = metadata.get("testdata_manifest")
    raw_tests = metadata.get("integration_tests")
    report = await run_runtime_qc(
        mission_id=mission.mission_id,
        generated_output=bundle,
        testdata_manifest=dict(raw_manifest) if isinstance(raw_manifest, dict) else {},
        integration_tests=raw_tests if isinstance(raw_tests, dict) else None,
        language=str(mission.requested_target_language or "python"),
        settings=settings,
    )
    report["artifact_digest"] = rebased_digest
    return report


def keep_merged_commit_in_workspace(
    source_ws: MissionWorkspace, *, hub_dir: Path, commit: str, queue_id: str
) -> bool:
    """Copy the merged commit into the mission workspace that the accepted version names."""
    try:
        _run_git(
            source_ws.workspace_dir,
            ["fetch", "--no-tags", str(hub_dir), f"+{commit}:refs/thefactory/merged/{queue_id}"],
        )
    except (WorkspaceError, subprocess.CalledProcessError) as exc:
        LOGGER.warning("could not copy merged commit into %s: %s", source_ws.workspace_id, exc)
        return False
    return True


def publish_merge_to_mirror(
    settings: Settings,
    *,
    project_id: str,
    merged_ws: MissionWorkspace,
    branch_name: str,
    commit: str,
) -> dict[str, Any]:
    """Push the merged branch to the bound repository's mirror, ready for the host push.

    Never raises: the merge itself has already happened, so a failure here is reported.
    """
    binding = storage_sprints.fetch_project_repo_binding(settings, project_id)
    if not isinstance(binding, dict) or not binding.get("mirror_rel_path"):
        return {"published": False, "reason": "no_bound_repository"}
    try:
        push_verified_commit_to_mirror(
            merged_ws,
            mirror_git_dir=resolve_mirror_git_dir(str(binding["mirror_rel_path"]), settings=settings),
            branch_name=branch_name,
            target_commit=commit,
        )
    except (WorkspaceError, subprocess.CalledProcessError) as exc:
        LOGGER.warning("merged branch %s was not published to the mirror: %s", branch_name, exc)
        return {"published": False, "reason": str(exc)[:300]}
    return {"published": True, "branch": branch_name, "commit": commit}


__all__ = [
    "keep_merged_commit_in_workspace",
    "merge_ineligibility_reason",
    "publish_merge_to_mirror",
    "recheck_rebased_code",
    "require_matching_sprint_ticket",
]
