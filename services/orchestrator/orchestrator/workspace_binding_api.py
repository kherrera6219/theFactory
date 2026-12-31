"""HTTP/service helpers for opt-in local Git mirror binding, delta sync, and branch push."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException

from . import storage_projects, storage_sprints
from .aim_generator import generate_workspace_aim
from .audit_events import record_audit_event
from .equivalence_verifier import mission_requires_equivalence
from .indexer_delta_sync import index_workspace_delta
from .mission_attention import is_completion_blocked
from .models import MissionState
from .project_identity import normalize_project_id, resolve_project_id
from .repo_rules_ingestor import ingest_workspace_agent_conventions
from .workspace import (
    DEFAULT_SUBDIRECTORY,
    MissionWorkspace,
    WorkspaceError,
    WorkspaceSecurityError,
    workspace_from_mission_metadata,
)
from .workspace_git_worktree import (
    cache_hub_artifact,
    ensure_project_bare_hub,
    load_hub_artifact,
    maintain_hub_storage,
    push_verified_commit_to_mirror,
    resolve_mirror_git_dir,
    validate_factory_push_branch,
)

_SAFE_SLUG_RE = re.compile(r"[^a-z0-9._-]+")
LOGGER = logging.getLogger(__name__)


def _require_binding_feature_enabled(settings: Any) -> None:
    if not bool(getattr(settings, "local_git_binding_enabled", True)):
        raise HTTPException(
            status_code=403,
            detail="Local Git repository binding is disabled (LOCAL_GIT_BINDING_ENABLED=false).",
        )


def _derive_factory_branch_slug(mission_id: str, requested_branch: str | None = None) -> str:
    if requested_branch and str(requested_branch).strip():
        raw = str(requested_branch).strip()
        candidate = raw if raw.startswith("factory/") else f"factory/{raw.lstrip('/')}"
        return validate_factory_push_branch(candidate)
    slug = _SAFE_SLUG_RE.sub("-", str(mission_id or "").strip().lower()).strip("-")
    if not slug:
        slug = "delivery"
    return validate_factory_push_branch(f"factory/{slug[:72]}")


def _assert_mission_verified_for_push(mission: Any, metadata: dict[str, Any]) -> None:
    state = getattr(mission, "state", None)
    if state != MissionState.complete or is_completion_blocked(state, metadata):
        raise HTTPException(
            status_code=409,
            detail=(
                f"Mission {getattr(mission, 'mission_id', '')} is not in a verified COMPLETE state; "
                "all completion gates must pass before pushing a local branch."
            ),
        )
    rqca = metadata.get("runtime_qc_report")
    if isinstance(rqca, dict) and str(rqca.get("verdict") or "").upper() in {"FAIL", "BLOCKED"}:
        raise HTTPException(status_code=409, detail="Runtime QC verdict failed; branch push blocked.")
    pres = metadata.get("preservation_report")
    if isinstance(pres, dict) and str(pres.get("verdict") or "").upper() == "REGRESSED":
        raise HTTPException(
            status_code=409,
            detail="Baseline preservation gate regressed; branch push blocked.",
        )
    if not isinstance(metadata.get("security_compliance_report"), dict):
        raise HTTPException(
            status_code=409,
            detail="Security compliance report is missing for this revision; branch push refused.",
        )
    if mission_requires_equivalence(metadata) and not isinstance(
        metadata.get("equivalence_report"), dict
    ):
        raise HTTPException(
            status_code=409,
            detail="Equivalence report is missing for this revision; branch push refused.",
        )
    for gate_key, label in (
        ("equivalence_report", "Equivalence"),
        ("security_compliance_report", "Security compliance"),
        ("requirement_validation_report", "Requirement validation"),
    ):
        rep = metadata.get(gate_key)
        if isinstance(rep, dict) and rep.get("blocking") is True:
            raise HTTPException(status_code=409, detail=f"{label} gate is blocking; branch push refused.")


def bind_or_sync_local_mirror_sync(
    payload: dict[str, Any],
    *,
    settings: Any,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """Bind or incrementally delta-sync a host bare mirror under `repo-mirrors`."""
    _require_binding_feature_enabled(settings)
    raw_pid = str(payload.get("project_id") or payload.get("display_name") or "").strip()
    if not raw_pid:
        raise HTTPException(status_code=400, detail="project_id or display_name is required.")
    project_id = normalize_project_id(raw_pid)
    mirror_rel = str(payload.get("mirror_rel_path") or "").strip()
    if not mirror_rel:
        raise HTTPException(status_code=400, detail="mirror_rel_path is required.")
    default_branch = str(payload.get("default_branch") or payload.get("source_ref") or "main").strip()
    if not default_branch or default_branch.startswith("-") or ".." in default_branch:
        raise HTTPException(status_code=400, detail="Invalid default_branch.")

    try:
        mirror_dir = resolve_mirror_git_dir(mirror_rel, settings=settings)
        prior_binding = storage_sprints.fetch_project_repo_binding(settings, project_id)
        old_indexed = (
            str(prior_binding.get("last_indexed_commit") or "").strip() or None
            if isinstance(prior_binding, dict)
            else None
        )
        # A missing branch is an error: using HEAD instead would bind different code
        # under the name the operator chose.
        base_ref = str(payload.get("ref") or f"refs/heads/{default_branch}").strip()
        hub_dir, new_commit = ensure_project_bare_hub(
            project_id,
            source_git_dir_or_ws=mirror_dir,
            base_ref=base_ref,
            settings=settings,
        )

        binding_id = (
            str(prior_binding["binding_id"])
            if isinstance(prior_binding, dict) and prior_binding.get("binding_id")
            else str(payload.get("binding_id") or f"bind-{project_id[:32]}").strip()
        )
        ws_id = str(payload.get("workspace_id") or f"ws-{project_id[:48]}").strip()
        prior_index = load_hub_artifact(hub_dir, "index", old_indexed) if old_indexed else None
        ws = MissionWorkspace.create_worktree_from_hub(
            project_id=project_id,
            hub_dir=hub_dir,
            base_commit=new_commit,
            mission_id=f"sync-{project_id[:32]}",
            workspace_id=ws_id,
            display_name=str(payload.get("display_name") or project_id),
            branch_name="baseline",
            subdirectory=str(payload.get("subdirectory") or DEFAULT_SUBDIRECTORY),
            settings=settings,
        )
        ws.metadata["source_type"] = "local_git_bound"
        ws.metadata["binding_id"] = binding_id
        ws.metadata["mirror_rel_path"] = mirror_rel
        ws._write_meta_file(ws.workspace_dir, ws.metadata)
    except (WorkspaceSecurityError, WorkspaceError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    index_data = index_workspace_delta(
        ws,
        old_commit=old_indexed,
        new_commit=new_commit,
        prior_index=prior_index,
        git_dir_for_diff=hub_dir,
        settings=settings,
    )
    cached_aim = load_hub_artifact(hub_dir, "aim", new_commit)
    aim = (
        cached_aim
        if isinstance(cached_aim, dict)
        else generate_workspace_aim(ws, index_data=index_data, settings=settings)
    )
    cache_hub_artifact(hub_dir, "index", new_commit, index_data)
    cache_hub_artifact(hub_dir, "aim", new_commit, aim)
    maintain_hub_storage(hub_dir)

    dirty_tree = bool(payload.get("dirty_tree_detected", False))
    display_path = str(payload.get("display_path") or payload.get("display_name") or project_id)
    storage_projects.upsert_project(
        settings,
        project_id=project_id,
        project_name=str(payload.get("display_name") or project_id),
        source="local_git_bound",
        metadata={"binding_id": binding_id, "workspace_id": ws.workspace_id},
    )
    ingest_workspace_agent_conventions(ws, settings=settings, project_id=project_id)
    binding = storage_sprints.upsert_project_repo_binding(
        settings,
        project_id=project_id,
        binding_id=binding_id,
        tenant_id=tenant_id,
        binding_mode="local_git_bound",
        mirror_rel_path=mirror_rel,
        display_path=display_path,
        default_branch=default_branch,
        last_synced_commit=new_commit,
        last_indexed_commit=new_commit,
        dirty_tree_detected=dirty_tree,
        metadata={"workspace_id": ws.workspace_id, "hub_git_dir": str(hub_dir)},
    )
    max_files = max(1, min(800, int(payload.get("max_files") or 300)))
    all_entries = ws.list_files(
        subdirectory=str(payload.get("subdirectory") or DEFAULT_SUBDIRECTORY)
    )
    entries = all_entries[:max_files]
    total_lines = sum(int(item.get("estimated_lines") or 0) for item in entries)
    total_bytes = sum(int(item.get("size_bytes") or 0) for item in entries)
    stats = index_data.get("index_stats") or {}

    logs = [
        f"Synced bound local Git mirror {mirror_rel} at {default_branch}@{new_commit[:12]}.",
        (
            f"Delta indexer: reparsed={stats.get('files_reparsed', len(entries))}, "
            f"reused={stats.get('files_reused', 0)}, deleted={stats.get('files_deleted', 0)}."
        ),
    ]
    if dirty_tree:
        logs.append(
            "Host working tree has uncommitted changes (untouched; synced committed HEAD only)."
        )

    return {
        "binding": binding,
        "repository": {
            "source": "local",
            "binding_mode": "local_git_bound",
            "binding_id": binding["binding_id"],
            "project_id": project_id,
            "owner": "local",
            "repo": display_path,
            "branch": default_branch,
            "default_branch": default_branch,
            "private": True,
            "html_url": None,
            "display_name": str(payload.get("display_name") or display_path),
            "archive_id": f"ws-{ws.workspace_id}",
            "archive_sha256": hashlib.sha256(new_commit.encode("utf-8")).hexdigest(),
            "source_ref": default_branch,
            "root_prefix": "",
            "workspace_id": ws.workspace_id,
            "base_commit": new_commit,
            "dirty_tree_detected": dirty_tree,
        },
        "files": [
            {
                "path": item["path"],
                "language": item["language"],
                "bytes": item["bytes"],
                "estimated_lines": item["estimated_lines"],
            }
            for item in entries
        ],
        "stats": {
            "total_files": len(entries),
            "estimated_total_lines": total_lines,
            "selected_subdirectory": str(payload.get("subdirectory") or "/"),
            "truncated": len(all_entries) > max_files,
            "skipped_large_files": 0,
            "skipped_unsafe_entries": 0,
            "skipped_directory_entries": 0,
            "skipped_unreadable_entries": 0,
            "entry_limit_reached": False,
            "byte_limit_reached": False,
            "total_entries": len(all_entries),
            "total_uncompressed_bytes": total_bytes,
        },
        "index_stats": stats,
        "aim": aim,
        "logs": logs,
    }


def sync_workspace_mirror_by_id_sync(
    workspace_id: str,
    payload: dict[str, Any],
    *,
    settings: Any,
) -> dict[str, Any]:
    """Incrementally sync an existing bound workspace from its bare mirror."""
    _require_binding_feature_enabled(settings)
    try:
        ws = MissionWorkspace.open(workspace_id, settings=settings)
    except WorkspaceError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    project_id = str(
        payload.get("project_id")
        or ws.metadata.get("project_id")
        or ws.metadata.get("display_name")
        or workspace_id
    )
    binding = storage_sprints.fetch_project_repo_binding(settings, project_id)
    mirror_rel = str(
        payload.get("mirror_rel_path")
        or (binding.get("mirror_rel_path") if isinstance(binding, dict) else "")
        or ws.metadata.get("mirror_rel_path")
        or ""
    ).strip()
    if not mirror_rel:
        raise HTTPException(status_code=400, detail="Workspace has no bound mirror_rel_path.")
    merged_payload = {
        **payload,
        "project_id": project_id,
        "workspace_id": workspace_id,
        "mirror_rel_path": mirror_rel,
        "default_branch": payload.get("default_branch")
        or (binding.get("default_branch") if isinstance(binding, dict) else "main"),
    }
    return bind_or_sync_local_mirror_sync(merged_payload, settings=settings)


async def push_verified_mission_branch(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    branch_name: str | None = None,
    force_update: bool = False,
    actor_id: str = "operator",
    host_pushed: bool = False,
) -> dict[str, Any]:
    """Verify completion gates and prepare ``factory/<slug>`` in the bound local mirror.

    When ``host_pushed`` is False (default), records a non-current accepted version and emits
    ``MIRROR_BRANCH_PREPARED`` so ``LOCAL_GIT_BRANCH_PUSHED`` and ``promote_current=True`` are
    only recorded after the host-side ``git push`` is confirmed via
    :func:`confirm_host_git_branch_push`.
    """
    _require_binding_feature_enabled(settings)
    raw_meta = getattr(mission, "metadata", None)
    metadata = dict(raw_meta) if isinstance(raw_meta, dict) else {}
    _assert_mission_verified_for_push(mission, metadata)

    mission_id = str(getattr(mission, "mission_id", "") or "")
    project_id = str(getattr(mission, "project_id", "") or resolve_project_id(metadata, mission_id=mission_id))
    binding = await asyncio.to_thread(
        storage_sprints.fetch_project_repo_binding, settings, project_id
    )
    if not isinstance(binding, dict):
        raise HTTPException(
            status_code=404,
            detail=f"Project {project_id!r} has no bound local Git repository.",
        )

    ws = await asyncio.to_thread(workspace_from_mission_metadata, metadata, settings=settings)
    if ws is None:
        raise HTTPException(
            status_code=409,
            detail=f"Mission {mission_id!r} has no Git-backed workspace to push.",
        )

    try:
        target_branch = _derive_factory_branch_slug(mission_id, branch_name)
        mirror_dir = await asyncio.to_thread(
            resolve_mirror_git_dir, str(binding["mirror_rel_path"]), settings=settings
        )
        push_res = await asyncio.to_thread(
            push_verified_commit_to_mirror,
            ws,
            mirror_git_dir=mirror_dir,
            branch_name=target_branch,
            force_update=force_update,
        )
    except WorkspaceSecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except WorkspaceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    pushed_commit = str(push_res["pushed_commit"])
    is_confirmed_host_push = bool(host_pushed)
    event_type = "LOCAL_GIT_BRANCH_PUSHED" if is_confirmed_host_push else "MIRROR_BRANCH_PREPARED"
    version_rec = await asyncio.to_thread(
        storage_projects.record_accepted_version,
        settings,
        project_id=project_id,
        mission_id=mission_id,
        workspace_id=ws.workspace_id,
        git_commit=pushed_commit,
        sow_digest=str(metadata.get("approved_sow_digest") or "") or None,
        promote_current=is_confirmed_host_push,
        accepted_by=actor_id,
        metadata={
            "pushed_local_branch": target_branch,
            "binding_id": binding["binding_id"],
            "host_pushed": is_confirmed_host_push,
            "mirror_prepared": True,
        },
    )
    if app is not None:
        await record_audit_event(
            app,
            mission_id=mission_id,
            mission=mission,
            agent_id="AGENT-07-VC",
            service_name="orchestrator",
            event_type=event_type,
            object_type="local_git_branch",
            object_id=target_branch,
            payload_summary={
                "project_id": project_id,
                "binding_id": binding["binding_id"],
                "branch_name": target_branch,
                "pushed_commit": pushed_commit,
                "version_id": version_rec["version_id"],
                "host_pushed": is_confirmed_host_push,
            },
        )
    base_branch = str(binding.get("default_branch") or "main")
    return {
        "mission_id": mission_id,
        "project_id": project_id,
        "binding_id": binding["binding_id"],
        "mirror_rel_path": binding["mirror_rel_path"],
        "branch_name": target_branch,
        "base_branch": base_branch,
        "pushed_commit": pushed_commit,
        "version_id": version_rec["version_id"],
        "host_pushed": is_confirmed_host_push,
        "mirror_prepared": True,
        "audit_event_type": event_type,
        "pushed_at": datetime.now(UTC).isoformat(),
        "review_commands": [
            f"git diff {base_branch}...{target_branch}",
            f"git switch {base_branch}",
            f"git merge --ff-only {target_branch}",
        ],
    }


async def confirm_host_git_branch_push(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    branch_name: str,
    pushed_commit: str,
    binding_id: str,
    host_pushed: bool,
    version_id: str | None = None,
    failure_reason: str | None = None,
    actor_id: str = "operator",
) -> dict[str, Any]:
    """Promote accepted version and emit ``LOCAL_GIT_BRANCH_PUSHED`` after host push outcome."""
    _require_binding_feature_enabled(settings)
    raw_meta = getattr(mission, "metadata", None)
    metadata = dict(raw_meta) if isinstance(raw_meta, dict) else {}
    mission_id = str(getattr(mission, "mission_id", "") or "")
    project_id = str(
        getattr(mission, "project_id", "") or resolve_project_id(metadata, mission_id=mission_id)
    )
    try:
        safe_branch = validate_factory_push_branch(branch_name)
    except WorkspaceSecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    clean_commit = str(pushed_commit or "").strip()
    if not clean_commit:
        raise HTTPException(status_code=400, detail="pushed_commit is required.")

    if not host_pushed:
        safe_reason = str(failure_reason or "host git push failed").strip()[:300]
        LOGGER.warning(
            "host git branch push failed mission=%s project=%s branch=%s reason=%s",
            mission_id,
            project_id,
            safe_branch,
            safe_reason,
        )
        if app is not None:
            await record_audit_event(
                app,
                mission_id=mission_id,
                mission=mission,
                agent_id="AGENT-07-VC",
                service_name="orchestrator",
                event_type="LOCAL_GIT_BRANCH_PUSHED",
                status="FAILED",
                object_type="local_git_branch",
                object_id=safe_branch,
                payload_summary={
                    "project_id": project_id,
                    "binding_id": binding_id,
                    "branch_name": safe_branch,
                    "pushed_commit": clean_commit,
                    "prepared_version_id": version_id,
                    "host_pushed": False,
                    "failure_reason": safe_reason,
                },
            )
        return {
            "confirmed": False,
            "host_pushed": False,
            "mission_id": mission_id,
            "project_id": project_id,
            "binding_id": binding_id,
            "branch_name": safe_branch,
            "pushed_commit": clean_commit,
            "audit_event_type": "LOCAL_GIT_BRANCH_PUSHED",
            "audit_status": "FAILED",
            "failure_reason": safe_reason,
        }

    ws_id: str | None = None
    ws_meta = metadata.get("workspace")
    if isinstance(ws_meta, dict) and ws_meta.get("workspace_id"):
        ws_id = str(ws_meta["workspace_id"])
    version_rec = await asyncio.to_thread(
        storage_projects.record_accepted_version,
        settings,
        project_id=project_id,
        mission_id=mission_id,
        workspace_id=ws_id,
        git_commit=clean_commit,
        sow_digest=str(metadata.get("approved_sow_digest") or "") or None,
        promote_current=True,
        accepted_by=actor_id,
        metadata={
            "pushed_local_branch": safe_branch,
            "binding_id": binding_id,
            "host_pushed": True,
            **({"prepared_version_id": version_id} if version_id else {}),
        },
    )
    if app is not None:
        await record_audit_event(
            app,
            mission_id=mission_id,
            mission=mission,
            agent_id="AGENT-07-VC",
            service_name="orchestrator",
            event_type="LOCAL_GIT_BRANCH_PUSHED",
            status="SUCCESS",
            object_type="local_git_branch",
            object_id=safe_branch,
            payload_summary={
                "project_id": project_id,
                "binding_id": binding_id,
                "branch_name": safe_branch,
                "pushed_commit": clean_commit,
                "version_id": version_rec["version_id"],
                "host_pushed": True,
            },
        )
    return {
        "confirmed": True,
        "host_pushed": True,
        "mission_id": mission_id,
        "project_id": project_id,
        "binding_id": binding_id,
        "branch_name": safe_branch,
        "pushed_commit": clean_commit,
        "version_id": version_rec["version_id"],
        "audit_event_type": "LOCAL_GIT_BRANCH_PUSHED",
        "audit_status": "SUCCESS",
    }
