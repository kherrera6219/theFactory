"""Git subprocess execution, path containment, and workspace metadata helpers."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

MAX_WORKSPACE_ENTRIES = 10_000
MAX_WORKSPACE_UNCOMPRESSED_BYTES = 250_000_000
WORKSPACE_META_FILENAME = ".thefactory_workspace.json"
WORKSPACE_INTERNAL_DIR = ".thefactory"
DEFAULT_SUBDIRECTORY = "/"

_DEFAULT_GIT_TIMEOUT_SECONDS: float = 60.0
GIT_COMMAND_TIMEOUT_SECONDS: float = _DEFAULT_GIT_TIMEOUT_SECONDS

_SKIP_DIR_NAMES = frozenset(
    {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".venv", "venv"}
)
_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")
_WORKSPACE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SAFE_GIT_SCHEMES = frozenset({"http", "https", "git", "ssh", "file"})

_EXT_LANGUAGE_MAP: dict[str, str] = {
    ".py": "Python",
    ".pyw": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".mts": "TypeScript",
    ".go": "Go",
    ".rs": "Rust",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".java": "Java",
    ".cs": "C#",
    ".csproj": "XML",
    ".php": "PHP",
    ".rb": "Ruby",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".scala": "Scala",
    ".hs": "Haskell",
    ".ml": "OCaml",
    ".mli": "OCaml",
    ".r": "R",
    ".jl": "Julia",
    ".zig": "Zig",
    ".json": "JSON",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".xml": "XML",
    ".html": "HTML",
    ".css": "CSS",
    ".md": "Markdown",
    ".sh": "Shell",
    ".sql": "SQL",
}


class WorkspaceError(ValueError):
    """Base error for workspace creation, lookup, or file operations."""


class WorkspaceSecurityError(WorkspaceError):
    """Raised when a path, archive entry, symlink, or Git remote violates safety bounds."""


def resolve_workspace_root(settings: Any = None, *, create: bool = True) -> Path:
    """Resolve the base directory storing git-backed workspaces."""
    raw_root = getattr(settings, "workspace_root", None) if settings is not None else None
    if isinstance(raw_root, (str, Path)) and str(raw_root).strip():
        root = Path(raw_root)
    else:
        env_root = os.getenv("WORKSPACE_ROOT", "").strip()
        root = Path(env_root) if env_root else Path("workspaces")
    if create:
        root.mkdir(parents=True, exist_ok=True)
    return root


def _has_configured_workspace_root(settings: Any) -> bool:
    raw_root = getattr(settings, "workspace_root", None) if settings is not None else None
    if isinstance(raw_root, (str, Path)) and str(raw_root).strip():
        return True
    return bool(os.getenv("WORKSPACE_ROOT", "").strip())


def validate_workspace_id(workspace_id: str) -> str:
    """Validate and return a safe workspace identifier (single path segment)."""
    cleaned = str(workspace_id or "").strip()
    if not _WORKSPACE_ID_RE.match(cleaned) or ".." in cleaned:
        raise WorkspaceSecurityError(f"Invalid workspace_id: {workspace_id!r}")
    return cleaned


def _resolve_workspace_dir(ws_root: Path, workspace_id: str) -> Path:
    """Resolve and verify strict containment of ``ws_root / workspace_id``."""
    safe_id = validate_workspace_id(workspace_id)
    root_abs = os.path.abspath(str(ws_root))
    ws_abs = os.path.normpath(os.path.join(root_abs, safe_id))
    if not ws_abs.startswith(root_abs + os.sep):
        raise WorkspaceSecurityError(f"Workspace directory escapes root: {safe_id!r}")
    return Path(ws_abs)


def validate_workspace_rel_path(rel_path: str) -> str:
    """Validate and normalize a repository-relative POSIX path, rejecting traversals."""
    raw = str(rel_path or "").strip()
    if not raw or "\x00" in raw:
        raise WorkspaceSecurityError(
            "Workspace file path cannot be empty or contain NUL bytes."
        )
    if "\\" in raw:
        raise WorkspaceSecurityError(
            f"Backslashes are not allowed in workspace path: {raw!r}"
        )
    if _DRIVE_PREFIX_RE.match(raw):
        raise WorkspaceSecurityError(f"Windows drive prefix is not allowed: {raw!r}")
    if raw.startswith("/"):
        raise WorkspaceSecurityError(
            f"Absolute paths are not allowed in workspace: {raw!r}"
        )
    parts = raw.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise WorkspaceSecurityError(
            f"Unsafe path segment in workspace path: {raw!r}"
        )
    cleaned = "/".join(parts)
    if (
        cleaned == ".git"
        or cleaned.startswith(".git/")
        or cleaned == WORKSPACE_META_FILENAME
    ):
        raise WorkspaceSecurityError(f"Reserved metadata path is forbidden: {raw!r}")
    return cleaned


def _ensure_contained_path(workspace_dir: Path, rel_posix: str) -> Path:
    """Resolve ``workspace_dir / rel_posix`` and verify strict containment without symlink."""
    base_abs = os.path.abspath(str(workspace_dir))
    norm_candidate = os.path.normpath(os.path.join(base_abs, *rel_posix.split("/")))
    if not norm_candidate.startswith(base_abs + os.sep):
        raise WorkspaceSecurityError(
            f"Normalized path escapes workspace root: {rel_posix!r}"
        )
    resolved_root = workspace_dir.resolve()
    candidate = Path(norm_candidate)
    # Reject symlinks along any existing prefix inside the workspace before reading/writing.
    probe = workspace_dir
    for segment in rel_posix.split("/"):
        probe = probe / segment
        if probe.is_symlink():
            raise WorkspaceSecurityError(
                f"Symlink path is forbidden in workspace: {rel_posix!r}"
            )
    resolved_target = candidate.resolve()
    if resolved_target == resolved_root or resolved_root not in resolved_target.parents:
        raise WorkspaceSecurityError(
            f"Resolved path escapes workspace root: {rel_posix!r}"
        )
    return candidate


def _detect_language(rel_path: str) -> str:
    name = Path(rel_path).name.lower()
    if name in {"makefile", "gnumakefile"}:
        return "Makefile"
    if name == "dockerfile":
        return "Dockerfile"
    return _EXT_LANGUAGE_MAP.get(Path(rel_path).suffix.lower(), "Text")


def _mission_branch_name(mission_id: str) -> str:
    safe_mission = re.sub(
        r"[^A-Za-z0-9._-]+", "-", str(mission_id or "").strip()
    ).strip("-")
    if not safe_mission:
        raise WorkspaceError("mission_id must not be empty")
    return f"thefactory/mission-{safe_mission}"


def _git_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ASKPASS": "/bin/echo",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "theFactory",
            "GIT_AUTHOR_EMAIL": "factory@local",
            "GIT_COMMITTER_NAME": "theFactory",
            "GIT_COMMITTER_EMAIL": "factory@local",
        }
    )
    return env


def _rmtree_force(path: Path) -> None:
    """Remove a workspace directory tree cleanly on Windows where git objects are read-only."""

    def _on_error(func: Any, target: str, _exc: Any) -> None:
        with contextlib.suppress(OSError):
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
        func(target)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_on_error)
    else:
        shutil.rmtree(path, onerror=_on_error)


def _resolve_git_timeout(timeout: float | None = None) -> float:
    """Resolve the effective timeout (seconds) for a workspace git subprocess."""
    if timeout is not None:
        return float(timeout)
    raw = os.getenv("WORKSPACE_GIT_TIMEOUT_SECONDS", "").strip()
    if raw:
        with contextlib.suppress(ValueError):
            parsed = float(raw)
            if parsed > 0:
                return parsed
    ws_mod = sys.modules.get(f"{__package__}.workspace")
    ws_default = (
        getattr(ws_mod, "GIT_COMMAND_TIMEOUT_SECONDS", _DEFAULT_GIT_TIMEOUT_SECONDS)
        if ws_mod is not None
        else _DEFAULT_GIT_TIMEOUT_SECONDS
    )
    if ws_default != _DEFAULT_GIT_TIMEOUT_SECONDS:
        return float(ws_default)
    return float(GIT_COMMAND_TIMEOUT_SECONDS)


def _run_git(
    cwd: Path,
    args: list[str],
    *,
    check: bool = True,
    text: bool = True,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[Any]:
    """Run a hardened ``git`` command with hooks disabled and an explicit timeout."""
    effective_timeout = _resolve_git_timeout(timeout)
    cmd = [
        "git",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.autocrlf=false",
        "-c",
        "protocol.file.allow=user",
        "-c",
        "commit.gpgsign=false",
        *args,
    ]
    try:
        return subprocess.run(
            cmd,
            cwd=str(cwd),
            env=_git_env(),
            check=check,
            capture_output=True,
            text=text,
            timeout=effective_timeout,
        )
    except subprocess.TimeoutExpired as exc:
        subcommand = args[0] if args else "git"
        raise WorkspaceError(
            f"Git command {subcommand!r} timed out after {effective_timeout:g}s"
        ) from exc


def url_to_path_compat(raw_path: str) -> str:
    """Decode a file:// URI path cleanly on Windows (`/C:/foo%20bar`) and POSIX."""
    decoded = unquote(raw_path)
    if os.name == "nt" and len(decoded) >= 3 and decoded[0] == "/" and decoded[2] == ":":
        return decoded[1:]
    return decoded


def _validate_git_source(url_or_path: str) -> tuple[str, bool]:
    """Validate a git source (local directory or remote URL).

    Returns ``(source, is_local_dir)``.
    """
    raw = str(url_or_path or "").strip()
    if not raw or "\x00" in raw:
        raise WorkspaceSecurityError("Git source URL or local path cannot be empty.")
    if raw.startswith("-"):
        raise WorkspaceSecurityError(f"Unsafe git source starting with '-': {raw!r}")
    lower = raw.lower()
    if lower.startswith("ext::"):
        raise WorkspaceSecurityError("Git ext:: transport is forbidden.")

    local_candidate = Path(raw)
    if local_candidate.exists():
        if not local_candidate.is_dir():
            raise WorkspaceError(f"Local workspace source is not a directory: {raw!r}")
        return str(local_candidate.resolve()), True

    parsed = urlparse(raw)
    if parsed.scheme:
        if parsed.scheme.lower() not in _SAFE_GIT_SCHEMES:
            raise WorkspaceSecurityError(f"Unsupported git scheme: {parsed.scheme!r}")
        if parsed.scheme.lower() == "file":
            if parsed.netloc and parsed.netloc.lower() not in {"", "localhost"}:
                raise WorkspaceSecurityError(
                    f"Remote file:// authority is forbidden: {parsed.netloc!r}"
                )
            file_path = Path(url_to_path_compat(parsed.path))
            if not file_path.is_dir():
                raise WorkspaceError(f"Local file:// repository not found: {raw!r}")
            return str(file_path.resolve()), True
        return raw, False

    # scp-style SSH remote e.g. git@github.com:org/repo.git
    if ":" in raw and "@" in raw.split(":", 1)[0] and not _DRIVE_PREFIX_RE.match(raw):
        return raw, False

    raise WorkspaceError(f"Workspace source path or URL does not exist: {raw!r}")


def _write_git_exclude(ws_dir: Path) -> None:
    exclude_path = ws_dir / ".git" / "info" / "exclude"
    exclude_path.parent.mkdir(parents=True, exist_ok=True)
    existing = exclude_path.read_text(encoding="utf-8") if exclude_path.exists() else ""
    lines = existing.splitlines()
    missing = [
        entry
        for entry in (WORKSPACE_META_FILENAME, f"{WORKSPACE_INTERNAL_DIR}/")
        if entry not in lines
    ]
    if missing:
        suffix = "\n" if existing and not existing.endswith("\n") else ""
        exclude_path.write_text(
            f"{existing}{suffix}" + "\n".join(missing) + "\n",
            encoding="utf-8",
        )


def _write_meta_file(ws_dir: Path, meta: dict[str, Any]) -> None:
    (ws_dir / WORKSPACE_META_FILENAME).write_text(
        json.dumps(meta, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _read_meta_file(ws_dir: Path) -> dict[str, Any]:
    meta_path = ws_dir / WORKSPACE_META_FILENAME
    if not meta_path.exists():
        return {}
    try:
        loaded = json.loads(meta_path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}
