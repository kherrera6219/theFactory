"""Erase one mission's files for a GDPR request: deliveries, artifacts and Git workspaces."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

from .settings import Settings
from .workspace_git import _read_meta_file, _rmtree_force

LOGGER = logging.getLogger(__name__)


def _erase_local_path_if_contained(root: Path, target: Path) -> bool:
    root_real = os.path.realpath(str(root))
    target_abs = os.path.abspath(str(target))
    if not target_abs.startswith(os.path.abspath(str(root)) + os.sep):
        raise ValueError("refusing to erase path outside allowed root")
    if target.is_symlink():
        target.unlink()
        return True
    target_real = os.path.realpath(str(target))
    if not target_real.startswith(root_real + os.sep):
        raise ValueError("refusing to erase path resolving outside allowed root")
    if target.is_dir():
        # Git marks its object files read-only, which plain rmtree cannot delete on Windows.
        _rmtree_force(target)
        return True
    if target.is_file():
        target.unlink()
        return True
    return False


def _sidecar_has_legal_hold(meta_path: Path) -> bool:
    if not meta_path.is_file():
        return False
    try:
        loaded = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(loaded, dict) and loaded.get("legal_hold") is True


def _erase_single_artifact_entry(fpath: Path) -> tuple[bool, int]:
    """Delete one non-held artifact or sidecar file; return ``(removed, held)``."""
    if fpath.name.endswith(".meta.json"):
        if _sidecar_has_legal_hold(fpath):
            return False, 0
        fpath.unlink()
        return True, 0
    if _sidecar_has_legal_hold(Path(f"{fpath}.meta.json")):
        return False, 1
    fpath.unlink()
    return True, 0


def _validate_contained_path(root: Path, target: Path) -> bool:
    """Validate realpath containment; return True if symlink was unlinked directly."""
    root_real = os.path.realpath(str(root))
    target_abs = os.path.abspath(str(target))
    if not target_abs.startswith(os.path.abspath(str(root)) + os.sep):
        raise ValueError("refusing to erase path outside allowed root")
    if target.is_symlink():
        target.unlink()
        return True
    if not target.exists():
        return False
    target_real = os.path.realpath(str(target))
    if not target_real.startswith(root_real + os.sep):
        raise ValueError("refusing to erase path resolving outside allowed root")
    return False


def _erase_local_artifact_dir_respecting_legal_hold(root: Path, target: Path) -> tuple[bool, int]:
    if _validate_contained_path(root, target):
        return True, 0
    if not target.exists():
        return False, 0
    if target.is_file():
        return _erase_single_artifact_entry(target)
    removed_any = False
    held = 0
    for dirpath, _dirnames, filenames in os.walk(target, topdown=False):
        cur_dir = Path(dirpath)
        for name in filenames:
            did_remove, held_inc = _erase_single_artifact_entry(cur_dir / name)
            removed_any = removed_any or did_remove
            held += held_inc
        if not any(cur_dir.iterdir()):
            cur_dir.rmdir()
    return removed_any, held


def _mission_workspace_dir_names(
    ws_root: Path, mission_id: str, workspace_ids: tuple[str, ...]
) -> list[str]:
    """Return every workspace folder that holds this mission's code.

    Folders are named ``ws-<mission>`` or by an import ID, never by the bare mission ID, so
    the folder's own metadata file is checked too. An imported or project workspace that
    records a different mission is shared, and is left alone.
    """
    safe_mission = re.sub(r"[^A-Za-z0-9._-]+", "-", mission_id).strip("-")
    names = {mission_id, f"ws-{safe_mission}"[:120]}
    linked = {str(item).strip() for item in workspace_ids if str(item or "").strip()}
    if not ws_root.is_dir():
        return sorted(names)
    for entry in ws_root.iterdir():
        if entry.is_symlink() or not entry.is_dir():
            continue
        meta = _read_meta_file(entry)
        owner = str(meta.get("mission_id") or "").strip()
        if owner == mission_id or (entry.name in linked and not owner):
            names.add(entry.name)
    return sorted(names)


def _mission_workspace_ids(metadata: Any) -> tuple[str, ...]:
    if not isinstance(metadata, dict):
        return ()
    found: list[str] = []
    for key in ("workspace", "repo_import"):
        section = metadata.get(key)
        if isinstance(section, dict) and section.get("workspace_id"):
            found.append(str(section["workspace_id"]))
    return tuple(found)


def _detach_erased_worktree(workspace_dir: Path) -> None:
    """Delete an erased worktree's branch from its project hub, which stores its commits."""
    meta = _read_meta_file(workspace_dir)
    hub_raw = str(meta.get("hub_git_dir") or "").strip()
    if not hub_raw or not Path(hub_raw).is_dir():
        return
    from .workspace_git_worktree import discard_worktree_branch

    discard_worktree_branch(Path(hub_raw), workspace_dir, str(meta.get("branch") or ""))


def _filesystem_erasure_targets(
    settings: Settings, mission_id: str, workspace_ids: tuple[str, ...] = ()
) -> list[tuple[str, Path, Path]]:
    delivery_dir = Path(getattr(settings, "delivery_dir", "output"))
    ws_root = Path(getattr(settings, "workspace_root", "workspaces"))
    prefix = str(getattr(settings, "object_storage_prefix", "missions") or "missions").strip("/")
    artifact_store_root = delivery_dir / ".artifact-store"
    artifact_store_base = artifact_store_root / prefix if prefix else artifact_store_root
    targets: list[tuple[str, Path, Path]] = [
        ("sow", delivery_dir / ".sow", delivery_dir / ".sow" / f"{mission_id}.json"),
        ("delivery", delivery_dir, delivery_dir / mission_id),
        ("blocked", delivery_dir / ".blocked", delivery_dir / ".blocked" / mission_id),
        ("local_artifact_store", artifact_store_base, artifact_store_base / mission_id),
    ]
    targets.extend(
        ("workspace", ws_root, ws_root / name)
        for name in _mission_workspace_dir_names(ws_root, mission_id, workspace_ids)
    )
    dep_cache_raw = str(
        getattr(settings, "dep_cache_root", "")
        or os.getenv("DEPENDENCY_PROVISIONER_CACHE_ROOT", "")
        or ""
    ).strip()
    if dep_cache_raw:
        dep_root = Path(dep_cache_raw)
        targets.append(("dep_cache", dep_root, dep_root / mission_id))
    rir_raw = str(
        getattr(settings, "refined_ir_store_path", "")
        or os.getenv("REFINED_IR_STORE_PATH", "")
        or ""
    ).strip()
    if rir_raw:
        rir_root = Path(rir_raw) / "missions"
        targets.append(("refined_ir", rir_root, rir_root / mission_id))
    return targets


def _erase_filesystem(
    settings: Settings, mission_id: str, workspace_ids: tuple[str, ...] = ()
) -> dict[str, Any]:
    removed: list[str] = []
    errors: list[str] = []
    legal_hold_retained = 0
    for label, root, target in _filesystem_erasure_targets(
        settings, mission_id, workspace_ids
    ):
        if not root.is_dir():
            continue
        try:
            if label == "local_artifact_store":
                did_remove, held = _erase_local_artifact_dir_respecting_legal_hold(root, target)
                legal_hold_retained += held
                if did_remove:
                    removed.append(str(target))
                continue
            if label == "workspace" and target.is_dir() and not target.is_symlink():
                _detach_erased_worktree(target)
            if _erase_local_path_if_contained(root, target):
                removed.append(str(target))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{label}:{type(exc).__name__}")
    status = "partial" if (errors or legal_hold_retained) else "erased"
    payload: dict[str, Any] = {"status": status, "removed": removed, "errors": errors}
    if legal_hold_retained:
        payload["legal_hold_retained"] = legal_hold_retained
    return payload
