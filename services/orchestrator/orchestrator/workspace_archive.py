"""ZIP archive import/export, directory copy, and bundle excerpt helpers for workspaces."""

from __future__ import annotations

import io
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import zipfile
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path
from typing import Any

from .workspace_git import (
    _DRIVE_PREFIX_RE,
    _SKIP_DIR_NAMES,
    MAX_WORKSPACE_ENTRIES,
    MAX_WORKSPACE_UNCOMPRESSED_BYTES,
    WORKSPACE_INTERNAL_DIR,
    WORKSPACE_META_FILENAME,
    WorkspaceError,
    WorkspaceSecurityError,
    _ensure_contained_path,
    _git_env,
    _resolve_git_timeout,
    validate_workspace_rel_path,
)

_STREAM_CHUNK_BYTES = 65_536


def _ws_mod() -> Any:
    """Resolve the public ``orchestrator.workspace`` module for monkeypatch safety."""
    from . import workspace as mod

    return mod


def _validate_zip_entry_name(raw_name: str) -> str:
    """Validate an entry name inside a ZIP archive before prefix stripping."""
    if not raw_name or "\x00" in raw_name:
        raise WorkspaceSecurityError("ZIP entry name is empty or contains NUL bytes.")
    if "\\" in raw_name or _DRIVE_PREFIX_RE.match(raw_name) or raw_name.startswith("/"):
        raise WorkspaceSecurityError(f"Unsafe ZIP entry path: {raw_name!r}")
    stripped = raw_name.rstrip("/")
    if not stripped:
        raise WorkspaceSecurityError(f"Empty ZIP directory entry: {raw_name!r}")
    parts = stripped.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise WorkspaceSecurityError(f"Traversal segment in ZIP entry: {raw_name!r}")
    if parts[0] == ".git" or WORKSPACE_META_FILENAME in parts:
        raise WorkspaceSecurityError(f"Reserved entry path forbidden in ZIP: {raw_name!r}")
    return "/".join(parts)


def _detect_common_root_prefix(file_paths: list[str]) -> str:
    """Strip single shared top-level folder prefix (matching Mission Control archive.ts)."""
    if not file_paths:
        return ""
    first_segments = {path.split("/", 1)[0] for path in file_paths if "/" in path}
    if len(first_segments) == 1 and all("/" in path for path in file_paths):
        return f"{next(iter(first_segments))}/"
    return ""


def _validate_zip_infolist(zf: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, str]]:
    infos = zf.infolist()
    if len(infos) > MAX_WORKSPACE_ENTRIES:
        raise WorkspaceSecurityError(
            f"ZIP archive exceeds entry limit ({len(infos)} > {MAX_WORKSPACE_ENTRIES})."
        )
    file_entries: list[tuple[zipfile.ZipInfo, str]] = []
    for info in infos:
        unix_mode = (info.external_attr >> 16) & 0o170000
        if unix_mode == stat.S_IFLNK:
            raise WorkspaceSecurityError(
                f"Symlink entry forbidden in ZIP archive: {info.filename!r}"
            )
        clean_name = _validate_zip_entry_name(info.filename)
        if info.is_dir():
            continue
        if info.file_size > MAX_WORKSPACE_UNCOMPRESSED_BYTES:
            raise WorkspaceSecurityError(
                f"ZIP entry exceeds uncompressed byte limit: {info.filename!r}"
            )
        file_entries.append((info, clean_name))
    return file_entries


def _stream_zip_member_to_file(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    target: Path,
    total_bytes: int,
) -> int:
    target.parent.mkdir(parents=True, exist_ok=True)
    new_total = total_bytes
    with zf.open(info, "r") as member, target.open("wb") as out:
        while True:
            remaining = MAX_WORKSPACE_UNCOMPRESSED_BYTES - new_total
            chunk = member.read(min(_STREAM_CHUNK_BYTES, remaining + 1))
            if not chunk:
                break
            new_total += len(chunk)
            if new_total > MAX_WORKSPACE_UNCOMPRESSED_BYTES:
                raise WorkspaceSecurityError(
                    "ZIP archive exceeds maximum uncompressed workspace limit."
                )
            out.write(chunk)
    return new_total


def _move_staged_files(stage_dir: Path, ws_dir: Path, rel_paths: list[str]) -> None:
    for rel_posix in rel_paths:
        src = _ensure_contained_path(stage_dir, rel_posix)
        dst = _ensure_contained_path(ws_dir, rel_posix)
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, dst)


def extract_zip_into_workspace(
    archive: bytes | Path,
    ws_dir: Path,
    *,
    strip_common_prefix: bool = True,
) -> str:
    """Safely stream-unpack a ZIP archive into *ws_dir* and return any stripped root prefix."""
    source_obj: Any = (
        io.BytesIO(archive) if isinstance(archive, (bytes, bytearray)) else Path(archive)
    )
    if not zipfile.is_zipfile(source_obj):
        raise WorkspaceError("Input is not a valid ZIP archive.")
    if isinstance(source_obj, io.BytesIO):
        source_obj.seek(0)

    ws_dir.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=".zip-stage-", dir=ws_dir.parent))
    try:
        with zipfile.ZipFile(source_obj, "r") as zf:
            file_entries = _validate_zip_infolist(zf)
            prefix = (
                _detect_common_root_prefix([name for _, name in file_entries])
                if strip_common_prefix
                else ""
            )
            total_bytes = 0
            staged_rels: list[str] = []
            for info, raw_rel in file_entries:
                stripped_rel = (
                    raw_rel[len(prefix) :] if prefix and raw_rel.startswith(prefix) else raw_rel
                )
                if not stripped_rel:
                    continue
                rel_posix = validate_workspace_rel_path(stripped_rel)
                staged_target = _ensure_contained_path(stage_dir, rel_posix)
                total_bytes = _stream_zip_member_to_file(zf, info, staged_target, total_bytes)
                staged_rels.append(rel_posix)
        _move_staged_files(stage_dir, ws_dir, staged_rels)
        return prefix
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)


def _assert_within_root(path_real: str, root_norm: str, error_msg: str) -> None:
    try:
        if os.path.commonpath([root_norm, os.path.normcase(path_real)]) != root_norm:
            raise WorkspaceSecurityError(error_msg)
    except ValueError as exc:
        raise WorkspaceSecurityError(error_msg) from exc


def _copy_single_plain_file(
    src_file: Path,
    rel_posix: str,
    src_norm: str,
    dst_real: str,
    dst_norm: str,
    total_bytes: int,
) -> int:
    if src_file.is_symlink():
        raise WorkspaceSecurityError(
            f"Symlink file forbidden in local directory import: {src_file}"
        )
    _assert_within_root(
        os.path.realpath(str(src_file)),
        src_norm,
        f"Source file escapes import root: {src_file}",
    )
    file_stat = src_file.lstat()
    if stat.S_ISLNK(file_stat.st_mode) or not stat.S_ISREG(file_stat.st_mode):
        raise WorkspaceSecurityError(
            f"Non-regular file forbidden in local directory import: {src_file}"
        )
    if (
        file_stat.st_size > MAX_WORKSPACE_UNCOMPRESSED_BYTES
        or total_bytes + file_stat.st_size > MAX_WORKSPACE_UNCOMPRESSED_BYTES
    ):
        raise WorkspaceSecurityError("Local directory exceeds workspace byte limit.")
    data = src_file.read_bytes()
    new_total = total_bytes + len(data)
    if new_total > MAX_WORKSPACE_UNCOMPRESSED_BYTES:
        raise WorkspaceSecurityError("Local directory exceeds workspace byte limit.")
    validate_workspace_rel_path(rel_posix)
    target = Path(dst_real).joinpath(*rel_posix.split("/"))
    target_real = os.path.realpath(str(target))
    _assert_within_root(target_real, dst_norm, f"Escaping path rejected: {rel_posix!r}")
    if os.path.normcase(target_real) == dst_norm:
        raise WorkspaceSecurityError(f"Escaping path rejected: {rel_posix!r}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return new_total


def copy_plain_directory(src_dir: Path, dst_dir: Path) -> None:
    """Copy a local non-Git directory tree into *dst_dir* with strict containment checks."""
    src_real = os.path.realpath(str(src_dir))
    dst_real = os.path.realpath(str(dst_dir))
    src_norm = os.path.normcase(src_real)
    dst_norm = os.path.normcase(dst_real)
    entry_count = 0
    total_bytes = 0
    for root_str, dirs, files in os.walk(src_real, followlinks=False):
        dirs[:] = sorted(
            d
            for d in dirs
            if d not in _SKIP_DIR_NAMES
            and d != WORKSPACE_INTERNAL_DIR
            and not (Path(root_str) / d).is_symlink()
        )
        rel_dir = Path(root_str).relative_to(Path(src_real))
        for filename in sorted(files):
            if filename == WORKSPACE_META_FILENAME:
                continue
            entry_count += 1
            if entry_count > MAX_WORKSPACE_ENTRIES:
                raise WorkspaceSecurityError("Local directory exceeds workspace entry limit.")
            total_bytes = _copy_single_plain_file(
                Path(root_str) / filename,
                (rel_dir / filename).as_posix(),
                src_norm,
                dst_real,
                dst_norm,
                total_bytes,
            )


def verify_no_escaping_symlinks(ws_dir: Path) -> None:
    """Ensure no symlink inside *ws_dir* resolves outside the workspace root."""
    ws_resolved = ws_dir.resolve()
    for root_str, dirs, files in os.walk(ws_dir, followlinks=False):
        if ".git" in dirs:
            dirs.remove(".git")
        for name in list(dirs) + list(files):
            candidate = Path(root_str) / name
            if candidate.is_symlink():
                resolved = candidate.resolve()
                if ws_resolved != resolved and ws_resolved not in resolved.parents:
                    raise WorkspaceSecurityError(
                        f"Symlink escaping workspace root forbidden: {candidate}"
                    )


def iter_workspace_zip_chunks(
    ws_dir: Path,
    *,
    chunk_size: int = _STREAM_CHUNK_BYTES,
) -> Iterator[bytes]:
    """Stream the repository tree at branch ``HEAD`` as ZIP archive chunks."""
    run_git = _ws_mod()._run_git
    files_proc = run_git(ws_dir, ["ls-tree", "-r", "--name-only", "HEAD"], check=False)
    has_tree_entries = bool(str(files_proc.stdout or "").strip())
    if not has_tree_entries:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED):
            pass
        yield buf.getvalue()
        return

    cmd = [
        "git",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "protocol.ext.allow=never",
        "archive",
        "--format=zip",
        "HEAD",
    ]
    timeout_s = _resolve_git_timeout()
    proc = subprocess.Popen(
        cmd,
        cwd=str(ws_dir),
        env=_git_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    timed_out = threading.Event()

    def _on_timeout() -> None:
        timed_out.set()
        with suppress(OSError):
            proc.kill()

    timer = threading.Timer(timeout_s, _on_timeout)
    timer.daemon = True
    timer.start()
    try:
        assert proc.stdout is not None
        while True:
            chunk = proc.stdout.read(max(1024, int(chunk_size)))
            if not chunk:
                break
            yield chunk
        rc = proc.wait(timeout=5.0)
        if timed_out.is_set():
            raise WorkspaceError(f"Git command 'archive' timed out after {timeout_s:g}s")
        if rc != 0:
            err = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
            raise WorkspaceError(f"git archive failed (rc={rc}): {err.strip()}")
    finally:
        timer.cancel()
        if proc.stdout is not None:
            with suppress(OSError):
                proc.stdout.close()
        if proc.stderr is not None:
            with suppress(OSError):
                proc.stderr.close()
        if proc.poll() is None:
            with suppress(OSError):
                proc.kill()
            with suppress(subprocess.TimeoutExpired, OSError):
                proc.wait(timeout=5.0)


def export_workspace_zip_bytes(
    ws_dir: Path,
    *,
    max_bytes: int = MAX_WORKSPACE_UNCOMPRESSED_BYTES,
) -> bytes:
    """Export the full repository tree at branch ``HEAD`` as bounded ZIP bytes."""
    total = 0
    buf = io.BytesIO()
    for chunk in iter_workspace_zip_chunks(ws_dir):
        total += len(chunk)
        if total > max_bytes:
            raise WorkspaceSecurityError(
                "Workspace ZIP export exceeds maximum byte limit."
            )
        buf.write(chunk)
    return buf.getvalue()


def build_source_bundle_excerpt(
    ws: Any,
    *,
    max_chars: int = 80_000,
    selected_paths: list[str] | None = None,
) -> str:
    """Build a bounded ``## FILE <path>`` text bundle from workspace files for LLM prompts."""
    entries = ws.list_files()
    allowed = set(selected_paths) if selected_paths else None
    chunks: list[str] = []
    used = 0
    for entry in entries:
        rel_path = entry["path"]
        if allowed is not None and rel_path not in allowed:
            continue
        if "__pycache__" in Path(rel_path).parts or rel_path.endswith((".pyc", ".pyo")):
            continue
        try:
            content = ws.read_file(rel_path)
        except (OSError, WorkspaceError):
            continue
        if "\x00" in content:
            continue
        block = f"## FILE {rel_path}\n{content.rstrip()}\n\n"
        if used + len(block) > max_chars:
            remaining = max(0, max_chars - used)
            if remaining > 64:
                chunks.append(block[:remaining] + "\n...[truncated]\n")
            break
        chunks.append(block)
        used += len(block)
    return "".join(chunks)
