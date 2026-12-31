"""Catalog, archive upload, exception types, and store protocol for Knowledge Lake packs."""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import stat
import tempfile
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

from .knowledge_pack_importer import preview_pack, strip_document_bodies

PARSER_VERSION = "v1"
TOKENIZER_VERSION = "v1"
POLICY_VERSION = "v1"
VALID_SCOPES = frozenset({"organization", "project"})
MAX_PACK_ARCHIVE_BYTES = 10 * 1024 * 1024
MAX_PACK_EXTRACTED_BYTES = 25 * 1024 * 1024
MAX_PACK_ARCHIVE_FILES = 200
_VALID_PACK_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


class KnowledgePackError(Exception):
    """Base domain error for Knowledge Lake pack operations."""


class PackValidationError(KnowledgePackError):
    """Raised when a pack fails path, schema, or content validation."""

    def __init__(self, message: str, *, errors: list[dict[str, str]] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or []


class IdempotencyConflictError(KnowledgePackError):
    """Raised when an idempotency key is reused with different inputs (KL-03)."""


class LabelConflictError(KnowledgePackError):
    """Raised when changed bytes reuse an already-published release label (KL-04)."""


class GenerationConflictError(KnowledgePackError):
    """Raised when expected_generation is stale due to a concurrent publish (KL-07)."""


class DigestMismatchError(KnowledgePackError):
    """Raised when candidate_digest does not match the previewed/staged digest."""


class NotFoundError(KnowledgePackError):
    """Raised when a requested pack, import, revision, or snapshot is missing."""


class InvalidStateError(KnowledgePackError):
    """Raised when an operation is invalid for the current revision/import state."""


def make_pack_key(scope: str, owner: str, pack_id: str) -> str:
    norm_scope = str(scope or "").strip().lower()
    if norm_scope not in VALID_SCOPES:
        raise PackValidationError(f"Unsupported scope '{scope}'; expected organization or project")
    norm_owner = str(owner or "").strip() or "default"
    norm_pack = str(pack_id or "").strip()
    if not norm_pack or "/" in norm_pack or "\\" in norm_pack or ".." in norm_pack:
        raise PackValidationError(f"Invalid pack_id '{pack_id}'")
    return f"{norm_scope}/{norm_owner}/{norm_pack}"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _make_doc_version_id(pack_key: str, logical_doc_id: str, normalized_sha256: str) -> str:
    digest = _sha256_text(f"{pack_key}|{logical_doc_id}|{normalized_sha256}")[:24]
    return f"kdoc_{digest}"


def _make_chunk_id(doc_version_id: str, seq: int) -> str:
    return f"kchk_{doc_version_id}_{seq:04d}"


def _make_job_id(
    revision_id: str,
    doc_version_id: str | None,
    target_store: str,
    operation: str,
    index_profile: str = "default",
) -> str:
    raw = f"{revision_id}|{doc_version_id or 'REV'}|{target_store}|{operation}|{index_profile}"
    return f"kjob_{_sha256_text(raw)[:24]}"


def _catalog_roots(
    catalog_dir: str | Path,
    extra_catalog_dirs: list[str | Path] | tuple[str | Path, ...] | None = None,
) -> list[tuple[Path, str]]:
    roots: list[tuple[Path, str]] = [(Path(catalog_dir), "builtin")]
    for extra in extra_catalog_dirs or ():
        s = str(extra or "").strip()
        if s:
            roots.append((Path(s), "custom"))
    return roots


def resolve_registered_pack_dir(
    catalog_dir: str | Path,
    pack_name: str,
    *,
    extra_catalog_dirs: list[str | Path] | tuple[str | Path, ...] | None = None,
) -> Path:
    """Resolve *pack_name* strictly inside registered catalog dirs (custom overrides builtin)."""
    name = str(pack_name or "").strip()
    if not name or "/" in name or "\\" in name or ".." in name or name.startswith("."):
        raise PackValidationError(f"Invalid registered pack name '{pack_name}'")
    roots = _catalog_roots(catalog_dir, extra_catalog_dirs)
    # Check custom directories first so uploaded packs can override/extend built-ins cleanly.
    for root, _source in reversed(roots):
        if not root.exists() or not root.is_dir():
            continue
        base_real = os.path.realpath(str(root))
        cand_real = os.path.realpath(os.path.join(base_real, name))
        if not cand_real.startswith(base_real + os.sep):
            raise PackValidationError(f"Pack name '{pack_name}' escapes registered catalog")
        candidate = Path(cand_real)
        if candidate.is_dir() and (candidate / "manifest.json").is_file():
            return candidate
    if not any(r.exists() and r.is_dir() for r, _ in roots):
        raise NotFoundError(f"Knowledge pack catalog directory not found: {catalog_dir}")
    raise NotFoundError(f"Registered pack '{pack_name}' not found")


def list_registered_packs(
    catalog_dir: str | Path,
    *,
    extra_catalog_dirs: list[str | Path] | tuple[str | Path, ...] | None = None,
) -> list[dict[str, Any]]:
    """List valid pack directories across builtin + custom catalog dirs (offline metadata only)."""
    by_id: dict[str, dict[str, Any]] = {}
    for base, source in _catalog_roots(catalog_dir, extra_catalog_dirs):
        if not base.exists() or not base.is_dir():
            continue
        for child in sorted(base.iterdir(), key=lambda p: p.name):
            if not child.is_dir() or child.is_symlink():
                continue
            if not (child / "manifest.json").is_file():
                continue
            report = preview_pack(child)
            by_id[report["pack_id"]] = {
                "pack_id": report["pack_id"],
                "version": report["version"],
                "release_status": report["release_status"],
                "eligible_count": report["eligible_count"],
                "total_raw_bytes": report["total_raw_bytes"],
                "candidate_digest": report["candidate_digest"],
                "valid": report["valid"],
                "error_count": len(report["validation_errors"]),
                "source": source,
            }
    return [by_id[k] for k in sorted(by_id)]


def _extract_pack_zip(archive_bytes: bytes, stage_root: Path) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(archive_bytes), "r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_PACK_ARCHIVE_FILES:
                raise PackValidationError(
                    f"Pack archive exceeds maximum file count ({MAX_PACK_ARCHIVE_FILES})"
                )
            total_uncompressed = 0
            for info in infos:
                total_uncompressed = _extract_pack_zip_entry(
                    zf, info, stage_root, total_uncompressed
                )
    except zipfile.BadZipFile as exc:
        raise PackValidationError("Invalid ZIP archive") from exc


def _validate_pack_zip_entry(info: zipfile.ZipInfo) -> str:
    raw_name = info.filename.replace("\\", "/")
    if (
        not raw_name
        or raw_name.startswith("/")
        or ":" in raw_name.split("/", 1)[0]
        or ".." in raw_name.split("/")
    ):
        raise PackValidationError(f"Unsafe path in pack archive: {info.filename}")
    mode = (info.external_attr >> 16) & 0o170000
    if mode == stat.S_IFLNK:
        raise PackValidationError(
            f"Symlinks are forbidden in pack archives: {info.filename}"
        )
    return raw_name


def _extract_pack_zip_entry(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    stage_root: Path,
    total_uncompressed: int,
) -> int:
    raw_name = _validate_pack_zip_entry(info)
    if info.is_dir():
        return total_uncompressed
    next_total = total_uncompressed + int(info.file_size or 0)
    if next_total > MAX_PACK_EXTRACTED_BYTES:
        raise PackValidationError(
            f"Pack archive exceeds maximum uncompressed size of {MAX_PACK_EXTRACTED_BYTES} bytes"
        )
    stage_base = os.path.realpath(str(stage_root))
    out_str = os.path.normpath(os.path.join(stage_base, *PurePosixPath(raw_name).parts))
    if not out_str.startswith(stage_base + os.sep):
        raise PackValidationError(
            f"Archive path escapes staging directory: {info.filename}"
        )
    out_path = Path(out_str)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    parent_real = os.path.realpath(str(out_path.parent))
    if parent_real != stage_base and not parent_real.startswith(stage_base + os.sep):
        raise PackValidationError(
            f"Archive path escapes staging directory: {info.filename}"
        )
    with zf.open(info, "r") as src, out_path.open("wb") as dst:
        shutil.copyfileobj(src, dst)
    return next_total


def _resolve_candidate_pack_dir(stage_root: Path) -> Path:
    if (stage_root / "manifest.json").is_file():
        return stage_root
    subdirs = [p for p in stage_root.iterdir() if p.is_dir()]
    if len(subdirs) == 1 and (subdirs[0] / "manifest.json").is_file():
        return subdirs[0]
    raise PackValidationError(
        "Pack archive must contain manifest.json at root or top-level folder"
    )


def _install_validated_pack(candidate_dir: Path, dest_root: Path, chosen_name: str) -> None:
    if not _VALID_PACK_NAME_RE.fullmatch(chosen_name) or ".." in chosen_name:
        raise PackValidationError(f"Invalid pack ID '{chosen_name}'")
    dest_base = os.path.realpath(str(dest_root))
    final_str = os.path.normpath(os.path.join(dest_base, chosen_name))
    if not final_str.startswith(dest_base + os.sep):
        raise PackValidationError(f"Pack destination escapes catalog: '{chosen_name}'")
    backup_str: str | None = None
    if os.path.exists(final_str):
        backup_str = os.path.join(dest_base, f".bak_{uuid.uuid4().hex}")
        shutil.move(final_str, backup_str)
    try:
        shutil.move(str(candidate_dir), final_str)
    except Exception:
        if backup_str and os.path.exists(backup_str):
            shutil.move(backup_str, final_str)
        raise
    if backup_str and os.path.exists(backup_str):
        shutil.rmtree(backup_str, ignore_errors=True)


def upload_pack_archive(
    archive_bytes: bytes,
    target_dir: str | Path,
    *,
    pack_name: str | None = None,
) -> dict[str, Any]:
    """Safely extract, offline-validate, and install a custom pack ``.zip`` archive."""
    if not archive_bytes:
        raise PackValidationError("Pack archive is empty")
    if len(archive_bytes) > MAX_PACK_ARCHIVE_BYTES:
        raise PackValidationError(
            f"Pack archive exceeds maximum compressed size of {MAX_PACK_ARCHIVE_BYTES} bytes"
        )
    dest_root = Path(target_dir).resolve()
    dest_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="kpack_upload_", dir=str(dest_root)) as tmp:
        stage_root = Path(tmp)
        _extract_pack_zip(archive_bytes, stage_root)
        candidate_dir = _resolve_candidate_pack_dir(stage_root)
        report = preview_pack(candidate_dir)
        if not report.get("valid"):
            raise PackValidationError(
                "Uploaded pack failed offline validation",
                errors=report.get("validation_errors") or [],
            )
        chosen_name = str(pack_name or report.get("pack_id") or "").strip()
        _install_validated_pack(candidate_dir, dest_root, chosen_name)

    slim = strip_document_bodies(report)
    slim["pack_id"] = chosen_name
    slim["source"] = "custom"
    return slim


def _build_job_plan(
    *,
    pack_key: str,
    revision_id: str,
    doc_version_ids: list[str],
    vector_stores_enabled: dict[str, bool],
) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = []
    for doc_vid in doc_version_ids:
        for store in ("qdrant", "milvus", "neo4j"):
            enabled = bool(vector_stores_enabled.get(store, True))
            jobs.append(
                {
                    "job_id": _make_job_id(revision_id, doc_vid, store, "upsert"),
                    "pack_key": pack_key,
                    "revision_id": revision_id,
                    "doc_version_id": doc_vid,
                    "target_store": store,
                    "operation": "upsert",
                    "index_profile": "default",
                    "state": "queued" if enabled else "disabled",
                }
            )
    jobs.append(
        {
            "job_id": _make_job_id(revision_id, None, "sigma", "publish_notify"),
            "pack_key": pack_key,
            "revision_id": revision_id,
            "doc_version_id": None,
            "target_store": "sigma",
            "operation": "publish_notify",
            "index_profile": "default",
            "state": "queued",
        }
    )
    return jobs


def _store_status_summary(jobs: list[dict[str, Any]]) -> dict[str, str]:
    status: dict[str, str] = {"postgres": "ready"}
    by_store: dict[str, set[str]] = {}
    for job in jobs:
        store = str(job.get("target_store") or "")
        if store:
            by_store.setdefault(store, set()).add(str(job.get("state") or ""))
    for store in ("qdrant", "milvus", "neo4j", "sigma"):
        states = by_store.get(store, set())
        if not states or states == {"disabled"}:
            status[store] = "disabled"
        elif states == {"verified"}:
            status[store] = "verified"
        elif "dead_letter" in states or "failed" in states:
            status[store] = "failed"
        elif "queued" in states or "leased" in states:
            status[store] = "pending"
        else:
            status[store] = sorted(states)[0]
    return status


class KnowledgePackStore(Protocol):
    def get_pack(self, pack_key: str) -> dict[str, Any] | None: ...
    def get_active_documents_map(self, pack_key: str) -> dict[str, dict[str, Any]]: ...
    def get_import_by_idempotency(self, idempotency_key: str) -> dict[str, Any] | None: ...
    def get_import(self, import_id: str) -> dict[str, Any] | None: ...
    def list_jobs(
        self, *, revision_id: str | None = None, state: str | None = None
    ) -> list[dict[str, Any]]: ...
    def list_revisions(self, pack_key: str) -> list[dict[str, Any]]: ...
    def stage_pack(
        self,
        *,
        pack_key: str,
        scope: str,
        owner: str,
        pack_id: str,
        operator_id: str,
        idempotency_key: str,
        expected_generation: int,
        report: dict[str, Any],
    ) -> dict[str, Any]: ...
    def approve_import(
        self, *, import_id: str, approver_id: str, expected_digest: str
    ) -> dict[str, Any]: ...
    def publish_import(
        self,
        *,
        import_id: str,
        publisher_id: str,
        expected_generation: int,
        expected_digest: str,
        policy: str,
        vector_stores_enabled: dict[str, bool],
    ) -> dict[str, Any]: ...
    def rollback_pack(
        self,
        *,
        pack_key: str,
        target_revision_id: str,
        expected_generation: int,
        operator_id: str,
        reason: str,
    ) -> dict[str, Any]: ...
    def revoke(
        self,
        *,
        pack_key: str,
        doc_version_id: str | None,
        revision_id: str | None,
        operator_id: str,
        reason: str,
    ) -> dict[str, Any]: ...
    def create_snapshot(
        self, *, mission_id: str, project_id: str | None, scope: str, owner: str
    ) -> dict[str, Any]: ...
    def get_snapshot(self, snapshot_id: str) -> dict[str, Any] | None: ...
    def list_eligible_documents(
        self,
        *,
        scope: str,
        owner: str,
        snapshot_id: str | None = None,
        review_import_id: str | None = None,
    ) -> list[dict[str, Any]]: ...
    def resume_pending_jobs(self, *, revision_id: str | None = None) -> list[dict[str, Any]]: ...
    def claim_pending_jobs(
        self,
        *,
        worker_id: str,
        revision_id: str | None = None,
        limit: int = 50,
        max_retries: int = 5,
        lease_seconds: int = 120,
    ) -> list[dict[str, Any]]: ...
    def get_document_version(self, doc_version_id: str) -> dict[str, Any] | None: ...
    def update_job_state(
        self,
        job_id: str,
        *,
        state: str,
        verified_digest: str | None = None,
        embedding_cache_key: str | None = None,
        error_class: str | None = None,
        increment_retry: bool = False,
    ) -> dict[str, Any] | None: ...
