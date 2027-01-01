"""Mission workspace binding, resume/fork, generated-output sync, and version restore."""

from __future__ import annotations

import logging
import os
import re
import uuid
from pathlib import Path
from typing import Any

from .workspace_git import (
    MAX_WORKSPACE_ENTRIES,
    WorkspaceError,
    WorkspaceSecurityError,
    _ensure_contained_path,
    _has_configured_workspace_root,
    validate_workspace_rel_path,
)

LOGGER = logging.getLogger(__name__)

_SYNTHETIC_GENERATED_RE = re.compile(
    r"^generated\.(?:typescript|javascript|python|csharp|haskell|ocaml|kotlin|scala|"
    r"matlab|julia|mathematica|ruby|rust|java|php|cpp|zig|txt)$",
    re.IGNORECASE,
)

_MIGRATION_PATH_RE = re.compile(
    r"(^|/)(migrations?|db/migrate|alembic|flyway)/|\.sql$",
    re.IGNORECASE,
)


def _ws() -> Any:
    """Resolve the public ``orchestrator.workspace`` module so monkeypatches apply."""
    from . import workspace as mod

    return mod


def fork_workspace_from_head(
    cls: type[Any],
    source_workspace_id: str,
    *,
    workspace_id: str | None = None,
    root: Path | None = None,
    display_name: str | None = None,
    settings: Any = None,
) -> Any:
    """Fork a prior workspace's current HEAD files into a fresh baseline workspace.

    Keeps the original mission's workspace untouched for audit history while
    committing all existing HEAD files as the new workspace's ``baseline`` so
    ``branch(new_mission_id)`` preserves prior progress instead of checking out
    an empty greenfield ``baseline``.
    """
    source_ws = cls.open(source_workspace_id, root=root, settings=settings)
    source_head = source_ws.current_head()
    files_map: dict[str, bytes] = {}
    for entry in source_ws.list_files():
        rel = str(entry.get("path") or "").strip().replace("\\", "/")
        if (
            not rel
            or rel.startswith(".thefactory")
            or "/__pycache__/" in f"/{rel}/"
            or rel.endswith(".pyc")
        ):
            continue
        target = _ensure_contained_path(source_ws.workspace_dir, rel)
        if target.exists() and target.is_file():
            files_map[rel] = target.read_bytes()
    if not files_map:
        raise WorkspaceError(
            f"Workspace {source_workspace_id!r} has no files to resume from."
        )
    label = str(
        display_name or source_ws.metadata.get("display_name") or source_workspace_id
    )
    from .workspace_git_worktree import fork_workspace_with_history, has_bound_history

    if has_bound_history(source_ws):
        forked = fork_workspace_with_history(
            cls,
            source_ws,
            overlay_files=files_map,
            workspace_id=workspace_id,
            root=root or source_ws.root,
            display_name=label,
        )
    else:
        forked = cls.create_from_files(
            files_map,
            workspace_id=workspace_id,
            root=root or source_ws.root,
            display_name=label,
            source_ref=f"resume:{source_ws.workspace_id}@{source_head[:12]}",
            settings=settings,
        )
    forked.metadata["forked_from_workspace_id"] = source_ws.workspace_id
    forked.metadata["forked_from_commit"] = source_head
    cls._write_meta_file(forked.workspace_dir, forked.metadata)
    return forked


def restore_version_to_new_workspace(
    cls: type[Any],
    source_ws: Any,
    *,
    target_commit: str,
    new_workspace_id: str | None = None,
    root: Path | None = None,
    display_name: str | None = None,
    settings: Any = None,
) -> Any:
    """Restore *target_commit* from *source_ws* into a brand-new disposable workspace."""
    commit_ref = str(target_commit or "").strip()
    if (
        not commit_ref
        or commit_ref.startswith("-")
        or not re.fullmatch(r"[A-Za-z0-9._/-]{1,120}", commit_ref)
    ):
        raise WorkspaceSecurityError(f"Unsafe target_commit ref: {target_commit!r}")
    archive_proc = _ws()._run_git(
        source_ws.workspace_dir,
        ["archive", "--format=zip", commit_ref],
        text=False,
    )
    target_ws_id = (
        new_workspace_id
        or f"restore-{source_ws.workspace_id[:32]}-{uuid.uuid4().hex[:8]}"
    )
    restored = cls.create_from_zip(
        bytes(archive_proc.stdout),
        workspace_id=target_ws_id,
        root=root or source_ws.root,
        display_name=display_name or f"{source_ws.workspace_id}@{commit_ref[:12]}",
        source_ref=commit_ref,
        strip_common_prefix=False,
        settings=settings,
    )
    restored.metadata["restored_from_workspace_id"] = source_ws.workspace_id
    restored.metadata["restored_from_commit"] = commit_ref
    cls._write_meta_file(restored.workspace_dir, restored.metadata)
    return restored


def workspace_from_mission_metadata(
    metadata: dict[str, Any] | None,
    *,
    settings: Any = None,
) -> Any | None:
    """Open the MissionWorkspace referenced in mission metadata if it exists on disk."""
    if not isinstance(metadata, dict):
        return None
    ws_info = metadata.get("workspace")
    ws_id = ""
    if isinstance(ws_info, dict):
        ws_id = str(ws_info.get("workspace_id") or "").strip()
    if not ws_id:
        repo_import = metadata.get("repo_import")
        if isinstance(repo_import, dict):
            ws_id = str(repo_import.get("workspace_id") or "").strip()
    if not ws_id:
        return None
    try:
        return _ws().MissionWorkspace.open(ws_id, settings=settings)
    except WorkspaceError:
        return None


def resolve_prior_mission_workspace_id(
    prior_mission_id: str,
    *,
    metadata: dict[str, Any] | None = None,
    settings: Any = None,
) -> str | None:
    """Return a prior mission's workspace_id only when it exists and contains files."""
    candidates: list[str] = []
    if isinstance(metadata, dict):
        ws_meta = metadata.get("workspace")
        if isinstance(ws_meta, dict):
            explicit = str(ws_meta.get("workspace_id") or "").strip()
            if explicit:
                candidates.append(explicit)
    safe_prior = re.sub(
        r"[^A-Za-z0-9._-]+", "-", str(prior_mission_id or "").strip()
    ).strip("-")
    if safe_prior:
        derived = f"ws-{safe_prior}"[:120]
        if derived not in candidates:
            candidates.append(derived)
    ws_cls = _ws().MissionWorkspace
    for candidate in candidates:
        try:
            ws = ws_cls.open(candidate, settings=settings)
        except WorkspaceError:
            continue
        if len(ws.list_files()) > 0:
            return str(ws.workspace_id)
    return None


def _should_fork_existing_workspace(
    ws: Any,
    default_ws_id: str | None,
    mission_id: str,
    metadata: dict[str, Any],
) -> bool:
    if not default_ws_id or ws.workspace_id == default_ws_id:
        return False
    different_mission = ws.metadata.get("mission_id") not in {None, "", mission_id}
    continued_dirty = (
        bool(str(metadata.get("continued_from_mission_id") or "").strip())
        and ws.current_head() != ws.base_commit
    )
    return (different_mission or continued_dirty) and len(ws.list_files()) > 0


def _try_open_or_recover_workspace(
    ws_mod: Any,
    mission_id: str,
    default_ws_id: str | None,
    metadata: dict[str, Any],
    settings: Any,
) -> Any | None:
    ws_cls = ws_mod.MissionWorkspace
    if default_ws_id:
        try:
            return ws_cls.open(default_ws_id, settings=settings)
        except WorkspaceError:
            pass
    prior_mission_id = str(metadata.get("continued_from_mission_id") or "").strip()
    if prior_mission_id:
        prior_ws_id = ws_mod.resolve_prior_mission_workspace_id(
            prior_mission_id,
            settings=settings,
        )
        if prior_ws_id:
            ws = ws_cls.fork_from_head(
                prior_ws_id,
                workspace_id=default_ws_id,
                display_name=str(metadata.get("project_name") or mission_id),
                settings=settings,
            )
            metadata["recovered_prior_workspace"] = {
                "source_workspace_id": prior_ws_id,
                "workspace_id": ws.workspace_id,
                "file_count": len(ws.list_files()),
            }
            return ws
    raw_source = metadata.get("source_code")
    if isinstance(raw_source, str) and raw_source.strip():
        from .file_tree import parse_file_tree

        parsed = parse_file_tree(raw_source, max_files=MAX_WORKSPACE_ENTRIES)
        if parsed:
            files_map: dict[str, str | bytes] = {}
            for entry in parsed:
                raw_path = entry.get("path", "")
                try:
                    clean = validate_workspace_rel_path(raw_path)
                except WorkspaceSecurityError as exc:
                    LOGGER.warning(
                        "skipping unsafe source_code path %r for mission %s: %s",
                        raw_path,
                        mission_id,
                        exc,
                    )
                    continue
                files_map[clean] = entry.get("content", "")
            if files_map:
                return ws_cls.create_from_files(
                    files_map,
                    workspace_id=default_ws_id,
                    display_name=str(metadata.get("project_name") or mission_id),
                    settings=settings,
                )
    return None


def _may_use_bound_code(project_id: str, metadata: dict[str, Any], settings: Any) -> bool:
    """Only the tenant that bound the repository may start a mission from its code."""
    from . import storage_sprints

    binding = storage_sprints.fetch_project_repo_binding(settings, project_id)
    if not isinstance(binding, dict):
        return False
    owner = str(binding.get("tenant_id") or "").strip()
    if owner and owner != str(metadata.get("tenant_id") or "").strip():
        LOGGER.warning("mission may not use the code bound to project %s", project_id)
        return False
    return True


def _open_bound_project_workspace(
    ws_cls: Any,
    mission_id: str,
    workspace_id: str | None,
    metadata: dict[str, Any],
    settings: Any,
) -> Any | None:
    """Start from the project's bound repository when the mission brought no code of its own."""
    project_id = str(metadata.get("project_id") or "").strip()
    if not project_id or workspace_id is None:
        return None
    from .workspace_git_worktree import hub_branch_exists, resolve_project_hub_paths

    hub_dir, _ = resolve_project_hub_paths(project_id, settings=settings)
    if not (hub_dir / "HEAD").is_file() or not hub_branch_exists(hub_dir, "baseline"):
        return None
    if not _may_use_bound_code(project_id, metadata, settings):
        return None
    return ws_cls.create_worktree_from_hub(
        project_id=project_id,
        hub_dir=hub_dir,
        base_commit="refs/heads/baseline",
        mission_id=mission_id,
        workspace_id=workspace_id,
        display_name=str(metadata.get("project_name") or project_id),
        settings=settings,
    )


def bind_mission_workspace(
    mission_id: str,
    metadata: dict[str, Any],
    *,
    settings: Any = None,
) -> Any | None:
    """Attach an imported workspace or materialize one from source_code, on a mission branch."""
    if not _has_configured_workspace_root(settings):
        return None

    ws_mod = _ws()
    ws_cls = ws_mod.MissionWorkspace
    safe_mission = re.sub(
        r"[^A-Za-z0-9._-]+", "-", str(mission_id or "").strip()
    ).strip("-")
    default_ws_id = f"ws-{safe_mission}"[:120] if safe_mission else None
    ws = ws_mod.workspace_from_mission_metadata(metadata, settings=settings)
    if ws is not None and _should_fork_existing_workspace(ws, default_ws_id, mission_id, metadata):
        source_ws_id = ws.workspace_id
        ws = ws_cls.fork_from_head(
            source_ws_id,
            workspace_id=default_ws_id,
            display_name=str(
                metadata.get("project_name")
                or ws.metadata.get("display_name")
                or mission_id
            ),
            settings=settings,
        )
        metadata["recovered_prior_workspace"] = {
            "source_workspace_id": source_ws_id,
            "workspace_id": ws.workspace_id,
            "file_count": len(ws.list_files()),
        }

    if ws is None:
        ws = _try_open_or_recover_workspace(ws_mod, mission_id, default_ws_id, metadata, settings)

    if ws is None:
        ws = _open_bound_project_workspace(ws_cls, mission_id, default_ws_id, metadata, settings)

    if ws is None:
        return None

    branch_name = ws.branch(mission_id)
    existing_meta = metadata.get("workspace")
    ws_meta = dict(existing_meta) if isinstance(existing_meta, dict) else {}
    ws_meta.update(
        {
            "workspace_id": ws.workspace_id,
            "base_commit": ws.base_commit,
            "head_commit": ws.current_head(),
            "branch": branch_name,
        }
    )
    metadata["workspace"] = ws_meta
    return ws


def ensure_mission_workspace(
    mission_id: str,
    metadata: dict[str, Any],
    *,
    settings: Any = None,
) -> Any | None:
    """Bind the mission's workspace, creating an empty one for a greenfield build.

    Sliced execution needs somewhere to commit each slice and read the earlier
    ones from. ``bind_mission_workspace`` only materialises imported source, so
    a greenfield mission sliced with no workspace at all: only the last slice's
    files survived, later slices guessed earlier interfaces, and every slice
    recorded ``files_changed: 0`` (Dungeon Chomp, 2026-11-30).

    Returns ``None`` only when no workspace root is configured.
    """
    ws_mod = _ws()
    ws = ws_mod.bind_mission_workspace(mission_id, metadata, settings=settings)
    if ws is not None or not _has_configured_workspace_root(settings):
        return ws
    safe_mission = re.sub(
        r"[^A-Za-z0-9._-]+", "-", str(mission_id or "").strip()
    ).strip("-")
    ws_mod.MissionWorkspace.create_from_files(
        {},
        workspace_id=f"ws-{safe_mission}"[:120] if safe_mission else None,
        display_name=str(metadata.get("project_name") or mission_id),
        settings=settings,
    )
    # Re-bind so the branch and workspace metadata are recorded the usual way.
    return ws_mod.bind_mission_workspace(mission_id, metadata, settings=settings)


def _is_synthetic_generated_placeholder(rel_path: str) -> bool:
    """Return True ONLY for non-extension fallback placeholder names like ``generated.typescript``.

    Never matches real source/config extensions such as ``generated.go``, ``generated.ts``,
    ``generated.js``, ``generated.py``, or ``generated.json``.
    """
    norm = str(rel_path or "").strip().replace("\\", "/").lstrip("./")
    return bool(norm) and "/" not in norm and bool(_SYNTHETIC_GENERATED_RE.match(norm))


def _baseline_file_set(ws: Any) -> set[str]:
    """Return all relative file paths present in the workspace ``baseline`` commit."""
    proc = _ws()._run_git(
        ws.workspace_dir, ["ls-tree", "-r", "--name-only", "baseline"], check=False
    )
    if proc.returncode != 0:
        return set()
    return {
        line.strip().replace("\\", "/").lstrip("./")
        for line in str(proc.stdout or "").splitlines()
        if line.strip()
    }


def _maybe_create_workspace_for_output(
    ws_mod: Any,
    mission_id: str,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    settings: Any,
) -> Any | None:
    if not _has_configured_workspace_root(settings):
        return None
    from .file_tree import parse_file_tree

    raw_code = str(
        generated_output.get("generated_code") or generated_output.get("code") or ""
    )
    raw_files = generated_output.get("files")
    if not isinstance(raw_files, list) and not parse_file_tree(
        raw_code, max_files=MAX_WORKSPACE_ENTRIES
    ):
        return None
    safe_mission = re.sub(
        r"[^A-Za-z0-9._-]+", "-", str(mission_id or "").strip()
    ).strip("-")
    ws_id = f"ws-{safe_mission}"[:120] if safe_mission else None
    ws = ws_mod.MissionWorkspace.create_from_files(
        {},
        workspace_id=ws_id,
        display_name=str(metadata.get("project_name") or mission_id),
        settings=settings,
    )
    ws.branch(mission_id)
    return ws


def _extract_structured_output_files(
    raw_files: Any, *, keep_empty: bool = False
) -> dict[str, str | bytes]:
    files_to_write: dict[str, str | bytes] = {}
    if not isinstance(raw_files, list):
        return files_to_write
    for item in raw_files[:MAX_WORKSPACE_ENTRIES]:
        if not isinstance(item, dict):
            continue
        raw_path = str(item.get("path") or item.get("filename") or "").strip()
        raw_content = item.get("content") or item.get("code") or item.get("generated_code")
        if keep_empty and not raw_content and item.get("content") == "":
            raw_content = ""
        if not raw_path or raw_content is None:
            continue
        try:
            clean = validate_workspace_rel_path(raw_path)
        except WorkspaceSecurityError as exc:
            LOGGER.warning("skipping unsafe structured output path %r: %s", raw_path, exc)
            continue
        files_to_write[clean] = str(raw_content)
    return files_to_write


def _extract_bundle_code_files(
    generated_output: dict[str, Any],
    raw_code: str,
    baseline_files: set[str],
    tracked_placeholders: set[str],
) -> dict[str, str | bytes]:
    from .file_tree import parse_file_tree

    files_to_write: dict[str, str | bytes] = {}
    parsed = parse_file_tree(raw_code, max_files=MAX_WORKSPACE_ENTRIES)
    if parsed:
        for item in parsed:
            raw_path = item.get("path", "")
            try:
                clean = validate_workspace_rel_path(raw_path)
            except WorkspaceSecurityError as exc:
                LOGGER.warning("skipping unsafe bundle path %r: %s", raw_path, exc)
                continue
            files_to_write[clean] = str(item.get("content") or "")
        return files_to_write
    fallback_name = str(generated_output.get("filename") or "").strip()
    if fallback_name:
        try:
            clean = validate_workspace_rel_path(fallback_name)
            files_to_write[clean] = raw_code
            if _is_synthetic_generated_placeholder(clean) and clean not in baseline_files:
                tracked_placeholders.add(clean)
        except WorkspaceSecurityError as exc:
            LOGGER.warning("skipping unsafe fallback output filename %r: %s", fallback_name, exc)
    return files_to_write


def _collect_output_files_to_write(
    generated_output: dict[str, Any],
    baseline_files: set[str],
    tracked_placeholders: set[str],
) -> dict[str, str | bytes]:
    files_to_write = _extract_structured_output_files(generated_output.get("files"))
    raw_code = str(generated_output.get("generated_code") or generated_output.get("code") or "")
    if not files_to_write and raw_code.strip():
        files_to_write = _extract_bundle_code_files(
            generated_output, raw_code, baseline_files, tracked_placeholders
        )
    if len(files_to_write) > 1 and any(
        not _is_synthetic_generated_placeholder(p) for p in files_to_write
    ):
        files_to_write = {
            p: c
            for p, c in files_to_write.items()
            if p in baseline_files or not _is_synthetic_generated_placeholder(p)
        }
    return files_to_write


def _purge_stale_placeholders(
    ws_mod: Any,
    ws: Any,
    baseline_files: set[str],
    tracked_placeholders: set[str],
) -> None:
    stale_placeholders: list[str] = []
    try:
        for entry in os.listdir(ws.workspace_dir):
            if entry in baseline_files:
                continue
            if (
                _is_synthetic_generated_placeholder(entry)
                or entry in tracked_placeholders
            ):
                candidate = ws.workspace_dir / entry
                if candidate.is_file():
                    candidate.unlink()
                    stale_placeholders.append(entry)
                    tracked_placeholders.discard(entry)
    except OSError:
        stale_placeholders = []
    if stale_placeholders:
        ws_mod._run_git(
            ws.workspace_dir,
            ["rm", "-f", "--ignore-unmatch", "--", *stale_placeholders],
            check=False,
        )


def sync_generated_output_to_workspace(
    mission_id: str,
    metadata: dict[str, Any],
    generated_output: dict[str, Any] | None,
    *,
    commit_message: str | None = None,
    settings: Any = None,
    exact_files: bool = False,
    removed_paths: list[str] | None = None,
) -> Any | None:
    """Write specialist generated/repaired files into the mission workspace and commit.

    ``exact_files`` also writes files whose ``content`` is deliberately empty, and
    ``removed_paths`` are deleted in the same commit.
    """
    if not isinstance(generated_output, dict):
        return None
    ws_mod = _ws()
    ws = ws_mod.bind_mission_workspace(mission_id, metadata, settings=settings)
    if ws is None:
        ws = _maybe_create_workspace_for_output(
            ws_mod, mission_id, metadata, generated_output, settings
        )
        if ws is None:
            return None

    baseline_files = _baseline_file_set(ws)
    tracked_placeholders = {
        str(p).strip().replace("\\", "/").lstrip("./")
        for p in (metadata.get("synthetic_placeholder_files") or [])
        if str(p).strip()
    }
    files_to_write = _collect_output_files_to_write(
        generated_output, baseline_files, tracked_placeholders
    )
    if exact_files:
        files_to_write.update(
            _extract_structured_output_files(generated_output.get("files"), keep_empty=True)
        )
    if not files_to_write:
        return ws
    if removed_paths:
        # Staged here and committed with the write below.
        clean_removed = [validate_workspace_rel_path(p) for p in removed_paths]
        ws_mod._run_git(
            ws.workspace_dir, ["rm", "-f", "--ignore-unmatch", "--", *clean_removed]
        )

    # Purge ONLY non-baseline root-level synthetic placeholders (e.g. ``generated.typescript``)
    # that were created by theFactory — NEVER delete imported customer baseline files.
    if any(not _is_synthetic_generated_placeholder(p) for p in files_to_write):
        _purge_stale_placeholders(ws_mod, ws, baseline_files, tracked_placeholders)

    if tracked_placeholders:
        metadata["synthetic_placeholder_files"] = sorted(tracked_placeholders)
    elif "synthetic_placeholder_files" in metadata:
        metadata["synthetic_placeholder_files"] = []

    head_sha = ws.write_files(
        files_to_write,
        message=commit_message or f"mission {mission_id}: specialist codegen",
    )
    existing_meta = metadata.get("workspace")
    ws_meta = dict(existing_meta) if isinstance(existing_meta, dict) else {}
    ws_meta.update(
        {
            "workspace_id": ws.workspace_id,
            "base_commit": ws.base_commit,
            "head_commit": head_sha,
            "branch": ws.branch_name,
            "modified_files": ws.modified_files("baseline"),
        }
    )
    metadata["workspace"] = ws_meta
    return ws


def build_version_restore_plan(
    *,
    version_record: dict[str, Any],
    workspace_files: list[str] | None = None,
    migration_files: list[str] | None = None,
    tested_recovery_migrations: list[str] | set[str] | None = None,
    external_effects: list[dict[str, Any] | str] | None = None,
) -> dict[str, Any]:
    """Return separate code, data, and external-effects plans for restoring *version_record*."""
    target_commit = str(
        version_record.get("git_commit") or version_record.get("version_id") or ""
    )
    code_plan = {
        "reversible": bool(target_commit),
        "target_commit": target_commit,
        "workspace_mode": "new_disposable_workspace",
        "preserves_current_pointer": True,
        "note": (
            "Restores target revision files into a new disposable workspace "
            "without altering the current accepted pointer."
        ),
    }

    explicit_migrations = [
        str(p).replace("\\", "/") for p in (migration_files or []) if str(p or "").strip()
    ]
    discovered_migrations = [
        str(p).replace("\\", "/")
        for p in (workspace_files or [])
        if str(p or "").strip()
        and _MIGRATION_PATH_RE.search(str(p).replace("\\", "/"))
    ]
    all_migrations = sorted(set(explicit_migrations + discovered_migrations))
    tested_set = {
        str(p).replace("\\", "/")
        for p in (tested_recovery_migrations or [])
        if str(p or "").strip()
    }
    untested_migrations = [m for m in all_migrations if m not in tested_set]

    if untested_migrations:
        data_plan: dict[str, Any] = {
            "reversible": False,
            "migration_files": all_migrations,
            "untested_recovery_files": untested_migrations,
            "reason": "Schema change without tested recovery is not reversible.",
        }
    elif all_migrations:
        data_plan = {
            "reversible": True,
            "migration_files": all_migrations,
            "untested_recovery_files": [],
            "reason": "All detected schema migrations have tested recovery procedures.",
        }
    else:
        data_plan = {
            "reversible": True,
            "migration_files": [],
            "untested_recovery_files": [],
            "reason": "No schema migrations detected.",
        }

    effects_list = list(external_effects or [])
    external_effects_plan = {
        "reversible": len(effects_list) == 0,
        "effects": effects_list,
        "note": (
            "External side effects require manual verification or compensating action."
            if effects_list
            else "No external side effects recorded."
        ),
    }

    return {
        "code_plan": code_plan,
        "data_plan": data_plan,
        "external_effects_plan": external_effects_plan,
    }
