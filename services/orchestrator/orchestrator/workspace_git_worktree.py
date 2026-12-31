"""Shared bare repository hubs, git worktree squads, and local mirror branch push helpers.

Provides deadlock-free two-tier Git locking (Tier 1 hub lock -> Tier 2 worktree lock),
copy-on-write `.thefactory/{index,baseline}.json` seeding across parallel Sprint worktrees,
and non-destructive verified branch pushes (`factory/<slug>`) into operator-bound bare mirrors.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .project_identity import normalize_project_id
from .workspace_archive import verify_no_escaping_symlinks
from .workspace_git import (
    _WORKSPACE_GIT_LOCK_POOL,
    DEFAULT_SUBDIRECTORY,
    WORKSPACE_INTERNAL_DIR,
    WorkspaceError,
    WorkspaceSecurityError,
    _acquire_cross_process_lock_file,
    _enforce_local_import_root,
    _ensure_contained_path,
    _mission_branch_name,
    _release_cross_process_lock_file,
    _resolve_workspace_dir,
    _rmtree_force,
    _run_git,
    _write_git_exclude,
    _write_meta_file,
    resolve_workspace_root,
    validate_workspace_id,
)

SAFE_FACTORY_PUSH_BRANCH_RE = re.compile(
    r"^factory/(?:sprint-[a-z0-9][a-z0-9._-]{0,48}/)?[a-z0-9][a-z0-9._-]{0,80}$"
)
_MIRROR_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.git$")
_SAFE_HUB_ID_RE = re.compile(r"[^A-Za-z0-9._-]+")
_PROTECTED_BRANCH_NAMES = frozenset(
    {"main", "master", "develop", "trunk", "production", "release", "head", "baseline"}
)


def validate_factory_push_branch(branch_name: str) -> str:
    """Validate that a local push target branch is strictly under ``factory/*``."""
    cleaned = str(branch_name or "").strip()
    if (
        not cleaned
        or ".." in cleaned
        or "//" in cleaned
        or "@{" in cleaned
        or cleaned.endswith((".lock", ".", "/"))
        or cleaned.lower() in _PROTECTED_BRANCH_NAMES
        or not SAFE_FACTORY_PUSH_BRANCH_RE.fullmatch(cleaned)
    ):
        raise WorkspaceSecurityError(
            f"Unsafe or non-factory push branch {branch_name!r}; expected 'factory/<slug>'."
        )
    return cleaned


def resolve_mirror_root(settings: Any = None, *, create: bool = True) -> Path:
    """Resolve `<SANDBOX_WORKSPACE_ROOT>/repo-mirrors` inside the allowed workspace mount."""
    env_sandbox = os.getenv("SANDBOX_WORKSPACE_ROOT", "").strip()
    if env_sandbox:
        base = Path(env_sandbox)
    else:
        ws_root = resolve_workspace_root(settings, create=create)
        base = ws_root.parent
    mirror_root = base / "repo-mirrors"
    if create:
        mirror_root.mkdir(parents=True, exist_ok=True)
    return mirror_root


def resolve_mirror_git_dir(mirror_rel_path: str, *, settings: Any = None) -> Path:
    """Resolve and containment-check a bare mirror directory under ``repo-mirrors``."""
    cleaned = str(mirror_rel_path or "").strip().replace("\\", "/").strip("/")
    if not _MIRROR_SEGMENT_RE.fullmatch(cleaned) or ".." in cleaned:
        raise WorkspaceSecurityError(f"Invalid mirror_rel_path: {mirror_rel_path!r}")
    mirror_root = resolve_mirror_root(settings, create=False)
    root_abs = os.path.abspath(str(mirror_root))
    cand_abs = os.path.normpath(os.path.join(root_abs, cleaned))
    if not cand_abs.startswith(root_abs + os.sep):
        raise WorkspaceSecurityError(f"Mirror path escapes repo-mirrors root: {cleaned!r}")
    enforced = _enforce_local_import_root(Path(cand_abs))
    if not enforced.is_dir() or not (enforced / "HEAD").is_file():
        raise WorkspaceError(f"Bare repository mirror not initialized: {cleaned!r}")
    return enforced


def _hub_lock_path(hub_git_dir: Path | str) -> Path:
    hub_key = "hub:" + os.path.normcase(os.path.realpath(str(hub_git_dir)))
    digest = hashlib.sha256(hub_key.encode("utf-8")).hexdigest()[:32]
    return Path(tempfile.gettempdir()) / "thefactory-git-locks" / f"hub-{digest}.lock"


@contextlib.contextmanager
def project_repo_hub_lock(hub_git_dir: Path, *, timeout_seconds: float = 30.0) -> Iterator[None]:
    """Tier-1 cross-process and thread lock for shared bare hub / mirror operations.

    Always acquire ``project_repo_hub_lock`` BEFORE per-worktree ``workspace_git_lock``
    when both are needed so nested lock acquisition is strictly ordered and deadlock-free.
    """
    hub_key = "hub:" + os.path.normcase(os.path.realpath(str(hub_git_dir)))
    lock_file = _hub_lock_path(hub_git_dir)
    with _WORKSPACE_GIT_LOCK_POOL.acquire(
        hub_key,
        timeout_seconds=timeout_seconds,
        error_cls=WorkspaceError,
        label=f"project repo hub lock for {hub_git_dir}",
    ):
        fd = _acquire_cross_process_lock_file(lock_file, hub_git_dir, timeout_seconds)
        try:
            yield
        finally:
            _release_cross_process_lock_file(fd)


def _run_bare_git(
    git_dir: Path,
    args: list[str],
    *,
    check: bool = True,
    text: bool = True,
) -> subprocess.CompletedProcess[Any]:
    return _run_git(git_dir, [f"--git-dir={git_dir}", *args], check=check, text=text)


def _configure_bare_repo_safety(git_dir: Path) -> None:
    _run_bare_git(git_dir, ["config", "core.hooksPath", "/dev/null"])
    _run_bare_git(git_dir, ["config", "gc.auto", "0"])
    _run_bare_git(git_dir, ["config", "receive.autogc", "false"])


def _safe_hub_slug(project_id: str) -> str:
    raw = str(project_id or "").strip()
    if not raw:
        raise WorkspaceSecurityError("project_id must not be empty for bare hub")
    normalized = normalize_project_id(raw)
    slug = _SAFE_HUB_ID_RE.sub("-", normalized).strip("-")
    if not slug:
        raise WorkspaceSecurityError("project_id must not be empty for bare hub")
    return slug[:96]


def resolve_project_hub_paths(
    project_id: str,
    *,
    ws_root: Path | None = None,
    settings: Any = None,
) -> tuple[Path, Path]:
    """Return ``(hub_git_dir, hub_cache_dir)`` under ``<ws_root>/.project-repos/``."""
    root = ws_root if ws_root is not None else resolve_workspace_root(settings)
    repos_root = root / ".project-repos"
    repos_root.mkdir(parents=True, exist_ok=True)
    slug = _safe_hub_slug(project_id)
    hub_dir = repos_root / f"{slug}.git"
    cache_dir = repos_root / f"{slug}.cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return hub_dir, cache_dir


def ensure_project_bare_hub(
    project_id: str,
    *,
    source_git_dir_or_ws: Path,
    base_ref: str = "HEAD",
    integration_branch: str | None = None,
    ws_root: Path | None = None,
    settings: Any = None,
) -> tuple[Path, str]:
    """Initialize or incrementally fetch a shared bare hub for *project_id*."""
    if str(base_ref or "").strip().startswith("-"):
        raise WorkspaceSecurityError(f"Unsafe base_ref: {base_ref!r}")
    src_path = _enforce_local_import_root(Path(source_git_dir_or_ws).resolve())
    hub_dir, _cache_dir = resolve_project_hub_paths(project_id, ws_root=ws_root, settings=settings)

    with project_repo_hub_lock(hub_dir):
        if not (hub_dir / "HEAD").is_file():
            hub_dir.mkdir(parents=True, exist_ok=True)
            _run_git(hub_dir, ["init", "--bare", str(hub_dir)])
            _configure_bare_repo_safety(hub_dir)

        ref_clean = str(base_ref or "HEAD").strip() or "HEAD"
        target_tmp_ref = f"refs/thefactory/sync-{uuid.uuid4().hex[:8]}"
        try:
            _run_bare_git(
                hub_dir,
                ["fetch", "--no-tags", str(src_path), f"+{ref_clean}:{target_tmp_ref}"],
            )
            resolved_sha = _run_bare_git(hub_dir, ["rev-parse", target_tmp_ref]).stdout.strip()
        finally:
            _run_bare_git(hub_dir, ["update-ref", "-d", target_tmp_ref], check=False)

        _run_bare_git(hub_dir, ["update-ref", "refs/heads/baseline", resolved_sha])
        if integration_branch:
            clean_int = str(integration_branch).strip()
            if clean_int.startswith("-") or ".." in clean_int:
                raise WorkspaceSecurityError(f"Unsafe integration_branch: {integration_branch!r}")
            existing = _run_bare_git(
                hub_dir,
                ["rev-parse", "--verify", "--quiet", f"refs/heads/{clean_int}"],
                check=False,
            )
            if existing.returncode != 0:
                _run_bare_git(hub_dir, ["update-ref", f"refs/heads/{clean_int}", resolved_sha])

    return hub_dir, resolved_sha


def hub_branch_exists(hub_dir: Path, branch_name: str) -> bool:
    """True when ``refs/heads/<branch_name>`` exists in *hub_dir*."""
    ref = f"refs/heads/{str(branch_name or '').strip()}"
    probe = _run_bare_git(hub_dir, ["rev-parse", "--verify", "--quiet", ref], check=False)
    return bool(probe.returncode == 0)


def cache_hub_artifact(
    hub_dir: Path,
    kind: str,
    commit_sha: str,
    payload: dict[str, Any],
) -> Path:
    """Atomically persist a shared immutable index/baseline/AIM JSON seed by commit SHA."""
    safe_kind = re.sub(r"[^a-z0-9_-]+", "", str(kind or "").lower()) or "artifact"
    safe_sha = re.sub(r"[^a-f0-9]+", "", str(commit_sha or "").lower())[:16]
    if len(safe_sha) < 7:
        raise WorkspaceError(f"Invalid commit_sha for hub cache: {commit_sha!r}")
    cache_dir = hub_dir.parent / (hub_dir.stem + ".cache")
    cache_dir.mkdir(parents=True, exist_ok=True)
    final_path = cache_dir / f"{safe_kind}-{safe_sha}.json"
    tmp_path = cache_dir / f".{safe_kind}-{safe_sha}.{uuid.uuid4().hex[:8]}.tmp"
    tmp_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp_path, final_path)
    return final_path


def maintain_hub_storage(hub_dir: Path, *, keep_per_kind: int = 10) -> None:
    """Pack the hub and drop old index seeds, so repeated syncs do not grow it without limit."""
    cache_dir = hub_dir.parent / (hub_dir.stem + ".cache")
    by_kind: dict[str, list[Path]] = {}
    for entry in cache_dir.glob("*-*.json"):
        by_kind.setdefault(entry.name.rsplit("-", 1)[0], []).append(entry)
    for entries in by_kind.values():
        entries.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for stale in entries[keep_per_kind:]:
            stale.unlink(missing_ok=True)
    with project_repo_hub_lock(hub_dir):
        # Git keeps unreachable objects for two weeks, so work in progress is never at risk.
        _run_bare_git(
            hub_dir, ["-c", "gc.auto=2000", "-c", "gc.autoDetach=false", "gc", "--auto"], check=False
        )


def load_hub_artifact(
    hub_dir: Path,
    kind: str,
    commit_sha: str,
) -> dict[str, Any] | None:
    """Load a commit-pinned seed artifact from the hub cache if present."""
    safe_kind = re.sub(r"[^a-z0-9_-]+", "", str(kind or "").lower()) or "artifact"
    safe_sha = re.sub(r"[^a-f0-9]+", "", str(commit_sha or "").lower())[:16]
    if len(safe_sha) < 7:
        return None
    cache_dir = hub_dir.parent / (hub_dir.stem + ".cache")
    target = cache_dir / f"{safe_kind}-{safe_sha}.json"
    if not target.is_file():
        return None
    try:
        loaded = json.loads(target.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _seed_worktree_internal_caches(ws_dir: Path, hub_dir: Path, base_commit: str, ws_id: str) -> None:
    internal_dir = ws_dir / WORKSPACE_INTERNAL_DIR
    for kind, filename in (("index", "index.json"), ("baseline", "baseline.json")):
        cached = load_hub_artifact(hub_dir, kind, base_commit)
        if not isinstance(cached, dict):
            continue
        internal_dir.mkdir(parents=True, exist_ok=True)
        seeded = {**cached, "workspace_id": ws_id}
        tmp_path = internal_dir / f".{filename}.{uuid.uuid4().hex[:8]}.tmp"
        tmp_path.write_text(json.dumps(seeded, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp_path, internal_dir / filename)


def create_worktree_workspace(
    cls: type[Any],
    *,
    project_id: str,
    hub_dir: Path,
    base_commit: str,
    mission_id: str,
    workspace_id: str | None = None,
    ws_root: Path | None = None,
    display_name: str | None = None,
    branch_name: str | None = None,
    subdirectory: str = DEFAULT_SUBDIRECTORY,
    settings: Any = None,
) -> Any:
    """Create an isolated `git worktree` checkout off *hub_dir* sharing `.git/objects`."""
    if not base_commit or str(base_commit).strip().startswith("-"):
        raise WorkspaceSecurityError(f"Unsafe worktree base_commit: {base_commit!r}")
    root = ws_root if ws_root is not None else resolve_workspace_root(settings)
    root.mkdir(parents=True, exist_ok=True)
    ws_id = validate_workspace_id(workspace_id or f"ws-{uuid.uuid4().hex[:12]}")
    ws_dir = _resolve_workspace_dir(root, ws_id)
    target_branch = branch_name or _mission_branch_name(mission_id)
    if target_branch.startswith("-") or ".." in target_branch:
        raise WorkspaceSecurityError(f"Unsafe worktree branch: {target_branch!r}")

    with project_repo_hub_lock(hub_dir):
        _run_bare_git(hub_dir, ["worktree", "prune"], check=False)
        if ws_dir.exists():
            _run_bare_git(hub_dir, ["worktree", "remove", "--force", str(ws_dir)], check=False)
            if ws_dir.exists():
                _rmtree_force(ws_dir)
        resolved_base = _run_bare_git(hub_dir, ["rev-parse", str(base_commit).strip()]).stdout.strip()
        _run_bare_git(
            hub_dir,
            ["worktree", "add", "-B", target_branch, str(ws_dir), resolved_base],
        )

    verify_no_escaping_symlinks(ws_dir)
    _write_git_exclude(ws_dir)
    _seed_worktree_internal_caches(ws_dir, hub_dir, resolved_base, ws_id)

    meta = {
        "workspace_id": ws_id,
        "project_id": project_id,
        "mission_id": mission_id,
        "source_type": "worktree",
        "is_worktree": True,
        "hub_git_dir": str(hub_dir),
        "display_name": display_name or project_id,
        "source_ref": resolved_base[:12],
        "selected_subdirectory": subdirectory or "/",
        "root_prefix": "",
        "base_commit": resolved_base,
        "branch": target_branch,
        "created_at": datetime.now(UTC).isoformat(),
    }
    _write_meta_file(ws_dir, meta)
    return cls(
        workspace_id=ws_id,
        root=root,
        workspace_dir=ws_dir,
        base_commit=resolved_base,
        branch_name=target_branch,
        metadata=meta,
    )


def remove_worktree_workspace(ws: Any) -> None:
    """Remove a disposable worktree directory while retaining its branch/commits in the bare hub."""
    hub_raw = str((getattr(ws, "metadata", None) or {}).get("hub_git_dir") or "").strip()
    ws_dir = Path(ws.workspace_dir)
    if hub_raw and Path(hub_raw).is_dir():
        hub_dir = Path(hub_raw)
        with project_repo_hub_lock(hub_dir):
            _run_bare_git(hub_dir, ["worktree", "remove", "--force", str(ws_dir)], check=False)
            _run_bare_git(hub_dir, ["worktree", "prune"], check=False)
    if ws_dir.exists():
        _rmtree_force(ws_dir)


def prune_abandoned_worktrees(hub_dir: Path, *, name_prefix: str, max_age_seconds: float) -> int:
    """Remove temporary worktrees that a crashed process left behind; return how many."""
    listed = _run_bare_git(hub_dir, ["worktree", "list", "--porcelain"], check=False).stdout or ""
    cutoff = time.time() - max_age_seconds
    removed = 0
    for line in str(listed).splitlines():
        if not line.startswith("worktree "):
            continue
        ws_dir = Path(line.removeprefix("worktree ").strip())
        if not ws_dir.name.startswith(name_prefix) or not ws_dir.is_dir():
            continue
        if ws_dir.stat().st_mtime > cutoff:
            continue
        with project_repo_hub_lock(hub_dir):
            _run_bare_git(hub_dir, ["worktree", "remove", "--force", str(ws_dir)], check=False)
        if ws_dir.exists():
            _rmtree_force(ws_dir)
        removed += 1
    return removed


def discard_worktree_branch(hub_dir: Path, ws_dir: Path, branch_name: str) -> None:
    """Detach *ws_dir* from *hub_dir* and delete its branch, unless the branch is shared."""
    with project_repo_hub_lock(hub_dir):
        _run_bare_git(hub_dir, ["worktree", "remove", "--force", str(ws_dir)], check=False)
        _run_bare_git(hub_dir, ["worktree", "prune"], check=False)
        branch = str(branch_name or "").strip()
        if branch and not branch.startswith("-") and branch.lower() not in _PROTECTED_BRANCH_NAMES:
            _run_bare_git(hub_dir, ["update-ref", "-d", f"refs/heads/{branch}"], check=False)


def has_bound_history(ws: Any) -> bool:
    """True when *ws* descends from a bound repository, so its commits must be kept."""
    meta = getattr(ws, "metadata", None) or {}
    return bool(meta.get("hub_git_dir") or meta.get("bound_history"))


def fork_workspace_with_history(
    cls: type[Any],
    source_ws: Any,
    *,
    overlay_files: dict[str, bytes],
    workspace_id: str | None,
    root: Path,
    display_name: str,
    at_commit: str | None = None,
) -> Any:
    """Fork *source_ws* into its own repository, keeping its commit history.

    A branch pushed from the fork then shares its ancestry with the bound repository, so it
    can be compared and merged. The fork gets its own ``baseline`` branch rather than a
    worktree, because a later sync moves ``baseline`` in the shared hub.
    """
    ws_id = validate_workspace_id(workspace_id or f"ws-{uuid.uuid4().hex[:12]}")
    ws_dir = _resolve_workspace_dir(root, ws_id)
    source_head = str(at_commit or source_ws.current_head())
    if ws_dir.exists():
        _rmtree_force(ws_dir)
    ws_dir.mkdir(parents=True, exist_ok=True)
    _run_git(ws_dir, ["init"])
    _run_git(ws_dir, ["config", "core.hooksPath", "/dev/null"])
    _run_git(ws_dir, ["fetch", "--no-tags", str(source_ws.workspace_dir), "HEAD"])
    if at_commit:
        # The commit may sit on another branch of the source, such as an accepted merge.
        refspec = "+refs/*:refs/thefactory/source/*"
        _run_git(ws_dir, ["fetch", "--no-tags", str(source_ws.workspace_dir), refspec])
    _run_git(ws_dir, ["checkout", "-B", "baseline", source_head])
    verify_no_escaping_symlinks(ws_dir)
    _write_git_exclude(ws_dir)
    for rel, content in overlay_files.items():
        target = _ensure_contained_path(ws_dir, rel)
        if target.is_file() and target.read_bytes() == content:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    _run_git(ws_dir, ["add", "-A"])
    if _run_git(ws_dir, ["diff", "--cached", "--quiet"], check=False).returncode != 0:
        _run_git(ws_dir, ["commit", "-m", "resume: keep uncommitted changes"])
    base_commit = str(_run_git(ws_dir, ["rev-parse", "HEAD"]).stdout).strip()
    source_meta = getattr(source_ws, "metadata", None) or {}
    meta = {
        "workspace_id": ws_id,
        "source_type": "bound_fork",
        "bound_history": True,
        "display_name": display_name,
        "source_ref": f"resume:{source_ws.workspace_id}@{source_head[:12]}",
        "selected_subdirectory": source_meta.get("selected_subdirectory") or "/",
        "root_prefix": "",
        "base_commit": base_commit,
        "branch": "baseline",
        "created_at": datetime.now(UTC).isoformat(),
    }
    if source_meta.get("project_id"):
        meta["project_id"] = source_meta["project_id"]
    _write_meta_file(ws_dir, meta)
    return cls(
        workspace_id=ws_id,
        root=root,
        workspace_dir=ws_dir,
        base_commit=base_commit,
        branch_name="baseline",
        metadata=meta,
    )


def _classify_diff_tokens(tokens: list[str]) -> dict[str, list[str]]:
    added: list[str] = []
    modified: list[str] = []
    deleted: list[str] = []
    idx = 0
    while idx < len(tokens):
        status = tokens[idx]
        idx += 1
        if not status:
            continue
        code = status[0].upper()
        if code in {"R", "C"} and idx + 1 < len(tokens):
            old_p, new_p = tokens[idx], tokens[idx + 1]
            idx += 2
            if code == "R" and old_p and old_p not in deleted:
                deleted.append(old_p)
            if new_p and new_p not in modified:
                modified.append(new_p)
        elif idx < len(tokens):
            path_str = tokens[idx]
            idx += 1
            if code == "A" and path_str not in added:
                added.append(path_str)
            elif code == "D" and path_str not in deleted:
                deleted.append(path_str)
            elif path_str and path_str not in modified:
                modified.append(path_str)
    return {"added": added, "modified": modified, "deleted": deleted}


def diff_mirror_commits(
    git_dir: Path,
    old_commit: str,
    new_commit: str,
) -> dict[str, list[str]]:
    """Return NUL-safe ``{added, modified, deleted}`` paths between *old_commit* and *new_commit*."""
    for ref in (old_commit, new_commit):
        if not ref or str(ref).strip().startswith("-"):
            raise WorkspaceSecurityError(f"Unsafe commit ref for diff: {ref!r}")
    if str(old_commit).strip() == str(new_commit).strip():
        return {"added": [], "modified": [], "deleted": []}
    is_bare = (git_dir / "HEAD").is_file() and not (git_dir / ".git").exists()
    args = ["diff", "--name-status", "-z", str(old_commit).strip(), str(new_commit).strip()]
    proc = (
        _run_bare_git(git_dir, args, text=False)
        if is_bare
        else _run_git(git_dir, args, text=False)
    )
    tokens = [tok.decode("utf-8", errors="replace") for tok in bytes(proc.stdout).split(b"\x00")]
    if tokens and tokens[-1] == "":
        tokens.pop()
    return _classify_diff_tokens(tokens)


def cas_update_hub_branch(
    hub_dir: Path,
    *,
    branch_name: str,
    new_commit: str,
    expected_old_commit: str | None = None,
) -> str:
    """Atomically advance `refs/heads/<branch_name>` in *hub_dir* using compare-and-swap."""
    clean_branch = str(branch_name or "").strip()
    clean_new = str(new_commit or "").strip()
    if (
        not clean_branch
        or clean_branch.startswith("-")
        or ".." in clean_branch
        or not clean_new
        or clean_new.startswith("-")
    ):
        raise WorkspaceSecurityError("Invalid branch_name or commit SHA for CAS update.")
    ref_name = f"refs/heads/{clean_branch}"
    cmd = ["update-ref", ref_name, clean_new]
    if expected_old_commit:
        clean_old = str(expected_old_commit).strip()
        if clean_old.startswith("-"):
            raise WorkspaceSecurityError("Invalid expected_old_commit.")
        cmd.append(clean_old)
    with project_repo_hub_lock(hub_dir):
        try:
            _run_bare_git(hub_dir, cmd)
        except subprocess.CalledProcessError as exc:
            detail = exc.stderr.strip() or exc.stdout.strip() or "CAS ref mismatch"
            raise WorkspaceError(f"Atomic branch update rejected for {ref_name}: {detail}") from exc
        return str(_run_bare_git(hub_dir, ["rev-parse", ref_name]).stdout).strip()


def push_verified_commit_to_mirror(
    ws: Any,
    *,
    mirror_git_dir: Path,
    branch_name: str,
    target_commit: str | None = None,
    force_update: bool = False,
) -> dict[str, Any]:
    """Push a verified workspace commit into *mirror_git_dir* as `refs/heads/factory/<slug>`."""
    safe_branch = validate_factory_push_branch(branch_name)
    enforced_mirror = _enforce_local_import_root(Path(mirror_git_dir).resolve())
    if not (enforced_mirror / "HEAD").is_file():
        raise WorkspaceError(f"Target bare mirror is invalid: {enforced_mirror}")
    verify_no_escaping_symlinks(ws.workspace_dir)
    commit_sha = str(target_commit or ws.current_head()).strip()
    if not commit_sha or commit_sha.startswith("-"):
        raise WorkspaceSecurityError(f"Invalid target_commit for push: {commit_sha!r}")

    refspec = (
        f"+{commit_sha}:refs/heads/{safe_branch}"
        if force_update
        else f"{commit_sha}:refs/heads/{safe_branch}"
    )
    with project_repo_hub_lock(enforced_mirror):
        try:
            _run_git(
                ws.workspace_dir,
                ["push", "--no-verify", str(enforced_mirror), refspec],
            )
        except subprocess.CalledProcessError as exc:
            detail = exc.stderr.strip() or exc.stdout.strip() or "non-fast-forward or push rejected"
            raise WorkspaceError(f"Failed pushing {safe_branch} to mirror: {detail}") from exc
    return {
        "workspace_id": ws.workspace_id,
        "branch_name": safe_branch,
        "pushed_commit": commit_sha,
        "mirror_git_dir": str(enforced_mirror),
    }
