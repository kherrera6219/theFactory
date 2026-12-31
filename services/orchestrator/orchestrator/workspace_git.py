"""Git subprocess execution, path containment, and workspace metadata helpers."""

from __future__ import annotations

import contextlib
import errno
import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass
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
        or cleaned == WORKSPACE_INTERNAL_DIR
        or cleaned.startswith(f"{WORKSPACE_INTERNAL_DIR}/")
        or WORKSPACE_INTERNAL_DIR in parts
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


@dataclass
class _ThreadLockEntry:
    lock: threading.Lock
    refcount: int = 0


class KeyedThreadLockPool:
    """Bounded per-key thread lock registry that never evicts active locks."""

    def __init__(self, max_size: int = 256) -> None:
        self._max_size = max(1, int(max_size))
        self._guard = threading.Lock()
        self._entries: OrderedDict[str, _ThreadLockEntry] = OrderedDict()

    def _evict_idle_locked(self) -> None:
        if len(self._entries) < self._max_size:
            return
        for candidate_key, candidate_entry in list(self._entries.items()):
            if candidate_entry.refcount == 0 and not candidate_entry.lock.locked():
                self._entries.pop(candidate_key, None)
                if len(self._entries) < self._max_size:
                    break

    def _checkout_locked(self, key: str) -> _ThreadLockEntry:
        entry = self._entries.get(key)
        if entry is None:
            self._evict_idle_locked()
            entry = _ThreadLockEntry(lock=threading.Lock(), refcount=0)
            self._entries[key] = entry
        else:
            self._entries.move_to_end(key)
        return entry

    def get(self, key: str) -> threading.Lock:
        with self._guard:
            return self._checkout_locked(key).lock

    @contextlib.contextmanager
    def acquire(
        self,
        key: str,
        *,
        timeout_seconds: float,
        error_cls: type[Exception] = WorkspaceError,
        label: str = "lock",
    ) -> Iterator[None]:
        with self._guard:
            entry = self._checkout_locked(key)
            entry.refcount += 1
            lock = entry.lock
        acquired = False
        try:
            acquired = lock.acquire(timeout=max(1.0, float(timeout_seconds)))
            if not acquired:
                raise error_cls(f"Timed out acquiring {label}")
            yield
        finally:
            if acquired:
                lock.release()
            with self._guard:
                current = self._entries.get(key)
                if current is entry:
                    current.refcount -= 1


_WORKSPACE_GIT_LOCK_POOL = KeyedThreadLockPool(max_size=256)
_MUTATING_GIT_SUBCOMMANDS: frozenset[str] = frozenset(
    {
        "add",
        "apply",
        "branch",
        "checkout",
        "cherry-pick",
        "clean",
        "commit",
        "fetch",
        "init",
        "merge",
        "mv",
        "pull",
        "push",
        "rebase",
        "reset",
        "rm",
        "stash",
        "switch",
        "tag",
    }
)


def _get_workspace_thread_lock(key: str) -> threading.Lock:
    return _WORKSPACE_GIT_LOCK_POOL.get(key)


def _workspace_lock_path(cwd: Path | str) -> Path:
    """Return a cross-process lock path outside the workspace tree.

    Keeping lock files in a dedicated tempdir keyed by realpath hash guarantees
    they are never staged by ``git add -A``, never exported into workspace ZIP
    archives, and never collide with ``git init`` before ``.git/`` exists.
    """
    ws_key = os.path.normcase(os.path.realpath(str(cwd)))
    digest = hashlib.sha256(ws_key.encode("utf-8")).hexdigest()[:32]
    lock_dir = Path(tempfile.gettempdir()) / "thefactory-git-locks"
    return lock_dir / f"{digest}.lock"


def _try_os_advisory_lock(fd: int) -> bool:
    """Attempt a non-blocking exclusive OS advisory lock on byte 0 of ``fd``."""
    if sys.platform == "win32":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return True
        except OSError as exc:
            if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                return False
            raise
    else:
        import fcntl

        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False
        except OSError as exc:
            if exc.errno in {errno.EACCES, errno.EAGAIN}:
                return False
            raise


def _release_os_advisory_lock(fd: int) -> None:
    if sys.platform == "win32":
        import msvcrt

        with contextlib.suppress(OSError):
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)


def _acquire_cross_process_lock_file(
    lock_file: Path,
    target: Path,
    timeout_seconds: float,
    *,
    error_cls: type[Exception] = WorkspaceError,
) -> int:
    """Acquire an OS advisory lock on *lock_file* without unlinking it; fail closed."""
    try:
        lock_file.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_CREAT | os.O_RDWR
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(str(lock_file), flags, 0o600)
    except OSError as exc:
        raise error_cls(
            f"Failed to open cross-process lock file {lock_file} for {target}: {exc}"
        ) from exc

    try:
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\0")
    except OSError as exc:
        with contextlib.suppress(OSError):
            os.close(fd)
        raise error_cls(
            f"Failed to initialize cross-process lock file {lock_file} for {target}: {exc}"
        ) from exc

    deadline = time.monotonic() + max(1.0, float(timeout_seconds))
    while True:
        try:
            if _try_os_advisory_lock(fd):
                return fd
        except OSError as exc:
            with contextlib.suppress(OSError):
                os.close(fd)
            raise error_cls(
                f"Failed to acquire cross-process advisory lock for {target}: {exc}"
            ) from exc
        if time.monotonic() >= deadline:
            with contextlib.suppress(OSError):
                os.close(fd)
            raise error_cls(
                f"Timed out waiting for cross-process lock in {target}"
            ) from None
        time.sleep(0.05)


def _release_cross_process_lock_file(fd: int | None) -> None:
    """Release an OS advisory lock fd without unlinking its backing file."""
    if fd is None:
        return
    _release_os_advisory_lock(fd)
    with contextlib.suppress(OSError):
        os.close(fd)


@contextlib.contextmanager
def workspace_git_lock(cwd: Path, *, timeout_seconds: float = 30.0) -> Iterator[None]:
    """Serialize mutating Git operations per workspace across threads and processes."""
    ws_key = os.path.normcase(os.path.realpath(str(cwd)))
    lock_file = _workspace_lock_path(ws_key)
    with _WORKSPACE_GIT_LOCK_POOL.acquire(
        ws_key,
        timeout_seconds=timeout_seconds,
        error_cls=WorkspaceError,
        label=f"workspace git lock for {cwd}",
    ):
        fd = _acquire_cross_process_lock_file(lock_file, cwd, timeout_seconds)
        try:
            yield
        finally:
            _release_cross_process_lock_file(fd)


def _run_git(
    cwd: Path,
    args: list[str],
    *,
    check: bool = True,
    text: bool = True,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[Any]:
    """Run a hardened ``git`` command with hooks disabled, per-workspace lock, and timeout."""
    effective_timeout = _resolve_git_timeout(timeout)
    cmd = [
        "git",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.autocrlf=false",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "protocol.ext.allow=never",
        "-c",
        "protocol.file.allow=user",
        "-c",
        "http.followRedirects=false",
        "-c",
        "commit.gpgsign=false",
        *args,
    ]
    subcommand = (args[0] if args else "git").strip().lower()
    lock_cm = (
        workspace_git_lock(cwd, timeout_seconds=min(30.0, effective_timeout))
        if subcommand in _MUTATING_GIT_SUBCOMMANDS
        else contextlib.nullcontext()
    )
    try:
        with lock_cm:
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
        raise WorkspaceError(
            f"Git command {subcommand!r} timed out after {effective_timeout:g}s"
        ) from exc


def url_to_path_compat(raw_path: str) -> str:
    """Decode a file:// URI path cleanly on Windows (`/C:/foo%20bar`) and POSIX."""
    decoded = unquote(raw_path)
    if os.name == "nt" and len(decoded) >= 3 and decoded[0] == "/" and decoded[2] == ":":
        return decoded[1:]
    return decoded


def _is_contained_in_roots(candidate_real: str, roots: list[str]) -> bool:
    cand_norm = os.path.normcase(candidate_real)
    for raw_root in roots:
        root_real = os.path.realpath(raw_root)
        root_norm = os.path.normcase(root_real)
        try:
            if os.path.commonpath([root_norm, cand_norm]) == root_norm:
                return True
        except ValueError:
            continue
    return False


def _enforce_local_import_root(resolved_path: Path) -> Path:
    """Enforce allowed root containment for local directory/repository imports."""
    candidate_real = os.path.realpath(str(resolved_path))
    configured_raw = os.getenv("WORKSPACE_LOCAL_IMPORT_ALLOWED_ROOTS", "").strip()
    if configured_raw:
        allowed_roots = [
            entry.strip() for entry in configured_raw.split(os.pathsep) if entry.strip()
        ]
        if not allowed_roots or not _is_contained_in_roots(candidate_real, allowed_roots):
            raise WorkspaceSecurityError(
                f"Local import path is outside WORKSPACE_LOCAL_IMPORT_ALLOWED_ROOTS: {resolved_path}"
            )
        return Path(candidate_real)

    env_name = os.getenv("ENVIRONMENT", "").strip().lower()
    factory_env = os.getenv("FACTORY_ENV", "").strip().lower()
    in_container = (
        Path("/.dockerenv").exists()
        or env_name in {"production", "prod", "staging"}
        or factory_env in {"production", "prod", "staging"}
    )
    if in_container:
        default_roots = [
            val
            for val in (
                os.getenv("WORKSPACE_ROOT", "").strip(),
                os.getenv("SANDBOX_WORKSPACE_ROOT", "").strip(),
            )
            if val
        ]
        if not default_roots or not _is_contained_in_roots(candidate_real, default_roots):
            raise WorkspaceSecurityError(
                f"Local import path is denied outside configured workspace roots: {resolved_path}"
            )
    return Path(candidate_real)


def _allow_private_git_hosts() -> bool:
    return os.getenv("WORKSPACE_GIT_ALLOW_PRIVATE_HOSTS", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def _check_ip_is_global(hostname: str, ip_str: str) -> None:
    clean_ip = ip_str.split("%", 1)[0]
    addr = ipaddress.ip_address(clean_ip)
    mapped = addr.ipv4_mapped if isinstance(addr, ipaddress.IPv6Address) else None
    if not addr.is_global or (mapped is not None and not mapped.is_global):
        raise WorkspaceSecurityError(
            f"Git remote host {hostname!r} resolves to non-global IP {ip_str!r} (SSRF protection)."
        )


def _validate_remote_git_host(hostname: str, port: int | None = None) -> None:
    """Resolve remote git host IPs and reject private/loopback/link-local addresses."""
    if _allow_private_git_hosts():
        return
    clean_host = str(hostname or "").strip().strip("[]")
    if not clean_host:
        raise WorkspaceSecurityError("Git remote URL must include a valid hostname.")
    try:
        ipaddress.ip_address(clean_host.split("%", 1)[0])
    except ValueError:
        pass
    else:
        _check_ip_is_global(clean_host, clean_host)
        return
    try:
        infos = socket.getaddrinfo(clean_host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WorkspaceSecurityError(
            f"Failed to resolve git remote host {clean_host!r}: {exc}"
        ) from exc
    if not infos:
        raise WorkspaceSecurityError(
            f"Git remote host {clean_host!r} resolved to no addresses."
        )
    for info in infos:
        sockaddr = info[4]
        if sockaddr and isinstance(sockaddr[0], str):
            _check_ip_is_global(clean_host, sockaddr[0])


def _validate_parsed_git_scheme(
    raw: str,
    parsed: Any,
    *,
    allow_file_uri: bool,
) -> tuple[str, bool]:
    if parsed.scheme.lower() not in _SAFE_GIT_SCHEMES:
        raise WorkspaceSecurityError(f"Unsupported git scheme: {parsed.scheme!r}")
    if parsed.scheme.lower() == "file":
        if not allow_file_uri:
            raise WorkspaceSecurityError(
                "file:// scheme is not allowed for git_url; use local_path instead."
            )
        if parsed.netloc and parsed.netloc.lower() not in {"", "localhost"}:
            raise WorkspaceSecurityError(
                f"Remote file:// authority is forbidden: {parsed.netloc!r}"
            )
        file_path = Path(url_to_path_compat(parsed.path))
        if not file_path.is_dir():
            raise WorkspaceError(f"Local file:// repository not found: {raw!r}")
        return str(_enforce_local_import_root(file_path.resolve())), True
    _validate_remote_git_host(parsed.hostname or "", parsed.port)
    return raw, False


def _validate_git_source(
    url_or_path: str,
    *,
    allow_file_uri: bool = True,
) -> tuple[str, bool]:
    """Validate a git source (local directory or remote URL).

    Returns ``(source, is_local_dir)``.
    """
    raw = str(url_or_path or "").strip()
    if not raw or "\x00" in raw:
        raise WorkspaceSecurityError("Git source URL or local path cannot be empty.")
    if raw.startswith("-"):
        raise WorkspaceSecurityError(f"Unsafe git source starting with '-': {raw!r}")
    if raw.lower().startswith("ext::"):
        raise WorkspaceSecurityError("Git ext:: transport is forbidden.")

    local_candidate = Path(raw)
    if local_candidate.exists():
        if not local_candidate.is_dir():
            raise WorkspaceError(f"Local workspace source is not a directory: {raw!r}")
        return str(_enforce_local_import_root(local_candidate.resolve())), True

    parsed = urlparse(raw)
    if parsed.scheme:
        return _validate_parsed_git_scheme(raw, parsed, allow_file_uri=allow_file_uri)

    # scp-style SSH remote e.g. git@github.com:org/repo.git
    if ":" in raw and "@" in raw.split(":", 1)[0] and not _DRIVE_PREFIX_RE.match(raw):
        scp_host = raw.split(":", 1)[0].split("@", 1)[1].strip()
        _validate_remote_git_host(scp_host, None)
        return raw, False

    raise WorkspaceError(f"Workspace source path or URL does not exist: {raw!r}")


def _parse_gitdir_pointer(ws_dir: Path, dot_git: Path) -> Path | None:
    """Resolve ``info/exclude`` from a ``git worktree`` ``.git`` pointer file."""
    try:
        lines = dot_git.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in lines:
        stripped = line.strip()
        if not stripped.lower().startswith("gitdir:"):
            continue
        raw_target = stripped.split(":", 1)[1].strip()
        if not raw_target:
            return None
        target_path = Path(raw_target)
        gitdir = (target_path if target_path.is_absolute() else (ws_dir / target_path)).resolve()
        commondir_file = gitdir / "commondir"
        if commondir_file.is_file():
            raw_common = commondir_file.read_text(encoding="utf-8", errors="replace").strip()
            if raw_common:
                common_path = Path(raw_common)
                common_dir = (
                    common_path if common_path.is_absolute() else (gitdir / common_path)
                ).resolve()
                return common_dir / "info" / "exclude"
        return gitdir / "info" / "exclude"
    return None


def _resolve_git_exclude_path(ws_dir: Path) -> Path:
    """Resolve ``info/exclude`` for both standard ``.git/`` dirs and linked worktrees."""
    dot_git = ws_dir / ".git"
    if not dot_git.is_file():
        return dot_git / "info" / "exclude"
    with contextlib.suppress(WorkspaceError, OSError):
        proc = _run_git(ws_dir, ["rev-parse", "--git-path", "info/exclude"], check=False)
        raw_out = str(proc.stdout or "").strip()
        if proc.returncode == 0 and raw_out:
            candidate = Path(raw_out)
            return (candidate if candidate.is_absolute() else (ws_dir / candidate)).resolve()
    parsed = _parse_gitdir_pointer(ws_dir, dot_git)
    if parsed is not None:
        return parsed
    raise WorkspaceError(f"Invalid git worktree pointer file: {dot_git}")


def _write_git_exclude(ws_dir: Path) -> None:
    dot_git = ws_dir / ".git"
    exclude_path = _resolve_git_exclude_path(ws_dir)
    exclude_path.parent.mkdir(parents=True, exist_ok=True)
    lock_cm = (
        workspace_git_lock(exclude_path.parent)
        if dot_git.is_file()
        else contextlib.nullcontext()
    )
    with lock_cm:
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
