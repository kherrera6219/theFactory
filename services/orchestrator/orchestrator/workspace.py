"""Git-backed per-mission workspace management for brownfield and greenfield work.

Replaces single-string ``metadata["source_code"]`` storage with an isolated Git
repository per workspace under ``WORKSPACE_ROOT``:
- Imports from ZIP archives, local folders, or Git URLs onto a ``baseline`` commit.
- Branches ``thefactory/mission-<mission_id>`` for each mission.
- Commits generated/repaired files incrementally without deleting untouched repo files.
- Produces real ``git diff baseline..HEAD`` patches and full-tree ``git archive`` ZIPs.

Cohesive submodules:
- ``workspace_git``     : hardened Git subprocess execution with timeout, path containment,
                          and workspace metadata persistence.
- ``workspace_archive`` : ZIP archive extraction/export, plain-directory copy, symlink checks,
                          and bounded source bundle excerpts.
- ``workspace_versions``: mission binding, resume/fork, generated-output sync, and version
                          restore planning.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .workspace_archive import (  # noqa: F401
    _detect_common_root_prefix,
    _validate_zip_entry_name,
    build_source_bundle_excerpt,
    copy_plain_directory,
    export_workspace_zip_bytes,
    extract_zip_into_workspace,
    verify_no_escaping_symlinks,
)
from .workspace_git import (  # noqa: F401
    _DRIVE_PREFIX_RE,
    _EXT_LANGUAGE_MAP,
    _SAFE_GIT_SCHEMES,
    _SKIP_DIR_NAMES,
    _WORKSPACE_ID_RE,
    DEFAULT_SUBDIRECTORY,
    GIT_COMMAND_TIMEOUT_SECONDS,
    MAX_WORKSPACE_ENTRIES,
    MAX_WORKSPACE_UNCOMPRESSED_BYTES,
    WORKSPACE_INTERNAL_DIR,
    WORKSPACE_META_FILENAME,
    WorkspaceError,
    WorkspaceSecurityError,
    _detect_language,
    _ensure_contained_path,
    _git_env,
    _has_configured_workspace_root,
    _mission_branch_name,
    _read_meta_file,
    _resolve_git_timeout,
    _resolve_workspace_dir,
    _rmtree_force,
    _run_git,
    _validate_git_source,
    _write_git_exclude,
    _write_meta_file,
    resolve_workspace_root,
    url_to_path_compat,
    validate_workspace_id,
    validate_workspace_rel_path,
)
from .workspace_versions import (  # noqa: F401
    _MIGRATION_PATH_RE,
    _SYNTHETIC_GENERATED_RE,
    _baseline_file_set,
    _is_synthetic_generated_placeholder,
    bind_mission_workspace,
    build_version_restore_plan,
    ensure_mission_workspace,
    fork_workspace_from_head,
    resolve_prior_mission_workspace_id,
    restore_version_to_new_workspace,
    sync_generated_output_to_workspace,
    workspace_from_mission_metadata,
)


class MissionWorkspace:
    """Per-workspace Git repository with baseline tracking and mission branching."""

    def __init__(
        self,
        *,
        workspace_id: str,
        root: Path,
        workspace_dir: Path,
        base_commit: str,
        branch_name: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.workspace_id = validate_workspace_id(workspace_id)
        self.root = root
        self.workspace_dir = workspace_dir
        self.base_commit = base_commit
        self.branch_name = branch_name
        self.metadata = metadata or {}

    @classmethod
    def create_from_zip(
        cls,
        archive: bytes | Path,
        *,
        workspace_id: str | None = None,
        root: Path | None = None,
        display_name: str | None = None,
        source_ref: str = "main",
        subdirectory: str = DEFAULT_SUBDIRECTORY,
        strip_common_prefix: bool = True,
        settings: Any = None,
    ) -> MissionWorkspace:
        """Unpack a ZIP safely into a fresh workspace and commit a ``baseline`` branch."""
        ws_root = root if root is not None else resolve_workspace_root(settings)
        ws_root.mkdir(parents=True, exist_ok=True)
        ws_id = validate_workspace_id(workspace_id or f"ws-{uuid.uuid4().hex[:12]}")
        ws_dir = _resolve_workspace_dir(ws_root, ws_id)
        if ws_dir.exists():
            _rmtree_force(ws_dir)
        ws_dir.mkdir(parents=True, exist_ok=True)

        prefix = extract_zip_into_workspace(
            archive,
            ws_dir,
            strip_common_prefix=strip_common_prefix,
        )
        meta = {
            "workspace_id": ws_id,
            "source_type": "zip",
            "display_name": display_name or ws_id,
            "source_ref": source_ref or "main",
            "selected_subdirectory": subdirectory or "/",
            "root_prefix": prefix,
            "created_at": datetime.now(UTC).isoformat(),
        }
        return cls._init_baseline_repo(
            ws_root=ws_root, ws_id=ws_id, ws_dir=ws_dir, meta=meta
        )

    @classmethod
    def create_from_local(
        cls,
        local_dir: str | Path,
        *,
        workspace_id: str | None = None,
        root: Path | None = None,
        display_name: str | None = None,
        source_ref: str = "main",
        subdirectory: str = DEFAULT_SUBDIRECTORY,
        settings: Any = None,
    ) -> MissionWorkspace:
        """Create a baseline git workspace from a local folder (git or plain directory)."""
        src = Path(local_dir).resolve()
        if not src.exists() or not src.is_dir():
            raise WorkspaceError(
                f"Local workspace directory does not exist: {local_dir!r}"
            )
        return cls.create_from_git(
            str(src),
            ref=source_ref if (src / ".git").exists() and source_ref else None,
            workspace_id=workspace_id,
            root=root,
            display_name=display_name or src.name,
            subdirectory=subdirectory,
            settings=settings,
        )

    @classmethod
    def create_from_files(
        cls,
        files: dict[str, str | bytes],
        *,
        workspace_id: str | None = None,
        root: Path | None = None,
        display_name: str | None = None,
        source_ref: str = "baseline",
        subdirectory: str = DEFAULT_SUBDIRECTORY,
        settings: Any = None,
    ) -> MissionWorkspace:
        """Create a baseline git workspace directly from an in-memory path->content mapping."""
        ws_root = root if root is not None else resolve_workspace_root(settings)
        ws_root.mkdir(parents=True, exist_ok=True)
        ws_id = validate_workspace_id(workspace_id or f"ws-{uuid.uuid4().hex[:12]}")
        ws_dir = _resolve_workspace_dir(ws_root, ws_id)
        if ws_dir.exists():
            _rmtree_force(ws_dir)
        ws_dir.mkdir(parents=True, exist_ok=True)

        for raw_rel, content in files.items():
            rel_posix = validate_workspace_rel_path(raw_rel)
            target = _ensure_contained_path(ws_dir, rel_posix)
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, (bytes, bytearray)):
                target.write_bytes(bytes(content))
            else:
                target.write_bytes(str(content).encode("utf-8"))

        meta = {
            "workspace_id": ws_id,
            "source_type": "bundle",
            "display_name": display_name or ws_id,
            "source_ref": source_ref,
            "selected_subdirectory": subdirectory or "/",
            "root_prefix": "",
            "created_at": datetime.now(UTC).isoformat(),
        }
        return cls._init_baseline_repo(
            ws_root=ws_root, ws_id=ws_id, ws_dir=ws_dir, meta=meta
        )

    @classmethod
    def create_from_git(
        cls,
        url_or_path: str,
        *,
        ref: str | None = None,
        workspace_id: str | None = None,
        root: Path | None = None,
        display_name: str | None = None,
        subdirectory: str = DEFAULT_SUBDIRECTORY,
        settings: Any = None,
    ) -> MissionWorkspace:
        """Clone a Git repo (hooks disabled) or snapshot a plain local dir onto ``baseline``."""
        source_str, is_local = _validate_git_source(url_or_path, allow_file_uri=False)
        if ref and str(ref).strip().startswith("-"):
            raise WorkspaceSecurityError(f"Unsafe git ref starting with '-': {ref!r}")

        ws_root = root if root is not None else resolve_workspace_root(settings)
        ws_root.mkdir(parents=True, exist_ok=True)
        ws_id = validate_workspace_id(workspace_id or f"ws-{uuid.uuid4().hex[:12]}")
        ws_dir = _resolve_workspace_dir(ws_root, ws_id)
        if ws_dir.exists():
            _rmtree_force(ws_dir)

        source_path = Path(source_str) if is_local else None
        is_bare_git_dir = (
            source_path is not None
            and (source_path / "HEAD").is_file()
            and (source_path / "objects").is_dir()
        )
        if (
            is_local
            and source_path is not None
            and not (source_path / ".git").exists()
            and not is_bare_git_dir
        ):
            ws_dir.mkdir(parents=True, exist_ok=True)
            cls._copy_plain_directory(source_path, ws_dir)
            meta = {
                "workspace_id": ws_id,
                "source_type": "local",
                "display_name": display_name or source_path.name,
                "source_ref": ref or "local",
                "selected_subdirectory": subdirectory or "/",
                "root_prefix": "",
                "source_origin": str(source_path),
                "created_at": datetime.now(UTC).isoformat(),
            }
            return cls._init_baseline_repo(
                ws_root=ws_root, ws_id=ws_id, ws_dir=ws_dir, meta=meta
            )

        clone_args = ["clone", "--no-checkout"]
        if is_local:
            clone_args.append("--no-local")
        else:
            clone_args.extend(["--depth", "1"])
        clone_args.extend([source_str, str(ws_dir)])
        try:
            _run_git(ws_root, clone_args)
        except subprocess.CalledProcessError as exc:
            detail = exc.stderr.strip() or exc.stdout.strip() or exc
            raise WorkspaceError(f"Failed to clone repository: {detail}") from exc

        # Ensure cloned hooks are never executed even if repository config had custom settings.
        _run_git(ws_dir, ["config", "core.hooksPath", "/dev/null"])

        if ref and str(ref).strip():
            target_ref = str(ref).strip()
            try:
                _run_git(ws_dir, ["checkout", target_ref])
            except subprocess.CalledProcessError:
                if is_local:
                    _run_git(ws_dir, ["checkout", f"origin/{target_ref}"])
                else:
                    _run_git(
                        ws_dir,
                        ["fetch", "--depth", "1", "origin", target_ref],
                        check=False,
                    )
                    _run_git(ws_dir, ["checkout", target_ref])
        else:
            _run_git(ws_dir, ["checkout", "HEAD"])

        cls._verify_no_escaping_symlinks(ws_dir)
        _run_git(ws_dir, ["checkout", "-B", "baseline"])
        head_proc = _run_git(ws_dir, ["rev-parse", "HEAD"])
        base_commit = head_proc.stdout.strip()
        cls._write_git_exclude(ws_dir)

        derived_name = (
            source_path.name
            if source_path is not None
            else (Path(urlparse(source_str).path).stem or ws_id)
        )
        meta = {
            "workspace_id": ws_id,
            "source_type": "local" if is_local else "git",
            "display_name": display_name or derived_name,
            "source_ref": str(ref or base_commit[:12]),
            "selected_subdirectory": subdirectory or "/",
            "root_prefix": "",
            "source_origin": source_str,
            "base_commit": base_commit,
            "branch": "baseline",
            "created_at": datetime.now(UTC).isoformat(),
        }
        cls._write_meta_file(ws_dir, meta)
        return cls(
            workspace_id=ws_id,
            root=ws_root,
            workspace_dir=ws_dir,
            base_commit=base_commit,
            branch_name="baseline",
            metadata=meta,
        )

    @classmethod
    def open(
        cls,
        workspace_id: str,
        *,
        root: Path | None = None,
        settings: Any = None,
    ) -> MissionWorkspace:
        """Open an existing workspace directory under ``WORKSPACE_ROOT``."""
        ws_root = (
            root if root is not None else resolve_workspace_root(settings, create=False)
        )
        ws_id = validate_workspace_id(workspace_id)
        ws_dir = _resolve_workspace_dir(ws_root, ws_id)
        git_marker = ws_dir / ".git"
        if (
            not ws_dir.exists()
            or not git_marker.exists()
            or (git_marker.is_dir() and not (git_marker / "HEAD").exists())
        ):
            raise WorkspaceError(f"Workspace not found: {ws_id!r}")
        meta = cls._read_meta_file(ws_dir)
        base_commit = str(meta.get("base_commit") or "").strip()
        try:
            if not base_commit:
                base_commit = _run_git(ws_dir, ["rev-parse", "baseline"]).stdout.strip()
            branch_name = _run_git(
                ws_dir, ["rev-parse", "--abbrev-ref", "HEAD"]
            ).stdout.strip()
        except subprocess.CalledProcessError as exc:
            raise WorkspaceError(f"Workspace repository is incomplete: {ws_id!r}") from exc
        return cls(
            workspace_id=ws_id,
            root=ws_root,
            workspace_dir=ws_dir,
            base_commit=base_commit,
            branch_name=branch_name,
            metadata=meta,
        )

    @classmethod
    def fork_from_head(
        cls,
        source_workspace_id: str,
        *,
        workspace_id: str | None = None,
        root: Path | None = None,
        display_name: str | None = None,
        settings: Any = None,
    ) -> MissionWorkspace:
        """Fork a prior workspace's current HEAD files into a fresh baseline workspace."""
        ws = fork_workspace_from_head(
            cls,
            source_workspace_id,
            workspace_id=workspace_id,
            root=root,
            display_name=display_name,
            settings=settings,
        )
        assert isinstance(ws, MissionWorkspace)
        return ws

    @classmethod
    def restore_version_to_new_workspace(
        cls,
        source_ws: MissionWorkspace,
        *,
        target_commit: str,
        new_workspace_id: str | None = None,
        root: Path | None = None,
        display_name: str | None = None,
        settings: Any = None,
    ) -> MissionWorkspace:
        """Restore *target_commit* from *source_ws* into a brand-new disposable workspace."""
        ws = restore_version_to_new_workspace(
            cls,
            source_ws,
            target_commit=target_commit,
            new_workspace_id=new_workspace_id,
            root=root,
            display_name=display_name,
            settings=settings,
        )
        assert isinstance(ws, MissionWorkspace)
        return ws

    @classmethod
    def create_worktree_from_hub(
        cls,
        *,
        project_id: str,
        hub_dir: Path,
        base_commit: str,
        mission_id: str,
        workspace_id: str | None = None,
        root: Path | None = None,
        display_name: str | None = None,
        branch_name: str | None = None,
        subdirectory: str = DEFAULT_SUBDIRECTORY,
        settings: Any = None,
    ) -> MissionWorkspace:
        """Check out an isolated `git worktree` off *hub_dir* sharing `.git/objects`."""
        from .workspace_git_worktree import create_worktree_workspace

        ws = create_worktree_workspace(
            cls,
            project_id=project_id,
            hub_dir=hub_dir,
            base_commit=base_commit,
            mission_id=mission_id,
            workspace_id=workspace_id,
            ws_root=root,
            display_name=display_name,
            branch_name=branch_name,
            subdirectory=subdirectory,
            settings=settings,
        )
        assert isinstance(ws, MissionWorkspace)
        return ws

    def remove_worktree(self) -> None:
        """Detach and remove this workspace's worktree checkout if backed by a bare hub."""
        from .workspace_git_worktree import remove_worktree_workspace

        remove_worktree_workspace(self)

    @classmethod
    def _init_baseline_repo(
        cls,
        *,
        ws_root: Path,
        ws_id: str,
        ws_dir: Path,
        meta: dict[str, Any],
    ) -> MissionWorkspace:
        try:
            _run_git(ws_dir, ["init", "-b", "baseline"])
        except subprocess.CalledProcessError:
            _run_git(ws_dir, ["init"])
            _run_git(ws_dir, ["checkout", "-B", "baseline"])
        _run_git(ws_dir, ["config", "core.hooksPath", "/dev/null"])
        cls._write_git_exclude(ws_dir)
        cls._write_meta_file(ws_dir, meta)
        _run_git(ws_dir, ["add", "-A"])
        _run_git(ws_dir, ["commit", "--allow-empty", "-m", "baseline"])
        base_commit = _run_git(ws_dir, ["rev-parse", "HEAD"]).stdout.strip()
        meta["base_commit"] = base_commit
        meta["branch"] = "baseline"
        cls._write_meta_file(ws_dir, meta)
        return cls(
            workspace_id=ws_id,
            root=ws_root,
            workspace_dir=ws_dir,
            base_commit=base_commit,
            branch_name="baseline",
            metadata=meta,
        )

    @staticmethod
    def _copy_plain_directory(src_dir: Path, dst_dir: Path) -> None:
        copy_plain_directory(src_dir, dst_dir)

    @staticmethod
    def _verify_no_escaping_symlinks(ws_dir: Path) -> None:
        verify_no_escaping_symlinks(ws_dir)

    @staticmethod
    def _write_git_exclude(ws_dir: Path) -> None:
        _write_git_exclude(ws_dir)

    @staticmethod
    def _write_meta_file(ws_dir: Path, meta: dict[str, Any]) -> None:
        _write_meta_file(ws_dir, meta)

    @staticmethod
    def _read_meta_file(ws_dir: Path) -> dict[str, Any]:
        return _read_meta_file(ws_dir)

    def current_head(self) -> str:
        """Return the current HEAD commit SHA."""
        return str(_run_git(self.workspace_dir, ["rev-parse", "HEAD"]).stdout).strip()

    def branch(self, mission_id: str) -> str:
        """Create/checkout ``thefactory/mission-<mission_id>`` from ``baseline``."""
        target_branch = _mission_branch_name(mission_id)
        existing = _run_git(
            self.workspace_dir,
            ["rev-parse", "--verify", "--quiet", target_branch],
            check=False,
        )
        if existing.returncode == 0:
            _run_git(self.workspace_dir, ["checkout", target_branch])
        else:
            _run_git(self.workspace_dir, ["checkout", "-b", target_branch, "baseline"])
        self.branch_name = target_branch
        self.metadata["branch"] = target_branch
        self.metadata["mission_id"] = mission_id
        self._write_meta_file(self.workspace_dir, self.metadata)
        return target_branch

    def read_file(self, rel_path: str, *, revision: str | None = None) -> str:
        """Read UTF-8 file text from the workspace working tree or a git revision."""
        clean_path = validate_workspace_rel_path(rel_path)
        if revision:
            if revision.startswith("-"):
                raise WorkspaceSecurityError(f"Unsafe revision name: {revision!r}")
            proc = _run_git(
                self.workspace_dir,
                ["show", f"{revision}:{clean_path}"],
                check=False,
                text=False,
            )
            if proc.returncode != 0:
                raise FileNotFoundError(f"{clean_path} not found at revision {revision}")
            return bytes(proc.stdout).decode("utf-8", errors="replace")

        target = _ensure_contained_path(self.workspace_dir, clean_path)
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(clean_path)
        return target.read_bytes().decode("utf-8", errors="replace")

    def list_files(
        self, *, subdirectory: str = DEFAULT_SUBDIRECTORY
    ) -> list[dict[str, Any]]:
        """List files currently tracked/present in the workspace tree."""
        ws_resolved = self.workspace_dir.resolve()
        sub_prefix = subdirectory.strip("/")
        proc = _run_git(self.workspace_dir, ["ls-files", "-z"], text=False)
        raw_paths = [
            p.decode("utf-8", errors="replace") for p in proc.stdout.split(b"\x00") if p
        ]
        if not raw_paths:
            # Fallback walk in case repo has untracked working tree files before commit
            for root_str, dirs, files in os.walk(ws_resolved, followlinks=False):
                dirs[:] = sorted(d for d in dirs if d != ".git")
                for fname in sorted(files):
                    if fname == WORKSPACE_META_FILENAME:
                        continue
                    rel = (Path(root_str).relative_to(ws_resolved) / fname).as_posix()
                    raw_paths.append(rel)

        records: list[dict[str, Any]] = []
        for rel_posix in sorted(set(raw_paths)):
            if (
                rel_posix == WORKSPACE_META_FILENAME
                or rel_posix.startswith(".git/")
                or rel_posix == WORKSPACE_INTERNAL_DIR
                or rel_posix.startswith(f"{WORKSPACE_INTERNAL_DIR}/")
            ):
                continue
            if sub_prefix and not (
                rel_posix == sub_prefix or rel_posix.startswith(f"{sub_prefix}/")
            ):
                continue
            target = _ensure_contained_path(self.workspace_dir, rel_posix)
            if not target.exists() or not target.is_file():
                continue
            raw_bytes = target.read_bytes()
            text = raw_bytes.decode("utf-8", errors="replace")
            line_count = len(text.splitlines()) if raw_bytes else 0
            records.append(
                {
                    "path": rel_posix,
                    "language": _detect_language(rel_posix),
                    "size_bytes": len(raw_bytes),
                    "bytes": len(raw_bytes),
                    "estimated_lines": line_count,
                    "sha256": hashlib.sha256(raw_bytes).hexdigest(),
                }
            )
        return records

    def write_files(
        self,
        files: dict[str, str | bytes],
        message: str = "mission update",
    ) -> str:
        """Write and commit the given files onto the active branch without deleting others."""
        if not files:
            return self.current_head()
        written_paths: list[str] = []
        for raw_rel, content in files.items():
            clean_path = validate_workspace_rel_path(raw_rel)
            target = _ensure_contained_path(self.workspace_dir, clean_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, (bytes, bytearray)):
                target.write_bytes(bytes(content))
            else:
                target.write_bytes(str(content).encode("utf-8"))
            written_paths.append(clean_path)

        _run_git(self.workspace_dir, ["add", "--", *written_paths])
        _run_git(self.workspace_dir, ["commit", "--allow-empty", "-m", message])
        return self.current_head()

    def diff(self, base: str = "baseline") -> str:
        """Return unified ``git diff <base>..HEAD`` for the workspace."""
        if str(base).startswith("-"):
            raise WorkspaceSecurityError(f"Unsafe git base ref: {base!r}")
        proc = _run_git(self.workspace_dir, ["diff", f"{base}..HEAD"], check=False)
        return str(proc.stdout or "")

    def modified_files(self, base: str = "baseline") -> list[str]:
        """Return relative file paths changed between ``base`` and ``HEAD``."""
        if str(base).startswith("-"):
            raise WorkspaceSecurityError(f"Unsafe git base ref: {base!r}")
        proc = _run_git(
            self.workspace_dir, ["diff", "--name-only", f"{base}..HEAD"], check=False
        )
        return [line.strip() for line in str(proc.stdout or "").splitlines() if line.strip()]

    def export_zip_bytes(self) -> bytes:
        """Export the full repository tree at branch ``HEAD`` as a ZIP archive."""
        return export_workspace_zip_bytes(self.workspace_dir)

    def build_source_bundle_excerpt(
        self,
        *,
        max_chars: int = 80_000,
        selected_paths: list[str] | None = None,
    ) -> str:
        """Build a bounded ``## FILE <path>`` text bundle from workspace files for prompts."""
        return build_source_bundle_excerpt(
            self,
            max_chars=max_chars,
            selected_paths=selected_paths,
        )
