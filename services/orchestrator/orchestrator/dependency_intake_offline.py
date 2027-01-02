"""Offline dependency intake and read-only ``/deps:ro`` bundle staging (Phase 04.2).

Validates approved HTTPS registry sources, enforces locked versions and
``sha256:<64 hex>`` digests, enforces per-artifact and bundle size caps,
forbids project-code or lifecycle-hook execution (``no_scripts=True``), and
writes/verifies a content-hashed ``intake-manifest.json`` compatible with
``dependency_provisioner_shared_cache.py``.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import secrets
import stat
import urllib.parse
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .dependency_provisioner_shared_cache import (
    compute_manifest_bundle_sha256,
    resolve_shared_manifest_cache_dir,
)

INTAKE_MANIFEST_FILENAME = "intake-manifest.json"
INTAKE_MANIFEST_SCHEMA_VERSION = "1.0.0"

DEFAULT_MAX_ARTIFACT_BYTES = 64 * 1024 * 1024
DEFAULT_MAX_BUNDLE_BYTES = 256 * 1024 * 1024
DEFAULT_MAX_ARTIFACTS = 256
_MAX_MANIFEST_BYTES = 1 * 1024 * 1024

APPROVED_OFFLINE_REGISTRIES: frozenset[str] = frozenset(
    {
        "pypi.org",
        "files.pythonhosted.org",
        "registry.npmjs.org",
        "crates.io",
        "static.crates.io",
        "proxy.golang.org",
        "sum.golang.org",
        "repo.maven.apache.org",
        "api.nuget.org",
        "rubygems.org",
    }
)

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_LOCKED_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_FORBIDDEN_VERSION_TOKENS: tuple[str, ...] = ("latest", "next", "canary", "main", "master", "head")
_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+@~-]{0,199}$")
_RESERVED_DOS_NAMES: frozenset[str] = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        "conin$",
        "conout$",
        "clock$",
        *(f"com{i}" for i in range(0, 10)),
        "com\u00b9",
        "com\u00b2",
        "com\u00b3",
        *(f"lpt{i}" for i in range(0, 10)),
        "lpt\u00b9",
        "lpt\u00b2",
        "lpt\u00b3",
    }
)
_ENCODED_TRAVERSAL_TOKENS: tuple[str, ...] = ("%2e", "%2f", "%5c")


class IntakePolicyError(ValueError):
    """Raised when an offline dependency artifact or staged bundle violates policy."""


@dataclass(frozen=True, slots=True)
class OfflineArtifactSpec:
    """Declarative specification for one locked, digest-pinned dependency artifact."""

    name: str
    version: str
    ecosystem: str
    source_url: str
    sha256_digest: str
    size_bytes: int
    filename: str


@dataclass(frozen=True, slots=True)
class StagedIntakeManifest:
    """Verified read-only ``/deps:ro`` intake bundle manifest."""

    schema_version: str
    language: str
    data_classification: str
    bundle_sha256: str
    total_bytes: int
    no_scripts: bool
    staging_dir: Path
    artifacts: tuple[OfflineArtifactSpec, ...]
    manifest_sha256: str

    def to_payload(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "language": self.language,
            "data_classification": self.data_classification,
            "bundle_sha256": self.bundle_sha256,
            "total_bytes": self.total_bytes,
            "no_scripts": self.no_scripts,
            "artifacts": [
                {
                    "name": item.name,
                    "version": item.version,
                    "ecosystem": item.ecosystem,
                    "source_url": item.source_url,
                    "sha256_digest": item.sha256_digest,
                    "size_bytes": item.size_bytes,
                    "filename": item.filename,
                }
                for item in self.artifacts
            ],
        }


def _compute_sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


_FILE_ATTRIBUTE_REPARSE_POINT = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400))


def _is_link_or_reparse_point(path: Path, lstat_info: os.stat_result | None = None) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(os.path, "isjunction", None)
    if callable(is_junction) and bool(is_junction(path)):
        return True
    if lstat_info is None:
        try:
            lstat_info = os.lstat(path)
        except OSError:
            return False
    if stat.S_ISLNK(lstat_info.st_mode):
        return True
    attrs = int(getattr(lstat_info, "st_file_attributes", 0))
    return bool(attrs & _FILE_ATTRIBUTE_REPARSE_POINT)


def _compute_file_sha256(
    path: Path,
    *,
    expected_size: int,
    max_artifact_bytes: int,
    label: str = "staged artifact",
) -> tuple[str, int]:
    max_read = min(expected_size, max_artifact_bytes)
    fd = _open_regular_nofollow(path, label)
    try:
        st = os.fstat(fd)
        _verify_expected_size(path.name, st.st_size, expected_size, max_artifact_bytes)
        digest = hashlib.sha256()
        total = 0
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            while True:
                remaining = max_read - total
                chunk = handle.read(min(65536, remaining + 1))
                if not chunk:
                    break
                total += len(chunk)
                if total > max_read:
                    raise IntakePolicyError(
                        f"Artifact {path.name!r} exceeded expected size {max_read} while verifying"
                    )
                digest.update(chunk)
    finally:
        if fd >= 0:
            os.close(fd)
    return digest.hexdigest(), total


def _compute_manifest_sha256(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{_compute_sha256_hex(canonical)}"


def _reject_ip_hostname(hostname: str) -> None:
    stripped = hostname.strip("[]")
    try:
        ipaddress.ip_address(stripped)
    except ValueError:
        return
    raise IntakePolicyError(f"IP literal hosts are forbidden in dependency URLs: {hostname!r}")


def _validate_url_path(path: str, url: str) -> None:
    if not path or path == "/":
        raise IntakePolicyError(f"Dependency source_url must include an artifact path: {url!r}")
    lowered_path = path.lower()
    if any(tok in lowered_path for tok in _ENCODED_TRAVERSAL_TOKENS):
        raise IntakePolicyError(
            f"Percent-encoded path separator or dot forbidden in source_url: {url!r}"
        )
    if ".." in path.split("/"):
        raise IntakePolicyError(f"Path traversal forbidden in source_url: {url!r}")


def _validate_url_host(hostname: str) -> None:
    if hostname.endswith("."):
        raise IntakePolicyError(
            f"Trailing dot forbidden in dependency registry host: {hostname!r}"
        )
    _reject_ip_hostname(hostname)
    if hostname not in APPROVED_OFFLINE_REGISTRIES:
        raise IntakePolicyError(f"Unapproved dependency registry host: {hostname!r}")


def validate_source_url(url: str) -> str:
    """Validate that *url* targets an approved registry over strict HTTPS."""
    if not isinstance(url, str) or not url:
        raise IntakePolicyError("Dependency source_url must be a non-empty string")
    if any(ord(ch) <= 32 or ord(ch) == 127 for ch in url) or "\\" in url:
        raise IntakePolicyError(f"Unsafe characters in dependency source_url: {url!r}")
    try:
        parsed = urllib.parse.urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise IntakePolicyError(f"Malformed dependency source_url: {url!r}") from exc
    if parsed.scheme.lower() != "https":
        raise IntakePolicyError(f"Only HTTPS dependency sources are allowed: {url!r}")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise IntakePolicyError(f"Embedded credentials are forbidden in source_url: {url!r}")
    if port is not None:
        raise IntakePolicyError(f"Explicit ports are forbidden in source_url: {url!r}")
    if parsed.query or parsed.fragment or "?" in url or "#" in url:
        raise IntakePolicyError(f"Query strings and fragments are forbidden in source_url: {url!r}")
    _validate_url_host((parsed.hostname or "").lower())
    _validate_url_path(parsed.path, url)
    return url


def _validate_safe_filename(filename: str) -> None:
    if not isinstance(filename, str) or not _SAFE_FILENAME_RE.fullmatch(filename):
        raise IntakePolicyError(f"Unsafe artifact filename: {filename!r}")
    if "/" in filename or "\\" in filename or ":" in filename or ".." in filename:
        raise IntakePolicyError(f"Artifact filename must be a plain basename: {filename!r}")
    if filename.endswith(".") or filename.endswith(" "):
        raise IntakePolicyError(f"Artifact filename must not end with dot or space: {filename!r}")
    stem = filename.split(".", 1)[0].rstrip(" .").lower()
    if stem in _RESERVED_DOS_NAMES:
        raise IntakePolicyError(f"Reserved DOS device filename forbidden: {filename!r}")


def _validate_locked_version(version: str) -> None:
    if not isinstance(version, str) or not _LOCKED_VERSION_RE.fullmatch(version):
        raise IntakePolicyError(f"Dependency version must be strictly locked: {version!r}")
    if version.lower() in _FORBIDDEN_VERSION_TOKENS:
        raise IntakePolicyError(f"Floating dependency version tag forbidden: {version!r}")


def validate_artifact_spec(
    spec: OfflineArtifactSpec,
    *,
    max_artifact_bytes: int = DEFAULT_MAX_ARTIFACT_BYTES,
) -> None:
    """Fail-closed validation of a single offline dependency artifact spec."""
    if not spec.name or not isinstance(spec.name, str):
        raise IntakePolicyError("Artifact name must be non-empty")
    if not spec.ecosystem or not isinstance(spec.ecosystem, str):
        raise IntakePolicyError("Artifact ecosystem must be non-empty")
    _validate_locked_version(spec.version)
    validate_source_url(spec.source_url)
    if not isinstance(spec.sha256_digest, str) or not _SHA256_RE.fullmatch(spec.sha256_digest):
        raise IntakePolicyError(
            f"Artifact {spec.name!r} requires sha256:<64 lowercase hex>, got {spec.sha256_digest!r}"
        )
    if isinstance(spec.size_bytes, bool) or not isinstance(spec.size_bytes, int):
        raise IntakePolicyError(f"Artifact {spec.name!r} size_bytes must be an integer")
    if not (1 <= spec.size_bytes <= max_artifact_bytes):
        raise IntakePolicyError(
            f"Artifact {spec.name!r} size {spec.size_bytes} exceeds cap {max_artifact_bytes}"
        )
    _validate_safe_filename(spec.filename)


def _enforce_no_scripts(*, no_scripts: bool, allow_scripts: bool) -> None:
    if allow_scripts or not no_scripts:
        raise IntakePolicyError(
            "Lifecycle hooks and project-code execution are forbidden during offline intake"
        )


def _ensure_not_symlink_dir(path: Path, label: str) -> None:
    if _is_link_or_reparse_point(path):
        raise IntakePolicyError(f"{label} must not be a symlink or reparse point: {path}")
    if not path.is_dir():
        raise IntakePolicyError(f"{label} does not exist or is not a directory: {path}")


def _verify_contained_regular_file(root: Path, filename: str, label: str) -> Path:
    _validate_safe_filename(filename)
    if _is_link_or_reparse_point(root):
        raise IntakePolicyError(
            f"{label} root directory must not be a symlink or reparse point: {root}"
        )
    candidate = root / filename
    try:
        lstat_info = os.lstat(candidate)
    except OSError as exc:
        raise IntakePolicyError(f"Missing {label} artifact {filename!r}: {exc}") from exc
    if _is_link_or_reparse_point(candidate, lstat_info) or not stat.S_ISREG(lstat_info.st_mode):
        raise IntakePolicyError(
            f"{label} artifact {filename!r} must be a regular non-symlink, non-reparse file"
        )
    if lstat_info.st_nlink > 1:
        raise IntakePolicyError(f"{label} artifact {filename!r} must not be a hardlink")
    root_real = Path(os.path.realpath(str(root)))
    cand_real = Path(os.path.realpath(str(candidate)))
    if cand_real.parent != root_real:
        raise IntakePolicyError(f"{label} artifact {filename!r} escapes root directory")
    return candidate


def _clear_readonly_for_replace(dest: Path) -> None:
    if dest.exists() and not dest.is_symlink():
        try:
            os.chmod(dest, stat.S_IREAD | stat.S_IWRITE)
        except OSError:
            pass


def _open_regular_nofollow(path: Path, label: str) -> int:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError as exc:
        raise IntakePolicyError(f"Failed to open {label} {path.name!r}: {exc}") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise IntakePolicyError(f"{label} {path.name!r} must be a regular file")
        if st.st_nlink > 1:
            raise IntakePolicyError(f"{label} {path.name!r} must not be a hardlink")
    except Exception:
        os.close(fd)
        raise
    return fd


def _atomic_write_temp_path(directory: Path, name: str) -> Path:
    return directory / f".{name}.{os.getpid()}.{secrets.token_hex(8)}.tmp"


def _verify_expected_size(name: str, actual: int, expected: int, cap: int) -> None:
    if actual > cap:
        raise IntakePolicyError(f"Artifact {name!r} size {actual} exceeds cap {cap}")
    if actual != expected:
        raise IntakePolicyError(
            f"Artifact {name!r} size mismatch: expected {expected}, got {actual}"
        )


def _stream_fd_to_temp(
    src_fd: int,
    tmp_dest: Path,
    *,
    name: str,
    expected_size: int,
    max_artifact_bytes: int,
) -> tuple[str, int]:
    digest = hashlib.sha256()
    actual_size = 0
    tmp_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    tmp_fd = os.open(str(tmp_dest), tmp_flags, 0o600)
    with os.fdopen(src_fd, "rb") as src_fh, os.fdopen(tmp_fd, "wb") as dst_fh:
        while True:
            chunk = src_fh.read(65536)
            if not chunk:
                break
            actual_size += len(chunk)
            if actual_size > expected_size or actual_size > max_artifact_bytes:
                raise IntakePolicyError(
                    f"Artifact {name!r} exceeded expected size {expected_size} while streaming"
                )
            digest.update(chunk)
            dst_fh.write(chunk)
        dst_fh.flush()
        os.fsync(dst_fh.fileno())
    return f"sha256:{digest.hexdigest()}", actual_size


def _stream_copy_and_verify(
    src: Path,
    dest: Path,
    *,
    expected_size: int,
    expected_digest: str,
    max_artifact_bytes: int,
    label: str,
) -> None:
    if dest.is_symlink():
        raise IntakePolicyError(f"Staging destination is a symlink: {dest}")
    tmp_dest = _atomic_write_temp_path(dest.parent, dest.name)
    src_fd = _open_regular_nofollow(src, label)
    try:
        st = os.fstat(src_fd)
        _verify_expected_size(dest.name, st.st_size, expected_size, max_artifact_bytes)
        owned_fd = src_fd
        src_fd = -1
        actual_digest, actual_size = _stream_fd_to_temp(
            owned_fd,
            tmp_dest,
            name=dest.name,
            expected_size=expected_size,
            max_artifact_bytes=max_artifact_bytes,
        )
        _verify_expected_size(dest.name, actual_size, expected_size, max_artifact_bytes)
        if actual_digest != expected_digest:
            raise IntakePolicyError(
                f"Artifact {dest.name!r} digest mismatch: expected {expected_digest}, got {actual_digest}"
            )
        _clear_readonly_for_replace(dest)
        os.replace(tmp_dest, dest)
    finally:
        if src_fd >= 0:
            os.close(src_fd)
        tmp_dest.unlink(missing_ok=True)
    with_ro_mode = stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH
    try:
        os.chmod(dest, with_ro_mode)
    except OSError:
        pass


def _validate_artifact_collection(
    artifacts: Sequence[OfflineArtifactSpec],
    *,
    max_artifact_bytes: int,
    max_bundle_bytes: int,
    max_artifacts: int,
) -> int:
    if not artifacts:
        raise IntakePolicyError("Offline intake requires at least one artifact")
    if len(artifacts) > max_artifacts:
        raise IntakePolicyError(f"Artifact count {len(artifacts)} exceeds cap {max_artifacts}")
    seen: set[str] = set()
    total_bytes = 0
    for spec in artifacts:
        validate_artifact_spec(spec, max_artifact_bytes=max_artifact_bytes)
        lowered = spec.filename.lower()
        if lowered in seen:
            raise IntakePolicyError(f"Duplicate artifact filename (case-insensitive): {spec.filename!r}")
        seen.add(lowered)
        total_bytes += spec.size_bytes
    if total_bytes > max_bundle_bytes:
        raise IntakePolicyError(f"Bundle size {total_bytes} exceeds cap {max_bundle_bytes}")
    return total_bytes


def stage_offline_dependencies(
    *,
    ws_dir: Path,
    manifests: list[str],
    source_dir: Path,
    dep_cache_root: Path,
    artifacts: Sequence[OfflineArtifactSpec],
    inferred_lang: str,
    data_classification: str = "TIER_1_INTERNAL",
    declared_dependencies: Iterable[str] = (),
    max_artifact_bytes: int = DEFAULT_MAX_ARTIFACT_BYTES,
    max_bundle_bytes: int = DEFAULT_MAX_BUNDLE_BYTES,
    max_artifacts: int = DEFAULT_MAX_ARTIFACTS,
    no_scripts: bool = True,
    allow_scripts: bool = False,
) -> StagedIntakeManifest:
    """Verify and stage locked artifacts into a shared ``/deps:ro`` cache directory."""
    _enforce_no_scripts(no_scripts=no_scripts, allow_scripts=allow_scripts)
    _ensure_not_symlink_dir(source_dir, "source_dir")
    _ensure_not_symlink_dir(dep_cache_root, "dep_cache_root")
    total_bytes = _validate_artifact_collection(
        artifacts,
        max_artifact_bytes=max_artifact_bytes,
        max_bundle_bytes=max_bundle_bytes,
        max_artifacts=max_artifacts,
    )
    resolved = resolve_shared_manifest_cache_dir(
        ws_dir,
        manifests=manifests,
        inferred_lang=inferred_lang,
        data_classification=data_classification,
        dep_cache_root=dep_cache_root,
        declared_dependencies=declared_dependencies,
    )
    if resolved is None:
        bundle_sha = compute_manifest_bundle_sha256(
            ws_dir,
            manifests,
            inferred_lang=inferred_lang,
            data_classification=data_classification,
            declared_dependencies=[f"{a.name}=={a.version}" for a in artifacts],
        )
        if not bundle_sha:
            raise IntakePolicyError("Unable to compute shared manifest bundle digest")
        safe_lang = re.sub(r"[^a-z0-9]+", "", inferred_lang.lower())[:16] or "lang"
        staging_dir = dep_cache_root / f"shared-{safe_lang}-{bundle_sha[:24]}"
    else:
        staging_dir, bundle_sha = resolved

    if _is_link_or_reparse_point(staging_dir):
        raise IntakePolicyError(
            f"Staging directory must not be a symlink or reparse point: {staging_dir}"
        )
    staging_dir.mkdir(parents=True, exist_ok=True)
    _copy_and_verify_artifacts(
        source_dir,
        staging_dir,
        artifacts,
        max_artifact_bytes=max_artifact_bytes,
    )

    ordered = tuple(sorted(artifacts, key=lambda item: item.filename))
    unsigned = StagedIntakeManifest(
        schema_version=INTAKE_MANIFEST_SCHEMA_VERSION,
        language=inferred_lang.strip().lower(),
        data_classification=data_classification.strip().upper(),
        bundle_sha256=bundle_sha,
        total_bytes=total_bytes,
        no_scripts=True,
        staging_dir=staging_dir,
        artifacts=ordered,
        manifest_sha256="",
    )
    payload = unsigned.to_payload()
    manifest_sha = _compute_manifest_sha256(payload)
    manifest_doc = {**payload, "manifest_sha256": manifest_sha}
    manifest_path = staging_dir / INTAKE_MANIFEST_FILENAME
    tmp_path = _atomic_write_temp_path(staging_dir, INTAKE_MANIFEST_FILENAME)
    try:
        tmp_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        tmp_fd = os.open(str(tmp_path), tmp_flags, 0o600)
        with os.fdopen(tmp_fd, "wb") as handle:
            handle.write(json.dumps(manifest_doc, indent=2, sort_keys=True).encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        _clear_readonly_for_replace(manifest_path)
        os.replace(tmp_path, manifest_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    return StagedIntakeManifest(
        schema_version=unsigned.schema_version,
        language=unsigned.language,
        data_classification=unsigned.data_classification,
        bundle_sha256=bundle_sha,
        total_bytes=total_bytes,
        no_scripts=True,
        staging_dir=staging_dir,
        artifacts=ordered,
        manifest_sha256=manifest_sha,
    )


def _copy_and_verify_artifacts(
    source_dir: Path,
    staging_dir: Path,
    artifacts: Sequence[OfflineArtifactSpec],
    *,
    max_artifact_bytes: int = DEFAULT_MAX_ARTIFACT_BYTES,
) -> None:
    for spec in artifacts:
        src = _verify_contained_regular_file(source_dir, spec.filename, "source")
        dest = staging_dir / spec.filename
        _stream_copy_and_verify(
            src,
            dest,
            expected_size=spec.size_bytes,
            expected_digest=spec.sha256_digest,
            max_artifact_bytes=max_artifact_bytes,
            label="source artifact",
        )


def _parse_manifest_artifact(raw: Any) -> OfflineArtifactSpec:
    if not isinstance(raw, dict):
        raise IntakePolicyError("Manifest artifact entry must be an object")
    try:
        raw_size = raw["size_bytes"]
        if isinstance(raw_size, bool) or not isinstance(raw_size, int):
            raise IntakePolicyError(f"Artifact size_bytes must be an integer, got {raw_size!r}")
        return OfflineArtifactSpec(
            name=str(raw["name"]),
            version=str(raw["version"]),
            ecosystem=str(raw["ecosystem"]),
            source_url=str(raw["source_url"]),
            sha256_digest=str(raw["sha256_digest"]),
            size_bytes=raw_size,
            filename=str(raw["filename"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise IntakePolicyError(f"Malformed manifest artifact entry: {exc}") from exc


def _read_manifest_bytes(manifest_file: Path) -> bytes:
    fd = _open_regular_nofollow(manifest_file, "manifest")
    try:
        st = os.fstat(fd)
        if st.st_size > _MAX_MANIFEST_BYTES:
            raise IntakePolicyError(
                f"Intake manifest exceeds {_MAX_MANIFEST_BYTES} byte cap ({st.st_size})"
            )
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            data = handle.read(_MAX_MANIFEST_BYTES + 1)
    finally:
        if fd >= 0:
            os.close(fd)
    if len(data) > _MAX_MANIFEST_BYTES:
        raise IntakePolicyError(f"Intake manifest exceeds {_MAX_MANIFEST_BYTES} byte cap")
    return data


def verify_staged_intake(
    staging_dir: Path,
    *,
    max_artifact_bytes: int = DEFAULT_MAX_ARTIFACT_BYTES,
    max_bundle_bytes: int = DEFAULT_MAX_BUNDLE_BYTES,
    max_artifacts: int = DEFAULT_MAX_ARTIFACTS,
    no_scripts: bool = True,
    allow_scripts: bool = False,
) -> StagedIntakeManifest:
    """Verify an existing staged ``/deps:ro`` bundle before launching a Job VM."""
    _enforce_no_scripts(no_scripts=no_scripts, allow_scripts=allow_scripts)
    _ensure_not_symlink_dir(staging_dir, "staging_dir")
    manifest_file = _verify_contained_regular_file(
        staging_dir, INTAKE_MANIFEST_FILENAME, "manifest"
    )
    try:
        raw_doc = json.loads(_read_manifest_bytes(manifest_file).decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise IntakePolicyError(f"Failed to read {INTAKE_MANIFEST_FILENAME}: {exc}") from exc
    if not isinstance(raw_doc, dict) or raw_doc.get("no_scripts") is not True:
        raise IntakePolicyError("Intake manifest must assert no_scripts == true")
    recorded_sha = str(raw_doc.get("manifest_sha256") or "")
    body = {k: v for k, v in raw_doc.items() if k != "manifest_sha256"}
    expected_sha = _compute_manifest_sha256(body)
    if recorded_sha != expected_sha:
        raise IntakePolicyError(
            f"Intake manifest hash mismatch: recorded {recorded_sha!r} != {expected_sha!r}"
        )
    if body.get("schema_version") != INTAKE_MANIFEST_SCHEMA_VERSION:
        raise IntakePolicyError(
            f"Unsupported intake manifest schema_version: {body.get('schema_version')!r}"
        )
    raw_items = body.get("artifacts")
    if not isinstance(raw_items, list):
        raise IntakePolicyError("Intake manifest artifacts must be a list")
    artifacts = tuple(_parse_manifest_artifact(entry) for entry in raw_items)
    total_bytes = _validate_artifact_collection(
        artifacts,
        max_artifact_bytes=max_artifact_bytes,
        max_bundle_bytes=max_bundle_bytes,
        max_artifacts=max_artifacts,
    )
    recorded_total = body.get("total_bytes")
    if isinstance(recorded_total, bool) or not isinstance(recorded_total, int) or recorded_total != total_bytes:
        raise IntakePolicyError(
            f"Intake manifest total_bytes mismatch: recorded {recorded_total!r} != {total_bytes}"
        )
    expected_names = {item.filename for item in artifacts} | {INTAKE_MANIFEST_FILENAME}
    actual_entries = {entry.name for entry in staging_dir.iterdir()}
    unexpected = sorted(actual_entries - expected_names)
    if unexpected:
        raise IntakePolicyError(f"Unexpected file(s) in staged intake dir: {unexpected}")
    for spec in artifacts:
        path = _verify_contained_regular_file(staging_dir, spec.filename, "staged")
        actual_hex, actual_size = _compute_file_sha256(
            path,
            expected_size=spec.size_bytes,
            max_artifact_bytes=max_artifact_bytes,
            label="staged artifact",
        )
        if actual_size != spec.size_bytes or f"sha256:{actual_hex}" != spec.sha256_digest:
            raise IntakePolicyError(f"Staged artifact integrity check failed: {spec.filename!r}")
    return StagedIntakeManifest(
        schema_version=str(body.get("schema_version") or ""),
        language=str(body.get("language") or ""),
        data_classification=str(body.get("data_classification") or ""),
        bundle_sha256=str(body.get("bundle_sha256") or ""),
        total_bytes=total_bytes,
        no_scripts=True,
        staging_dir=staging_dir,
        artifacts=artifacts,
        manifest_sha256=recorded_sha,
    )


__all__ = [
    "APPROVED_OFFLINE_REGISTRIES",
    "DEFAULT_MAX_ARTIFACTS",
    "DEFAULT_MAX_ARTIFACT_BYTES",
    "DEFAULT_MAX_BUNDLE_BYTES",
    "INTAKE_MANIFEST_FILENAME",
    "INTAKE_MANIFEST_SCHEMA_VERSION",
    "IntakePolicyError",
    "OfflineArtifactSpec",
    "StagedIntakeManifest",
    "stage_offline_dependencies",
    "validate_artifact_spec",
    "validate_source_url",
    "verify_staged_intake",
]
