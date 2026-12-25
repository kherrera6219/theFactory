"""ZIP archive import/export, directory copy, and bundle excerpt helpers for workspaces."""

from __future__ import annotations

import importlib
import io
import os
import stat
import zipfile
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
    validate_workspace_rel_path,
)


def _ws_mod() -> Any:
    """Resolve the public ``orchestrator.workspace`` module for monkeypatch safety."""
    return importlib.import_module(f"{__package__}.workspace")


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


def extract_zip_into_workspace(
    archive: bytes | Path,
    ws_dir: Path,
    *,
    strip_common_prefix: bool = True,
) -> str:
    """Safely unpack a ZIP archive into *ws_dir* and return any stripped root prefix."""
    source_obj: Any = (
        io.BytesIO(archive) if isinstance(archive, (bytes, bytearray)) else Path(archive)
    )
    if not zipfile.is_zipfile(source_obj):
        raise WorkspaceError("Input is not a valid ZIP archive.")
    if isinstance(source_obj, io.BytesIO):
        source_obj.seek(0)

    total_entries = 0
    total_bytes = 0
    extracted_items: list[tuple[str, bytes]] = []

    with zipfile.ZipFile(source_obj, "r") as zf:
        infos = zf.infolist()
        if len(infos) > MAX_WORKSPACE_ENTRIES:
            raise WorkspaceSecurityError(
                f"ZIP archive exceeds entry limit ({len(infos)} > {MAX_WORKSPACE_ENTRIES})."
            )
        for info in infos:
            total_entries += 1
            unix_mode = (info.external_attr >> 16) & 0o170000
            if unix_mode == stat.S_IFLNK:
                raise WorkspaceSecurityError(
                    f"Symlink entry forbidden in ZIP archive: {info.filename!r}"
                )
            if info.is_dir():
                # Validate directory entry name against traversal too.
                _validate_zip_entry_name(info.filename)
                continue
            clean_name = _validate_zip_entry_name(info.filename)
            if info.file_size > MAX_WORKSPACE_UNCOMPRESSED_BYTES:
                raise WorkspaceSecurityError(
                    f"ZIP entry exceeds uncompressed byte limit: {info.filename!r}"
                )
            with zf.open(info, "r") as member:
                data = member.read(MAX_WORKSPACE_UNCOMPRESSED_BYTES - total_bytes + 1)
            total_bytes += len(data)
            if total_bytes > MAX_WORKSPACE_UNCOMPRESSED_BYTES:
                raise WorkspaceSecurityError(
                    "ZIP archive exceeds maximum uncompressed workspace limit."
                )
            extracted_items.append((clean_name, data))

    prefix = (
        _detect_common_root_prefix([name for name, _ in extracted_items])
        if strip_common_prefix
        else ""
    )
    for raw_rel, data in extracted_items:
        stripped_rel = (
            raw_rel[len(prefix) :] if prefix and raw_rel.startswith(prefix) else raw_rel
        )
        if not stripped_rel:
            continue
        rel_posix = validate_workspace_rel_path(stripped_rel)
        target = _ensure_contained_path(ws_dir, rel_posix)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    return prefix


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
            src_file = Path(root_str) / filename
            if src_file.is_symlink():
                raise WorkspaceSecurityError(
                    f"Symlink file forbidden in local directory import: {src_file}"
                )
            src_file_real = os.path.realpath(str(src_file))
            try:
                if os.path.commonpath([src_norm, os.path.normcase(src_file_real)]) != src_norm:
                    raise WorkspaceSecurityError(
                        f"Source file escapes import root: {src_file}"
                    )
            except ValueError as exc:
                raise WorkspaceSecurityError(
                    f"Source file escapes import root: {src_file}"
                ) from exc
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
            entry_count += 1
            if entry_count > MAX_WORKSPACE_ENTRIES:
                raise WorkspaceSecurityError("Local directory exceeds workspace entry limit.")
            data = src_file.read_bytes()
            total_bytes += len(data)
            if total_bytes > MAX_WORKSPACE_UNCOMPRESSED_BYTES:
                raise WorkspaceSecurityError("Local directory exceeds workspace byte limit.")
            rel_posix = (rel_dir / filename).as_posix()
            validate_workspace_rel_path(rel_posix)
            target = Path(dst_real).joinpath(*rel_posix.split("/"))
            target_real = os.path.realpath(str(target))
            try:
                if (
                    os.path.commonpath([dst_norm, os.path.normcase(target_real)]) != dst_norm
                    or os.path.normcase(target_real) == dst_norm
                ):
                    raise WorkspaceSecurityError(f"Escaping path rejected: {rel_posix!r}")
            except ValueError as exc:
                raise WorkspaceSecurityError(f"Escaping path rejected: {rel_posix!r}") from exc
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)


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


def export_workspace_zip_bytes(ws_dir: Path) -> bytes:
    """Export the full repository tree at branch ``HEAD`` as a ZIP archive."""
    run_git = _ws_mod()._run_git
    files_proc = run_git(ws_dir, ["ls-tree", "-r", "--name-only", "HEAD"], check=False)
    has_tree_entries = bool(str(files_proc.stdout or "").strip())
    if has_tree_entries:
        proc = run_git(ws_dir, ["archive", "--format=zip", "HEAD"], text=False)
        return bytes(proc.stdout)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED):
        pass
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
