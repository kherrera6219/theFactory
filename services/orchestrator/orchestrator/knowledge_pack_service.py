"""Durable Knowledge Lake pack publication, snapshots, rollback, and scoped search.

Implements Build Step 2 of ``knowledge/INGESTION_DESIGN.md``:
- Additive storage using V015 ``knowledge_*`` tables (legacy ``mission_knowledge`` untouched).
- Transactional staging, explicit digest-bound approval, generation-guarded publish.
- Idempotency key enforcement (KL-03) and label-reuse conflict rejection (KL-04).
- Durable Postgres job queue for Qdrant, Milvus, Neo4j, and Sigma notifications (KL-08).
- Honest per-store status reporting (never falsely marks unverified vector mirrors ready, KL-10).
- Rollback preserving existing pinned mission snapshots (KL-15).
- Immediate revocation excluding revoked docs even from pinned snapshots (KL-16).
- Strictly scoped search with language-neutral inclusion (KL-11, KL-12, KL-13).
- Full structured document retrieval with zero 420-char clipping.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from .knowledge_pack_importer import (
    _tokenize,
    preview_pack,
    resolve_agent_id,
    strip_document_bodies,
)
from .storage_core import _json_to_dict, _json_to_list, _to_iso, get_connection

LOGGER = logging.getLogger(__name__)

PARSER_VERSION = "v1"
TOKENIZER_VERSION = "v1"
POLICY_VERSION = "v1"
DEFAULT_CHUNK_TARGET_CHARS = 4_000
DEFAULT_CHUNK_MAX_CHARS = 5_500
VALID_SCOPES = frozenset({"organization", "project"})
_HEADING_SPLIT_RE = re.compile(r"(?m)^(#{1,6}\s+.+)$")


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
        base = root.resolve()
        candidate = (base / name).resolve()
        if not candidate.is_relative_to(base) or candidate == base:
            raise PackValidationError(f"Pack name '{pack_name}' escapes registered catalog")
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


MAX_PACK_ARCHIVE_BYTES = 10 * 1024 * 1024
MAX_PACK_EXTRACTED_BYTES = 25 * 1024 * 1024
MAX_PACK_ARCHIVE_FILES = 200


def upload_pack_archive(
    archive_bytes: bytes,
    target_dir: str | Path,
    *,
    pack_name: str | None = None,
) -> dict[str, Any]:
    """Safely extract, offline-validate, and install a custom pack ``.zip`` archive."""
    import io
    import shutil
    import stat
    import tempfile
    import zipfile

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
        try:
            with zipfile.ZipFile(io.BytesIO(archive_bytes), "r") as zf:
                infos = zf.infolist()
                if len(infos) > MAX_PACK_ARCHIVE_FILES:
                    raise PackValidationError(
                        f"Pack archive exceeds maximum file count ({MAX_PACK_ARCHIVE_FILES})"
                    )
                total_uncompressed = 0
                for info in infos:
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
                        raise PackValidationError(f"Symlinks are forbidden in pack archives: {info.filename}")
                    if info.is_dir():
                        continue
                    total_uncompressed += int(info.file_size or 0)
                    if total_uncompressed > MAX_PACK_EXTRACTED_BYTES:
                        raise PackValidationError(
                            f"Pack archive exceeds maximum uncompressed size of {MAX_PACK_EXTRACTED_BYTES} bytes"
                        )
                    out_path = (stage_root / raw_name).resolve()
                    if not out_path.is_relative_to(stage_root.resolve()):
                        raise PackValidationError(f"Archive path escapes staging directory: {info.filename}")
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src, out_path.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
        except zipfile.BadZipFile as exc:
            raise PackValidationError("Invalid ZIP archive") from exc

        # Unwrap a single top-level folder if manifest.json lives inside it.
        candidate_dir = stage_root
        if not (candidate_dir / "manifest.json").is_file():
            subdirs = [p for p in stage_root.iterdir() if p.is_dir()]
            if len(subdirs) == 1 and (subdirs[0] / "manifest.json").is_file():
                candidate_dir = subdirs[0]
            else:
                raise PackValidationError("Pack archive must contain manifest.json at root or top-level folder")

        report = preview_pack(candidate_dir)
        if not report.get("valid"):
            raise PackValidationError(
                "Uploaded pack failed offline validation",
                errors=report.get("validation_errors") or [],
            )
        chosen_name = str(pack_name or report.get("pack_id") or "").strip()
        if (
            not chosen_name
            or "/" in chosen_name
            or "\\" in chosen_name
            or ".." in chosen_name
            or chosen_name.startswith(".")
        ):
            raise PackValidationError(f"Invalid pack ID '{chosen_name}'")
        final_dir = (dest_root / chosen_name).resolve()
        if not final_dir.is_relative_to(dest_root) or final_dir == dest_root:
            raise PackValidationError(f"Pack destination escapes catalog: '{chosen_name}'")
        backup_dir: Path | None = None
        if final_dir.exists():
            backup_dir = dest_root / f".bak_{chosen_name}_{uuid.uuid4().hex[:8]}"
            shutil.move(str(final_dir), str(backup_dir))
        try:
            shutil.move(str(candidate_dir), str(final_dir))
        except Exception:
            if backup_dir and backup_dir.exists():
                shutil.move(str(backup_dir), str(final_dir))
            raise
        if backup_dir and backup_dir.exists():
            shutil.rmtree(backup_dir, ignore_errors=True)

    slim = strip_document_bodies(report)
    slim["pack_id"] = chosen_name
    slim["source"] = "custom"
    return slim


def chunk_document_text(
    text: str,
    *,
    target_chars: int = DEFAULT_CHUNK_TARGET_CHARS,
    max_chars: int = DEFAULT_CHUNK_MAX_CHARS,
    split_on_headings: bool = True,
) -> list[dict[str, Any]]:
    """Split *text* into contiguous chunks with complete ``[0, len(text))`` coverage.

    Markdown playbooks with multiple ``## `` sections outside code fences split cleanly
    on section boundaries when ``len(text) >= 600`` (merging tiny sections), while
    shorter documents stay whole in a single chunk and exact source offsets hold.
    """
    n = len(text)
    if n == 0:
        return []

    if split_on_headings and n >= 600 and n <= target_chars:
        h2_points: list[tuple[int, str]] = []
        in_fence = False
        pos = 0
        for line in text.splitlines(keepends=True):
            stripped = line.lstrip()
            if stripped.startswith("```") or stripped.startswith("~~~"):
                in_fence = not in_fence
            elif not in_fence and re.match(r"^##\s+\S", stripped):
                h2_points.append((pos, stripped.lstrip("#").strip()))
            pos += len(line)
        if len(h2_points) >= 2:
            merged: list[tuple[int, str]] = []
            cur_start = 0
            cur_section = "root"
            first_match = _HEADING_SPLIT_RE.match(text)
            if first_match:
                cur_section = first_match.group(1).lstrip("#").strip()
            for pt_pos, pt_section in h2_points:
                if pt_pos > cur_start and (pt_pos - cur_start) >= 150:
                    merged.append((cur_start, pt_section, pt_pos, cur_section))
                    cur_start = pt_pos
                    cur_section = pt_section
                elif pt_pos == cur_start:
                    cur_section = pt_section
            if merged:
                out_chunks: list[dict[str, Any]] = []
                for seq_i, (s_i, _nxt, e_i, sec_i) in enumerate(merged):
                    part = text[s_i:e_i]
                    out_chunks.append(
                        {
                            "seq": seq_i,
                            "section_path": sec_i,
                            "char_start": s_i,
                            "char_end": e_i,
                            "chunk_text": part,
                            "text_digest": _sha256_text(part),
                            "parser_version": PARSER_VERSION,
                            "tokenizer_version": TOKENIZER_VERSION,
                        }
                    )
                if cur_start < n:
                    tail = text[cur_start:n]
                    out_chunks.append(
                        {
                            "seq": len(out_chunks),
                            "section_path": cur_section,
                            "char_start": cur_start,
                            "char_end": n,
                            "chunk_text": tail,
                            "text_digest": _sha256_text(tail),
                            "parser_version": PARSER_VERSION,
                            "tokenizer_version": TOKENIZER_VERSION,
                        }
                    )
                return out_chunks

    if n <= target_chars:
        title_match = _HEADING_SPLIT_RE.search(text)
        section = title_match.group(1).lstrip("#").strip() if title_match else "root"
        return [
            {
                "seq": 0,
                "section_path": section,
                "char_start": 0,
                "char_end": n,
                "chunk_text": text,
                "text_digest": _sha256_text(text),
                "parser_version": PARSER_VERSION,
                "tokenizer_version": TOKENIZER_VERSION,
            }
        ]

    # Collect safe split offsets at headings / blank lines outside code fences.
    split_points: list[tuple[int, str]] = []
    in_fence = False
    pos = 0
    current_section = "root"
    lines = text.splitlines(keepends=True)
    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
        elif not in_fence:
            if stripped.startswith("#") and re.match(r"^#{1,6}\s+", stripped):
                current_section = stripped.lstrip("#").strip()
                if pos > 0:
                    split_points.append((pos, current_section))
            elif stripped == "":
                if pos > 0:
                    split_points.append((pos, current_section))
        pos += len(line)

    chunks: list[dict[str, Any]] = []
    start = 0
    active_section = "root"
    # Track first heading as initial section if present at offset 0.
    first_heading = _HEADING_SPLIT_RE.match(text)
    if first_heading:
        active_section = first_heading.group(1).lstrip("#").strip()

    idx = 0
    seq = 0
    while start < n:
        if n - start <= max_chars:
            slice_text = text[start:n]
            chunks.append(
                {
                    "seq": seq,
                    "section_path": active_section,
                    "char_start": start,
                    "char_end": n,
                    "chunk_text": slice_text,
                    "text_digest": _sha256_text(slice_text),
                    "parser_version": PARSER_VERSION,
                    "tokenizer_version": TOKENIZER_VERSION,
                }
            )
            break

        best_end = -1
        best_section = active_section
        fallback_end = -1
        fallback_section = active_section
        while idx < len(split_points) and split_points[idx][0] <= start:
            idx += 1
        scan = idx
        while scan < len(split_points):
            cand_pos, cand_section = split_points[scan]
            length = cand_pos - start
            if length > max_chars:
                break
            fallback_end = cand_pos
            fallback_section = cand_section
            if length >= target_chars:
                best_end = cand_pos
                best_section = cand_section
                break
            scan += 1

        if best_end > start:
            end = best_end
            next_section = best_section
        elif fallback_end > start:
            end = fallback_end
            next_section = fallback_section
        else:
            # Forced safe cut only if no heading/paragraph break fits inside max_chars.
            end = min(n, start + max_chars)
            next_section = active_section

        slice_text = text[start:end]
        chunks.append(
            {
                "seq": seq,
                "section_path": active_section,
                "char_start": start,
                "char_end": end,
                "chunk_text": slice_text,
                "text_digest": _sha256_text(slice_text),
                "parser_version": PARSER_VERSION,
                "tokenizer_version": TOKENIZER_VERSION,
            }
        )
        start = end
        active_section = next_section
        seq += 1

    return chunks


def _rank_documents(
    docs: list[dict[str, Any]],
    *,
    query: str,
    language: str = "general",
    agent_id: str | None = None,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Deterministic weighted lexical ranking preserving language-neutral guidance."""
    q_tokens = _tokenize(query)
    if not q_tokens:
        return []
    q_unique = list(dict.fromkeys(q_tokens))
    q_phrase = " ".join(q_unique)
    resolved_agent = resolve_agent_id(agent_id) if agent_id else None
    norm_lang = str(language or "general").strip().lower() or "general"

    scored: list[tuple[float, str, dict[str, Any]]] = []
    for doc in docs:
        doc_lang = str(doc.get("language") or "general").strip().lower() or "general"
        # KL-12: language-neutral ('general') guidance stays eligible on any language mission.
        if norm_lang != "general" and doc_lang not in {"general", norm_lang}:
            continue
        title_tokens = Counter(_tokenize(str(doc.get("title") or "")))
        deliverable_tokens = Counter(_tokenize(str(doc.get("deliverable") or "")))
        library_tokens = Counter(_tokenize(f"{doc.get('library') or ''} {doc.get('source') or ''}"))
        summary_tokens = Counter(_tokenize(str(doc.get("summary") or "")))
        body_tokens = Counter(_tokenize(str(doc.get("full_text") or "")))

        score = 0.0
        for tok in q_unique:
            if title_tokens[tok]:
                score += 4.0
            if deliverable_tokens[tok]:
                score += 3.0
            if library_tokens[tok]:
                score += 2.5
            if summary_tokens[tok]:
                score += 2.5
            if body_tokens[tok]:
                score += 1.0 + min(body_tokens[tok] - 1, 3) * 0.25

        if len(q_unique) >= 2:
            title_norm = " ".join(_tokenize(str(doc.get("title") or "")))
            summary_norm = " ".join(_tokenize(str(doc.get("summary") or "")))
            if q_phrase and q_phrase in title_norm:
                score += 3.0
            elif q_phrase and q_phrase in summary_norm:
                score += 2.0

        # Metadata can reorder matching documents, never create a match.
        if score <= 0:
            continue
        agents = doc.get("agents") or []
        if resolved_agent and resolved_agent in agents:
            score += 1.5
        if norm_lang != "general" and doc_lang == norm_lang:
            score += 0.5

        scored.append((round(score, 4), str(doc.get("logical_doc_id") or ""), doc))

    scored.sort(key=lambda item: (-item[0], item[1]))
    results: list[dict[str, Any]] = []
    for score, logical_id, doc in scored[: max(1, int(top_k))]:
        results.append(
            {
                "id": logical_id,
                "doc_version_id": doc["doc_version_id"],
                "pack_key": doc["pack_key"],
                "revision_id": doc.get("revision_id"),
                "score": score,
                "language": doc.get("language", "general"),
                "title": doc.get("title", ""),
                "summary": doc.get("summary", ""),
                "deliverable": doc.get("deliverable", ""),
                "source": doc.get("source", ""),
                "url": doc.get("url", ""),
                "agents": doc.get("agents", []),
                "full_text": doc.get("full_text", ""),
                "normalized_sha256": doc.get("normalized_sha256", ""),
            }
        )
    return results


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
    def list_jobs(self, *, revision_id: str | None = None, state: str | None = None) -> list[dict[str, Any]]: ...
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


@dataclass
class InMemoryKnowledgePackStore:
    """Thread-safe in-memory store matching ``PostgresKnowledgePackStore`` semantics."""

    packs: dict[str, dict[str, Any]] = field(default_factory=dict)
    revisions: dict[str, dict[str, Any]] = field(default_factory=dict)
    documents: dict[str, dict[str, Any]] = field(default_factory=dict)
    memberships: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    chunks: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    imports: dict[str, dict[str, Any]] = field(default_factory=dict)
    idempotency_index: dict[str, str] = field(default_factory=dict)
    jobs: dict[str, dict[str, Any]] = field(default_factory=dict)
    snapshots: dict[str, dict[str, Any]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def get_pack(self, pack_key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.packs.get(pack_key)
            return dict(row) if row else None

    def get_active_documents_map(self, pack_key: str) -> dict[str, dict[str, Any]]:
        with self._lock:
            pack = self.packs.get(pack_key)
            if not pack or not pack.get("active_revision_id"):
                return {}
            rev_id = pack["active_revision_id"]
            out: dict[str, dict[str, Any]] = {}
            for mem in self.memberships.get(rev_id, []):
                doc = self.documents.get(mem["doc_version_id"])
                if doc and not doc.get("revoked"):
                    out[mem["logical_doc_id"]] = dict(doc)
            return out

    def get_import_by_idempotency(self, idempotency_key: str) -> dict[str, Any] | None:
        with self._lock:
            imp_id = self.idempotency_index.get(idempotency_key)
            row = self.imports.get(imp_id) if imp_id else None
            return dict(row) if row else None

    def get_import(self, import_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.imports.get(import_id)
            return dict(row) if row else None

    def list_revisions(self, pack_key: str) -> list[dict[str, Any]]:
        with self._lock:
            return [
                dict(r)
                for r in sorted(
                    (rev for rev in self.revisions.values() if rev["pack_key"] == pack_key),
                    key=lambda item: item["created_at"],
                    reverse=True,
                )
            ]

    def list_jobs(
        self, *, revision_id: str | None = None, state: str | None = None
    ) -> list[dict[str, Any]]:
        with self._lock:
            out: list[dict[str, Any]] = []
            for job in self.jobs.values():
                if revision_id and job["revision_id"] != revision_id:
                    continue
                if state and job["state"] != state:
                    continue
                out.append(dict(job))
            return out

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
    ) -> dict[str, Any]:
        with self._lock:
            existing_id = self.idempotency_index.get(idempotency_key)
            if existing_id:
                existing = self.imports[existing_id]
                if (
                    existing["pack_key"] != pack_key
                    or existing["candidate_digest"] != report["candidate_digest"]
                    or existing["operation"] != "stage"
                ):
                    raise IdempotencyConflictError(
                        f"Idempotency key '{idempotency_key}' already bound to different inputs"
                    )
                return {**dict(existing), "idempotent_replay": True}

            now = _now_iso()
            pack = self.packs.get(pack_key)
            if pack is None:
                pack = {
                    "pack_key": pack_key,
                    "scope": scope,
                    "owner": owner,
                    "pack_id": pack_id,
                    "active_revision_id": None,
                    "generation": 0,
                    "auth_epoch": 1,
                    "created_at": now,
                    "updated_at": now,
                }
                self.packs[pack_key] = pack

            rev_id = f"krev_{uuid.uuid4().hex[:16]}"
            revision = {
                "revision_id": rev_id,
                "pack_key": pack_key,
                "release_label": report["version"],
                "candidate_digest": report["candidate_digest"],
                "parent_revision_id": pack.get("active_revision_id"),
                "policy_version": POLICY_VERSION,
                "state": "staged",
                "editorial_json": dict(report.get("editorial") or {}),
                "approval_actor": None,
                "approved_at": None,
                "published_by": None,
                "published_at": None,
                "revoked_by": None,
                "revoked_at": None,
                "revoke_reason": None,
                "created_at": now,
            }
            self.revisions[rev_id] = revision

            members: list[dict[str, Any]] = []
            for idx, doc in enumerate(report["documents"]):
                dvid = _make_doc_version_id(pack_key, doc["id"], doc["normalized_sha256"])
                if dvid not in self.documents:
                    stored_doc = {
                        "doc_version_id": dvid,
                        "pack_key": pack_key,
                        "scope": scope,
                        "owner": owner,
                        "logical_doc_id": doc["id"],
                        "file_path": doc["file"],
                        "library": doc["library"],
                        "language": str(doc.get("language") or "general").strip().lower() or "general",
                        "title": doc["title"],
                        "summary": doc["summary"],
                        "deliverable": doc["deliverable"],
                        "source": doc["source"],
                        "url": doc["url"],
                        "agents": list(doc["agents"]),
                        "raw_bytes": doc["raw_bytes"],
                        "raw_sha256": doc["raw_sha256"],
                        "normalized_sha256": doc["normalized_sha256"],
                        "full_text": doc["text"],
                        "archive_ref": None,
                        "reuse_class": "reference",
                        "revoked": False,
                        "revoked_at": None,
                        "revoke_reason": None,
                        "metadata_json": {"agent_numbers": list(doc.get("agent_numbers") or [])},
                        "created_at": now,
                    }
                    self.documents[dvid] = stored_doc
                    self.chunks[dvid] = [
                        {
                            **chunk,
                            "chunk_id": _make_chunk_id(dvid, int(chunk["seq"])),
                            "doc_version_id": dvid,
                        }
                        for chunk in chunk_document_text(doc["text"])
                    ]
                members.append(
                    {
                        "revision_id": rev_id,
                        "logical_doc_id": doc["id"],
                        "doc_version_id": dvid,
                        "agents": list(doc["agents"]),
                        "ordinal": idx,
                    }
                )
            self.memberships[rev_id] = members

            import_id = f"kimp_{uuid.uuid4().hex[:16]}"
            imp = {
                "import_id": import_id,
                "pack_key": pack_key,
                "scope": scope,
                "owner": owner,
                "pack_id": pack_id,
                "idempotency_key": idempotency_key,
                "candidate_digest": report["candidate_digest"],
                "expected_generation": int(expected_generation),
                "operation": "stage",
                "state": "staged",
                "operator_id": operator_id,
                "revision_id": rev_id,
                "counts_json": {
                    "eligible": report["eligible_count"],
                    "excluded_unlisted": len(report.get("excluded_unlisted_files") or []),
                    "total_raw_bytes": report["total_raw_bytes"],
                },
                "diff_json": dict(report.get("diff") or {}),
                "errors_json": [],
                "budget_usd": 0.0,
                "created_at": now,
                "updated_at": now,
            }
            self.imports[import_id] = imp
            self.idempotency_index[idempotency_key] = import_id
            return {**dict(imp), "idempotent_replay": False}

    def approve_import(
        self, *, import_id: str, approver_id: str, expected_digest: str
    ) -> dict[str, Any]:
        with self._lock:
            imp = self.imports.get(import_id)
            if not imp:
                raise NotFoundError(f"Import '{import_id}' not found")
            if imp["candidate_digest"] != expected_digest:
                raise DigestMismatchError("Approval digest does not match staged candidate digest")
            if imp["state"] == "approved":
                return dict(imp)
            if imp["state"] != "staged":
                raise InvalidStateError(f"Cannot approve import in state '{imp['state']}'")
            rev = self.revisions[imp["revision_id"]]
            now = _now_iso()
            rev["state"] = "approved"
            rev["approval_actor"] = approver_id
            rev["approved_at"] = now
            imp["state"] = "approved"
            imp["updated_at"] = now
            return {**dict(imp), "approval_actor": approver_id, "approved_at": now}

    def publish_import(
        self,
        *,
        import_id: str,
        publisher_id: str,
        expected_generation: int,
        expected_digest: str,
        policy: str,
        vector_stores_enabled: dict[str, bool],
    ) -> dict[str, Any]:
        with self._lock:
            imp = self.imports.get(import_id)
            if not imp:
                raise NotFoundError(f"Import '{import_id}' not found")
            if imp["candidate_digest"] != expected_digest:
                raise DigestMismatchError("Publish digest does not match staged candidate digest")
            if imp["state"] == "published":
                rev_id = imp["revision_id"]
                jobs = [dict(j) for j in self.jobs.values() if j["revision_id"] == rev_id]
                pack = self.packs[imp["pack_key"]]
                return {
                    "import_id": import_id,
                    "pack_key": imp["pack_key"],
                    "revision_id": rev_id,
                    "generation": pack["generation"],
                    "candidate_digest": imp["candidate_digest"],
                    "policy": policy,
                    "store_status": _store_status_summary(jobs),
                    "jobs_enqueued": len(jobs),
                    "idempotent_replay": True,
                }
            if imp["state"] != "approved":
                raise InvalidStateError(
                    f"Import must be explicitly approved before publishing (state='{imp['state']}')"
                )
            pack = self.packs[imp["pack_key"]]
            if int(pack["generation"]) != int(expected_generation):
                raise GenerationConflictError(
                    f"Stale generation: expected {expected_generation}, active is {pack['generation']}"
                )
            rev = self.revisions[imp["revision_id"]]
            # KL-04: reject changed bytes reusing an already-published release label.
            for other in self.revisions.values():
                if (
                    other["pack_key"] == rev["pack_key"]
                    and other["revision_id"] != rev["revision_id"]
                    and other["release_label"] == rev["release_label"]
                    and other["state"] in {"published", "superseded", "revoked"}
                    and other["candidate_digest"] != rev["candidate_digest"]
                ):
                    raise LabelConflictError(
                        f"Release label '{rev['release_label']}' already published with different content"
                    )

            now = _now_iso()
            prior_rev_id = pack.get("active_revision_id")
            if prior_rev_id and prior_rev_id in self.revisions and prior_rev_id != rev["revision_id"]:
                if self.revisions[prior_rev_id]["state"] == "published":
                    self.revisions[prior_rev_id]["state"] = "superseded"

            rev["state"] = "published"
            rev["published_by"] = publisher_id
            rev["published_at"] = now
            pack["active_revision_id"] = rev["revision_id"]
            pack["generation"] = int(pack["generation"]) + 1
            pack["updated_at"] = now
            imp["state"] = "published"
            imp["updated_at"] = now

            doc_vids = [m["doc_version_id"] for m in self.memberships.get(rev["revision_id"], [])]
            job_rows = _build_job_plan(
                pack_key=pack["pack_key"],
                revision_id=rev["revision_id"],
                doc_version_ids=doc_vids,
                vector_stores_enabled=vector_stores_enabled,
            )
            for row in job_rows:
                row.update({"retry_count": 0, "created_at": now, "updated_at": now})
                self.jobs.setdefault(row["job_id"], row)

            return {
                "import_id": import_id,
                "pack_key": pack["pack_key"],
                "revision_id": rev["revision_id"],
                "generation": pack["generation"],
                "candidate_digest": rev["candidate_digest"],
                "policy": policy,
                "store_status": _store_status_summary(job_rows),
                "jobs_enqueued": len(job_rows),
                "idempotent_replay": False,
            }

    def rollback_pack(
        self,
        *,
        pack_key: str,
        target_revision_id: str,
        expected_generation: int,
        operator_id: str,
        reason: str,
    ) -> dict[str, Any]:
        with self._lock:
            pack = self.packs.get(pack_key)
            if not pack:
                raise NotFoundError(f"Pack '{pack_key}' not found")
            if int(pack["generation"]) != int(expected_generation):
                raise GenerationConflictError(
                    f"Stale generation: expected {expected_generation}, active is {pack['generation']}"
                )
            target = self.revisions.get(target_revision_id)
            if not target or target["pack_key"] != pack_key:
                raise NotFoundError(f"Revision '{target_revision_id}' not found in '{pack_key}'")
            if target["state"] not in {"published", "superseded"}:
                raise InvalidStateError(f"Cannot roll back to revision in state '{target['state']}'")
            prior_rev_id = pack.get("active_revision_id")
            if prior_rev_id and prior_rev_id in self.revisions and prior_rev_id != target_revision_id:
                if self.revisions[prior_rev_id]["state"] == "published":
                    self.revisions[prior_rev_id]["state"] = "superseded"
            target["state"] = "published"
            pack["active_revision_id"] = target_revision_id
            pack["generation"] = int(pack["generation"]) + 1
            pack["updated_at"] = _now_iso()
            return {
                "pack_key": pack_key,
                "active_revision_id": target_revision_id,
                "previous_revision_id": prior_rev_id,
                "generation": pack["generation"],
                "operator_id": operator_id,
                "reason": reason,
            }

    def revoke(
        self,
        *,
        pack_key: str,
        doc_version_id: str | None,
        revision_id: str | None,
        operator_id: str,
        reason: str,
    ) -> dict[str, Any]:
        if not doc_version_id and not revision_id:
            raise PackValidationError("Provide either doc_version_id or revision_id to revoke")
        with self._lock:
            pack = self.packs.get(pack_key)
            if not pack:
                raise NotFoundError(f"Pack '{pack_key}' not found")
            now = _now_iso()
            revoked_doc_ids: set[str] = set()
            if doc_version_id:
                doc = self.documents.get(doc_version_id)
                if not doc or doc["pack_key"] != pack_key:
                    raise NotFoundError(f"Document version '{doc_version_id}' not found")
                doc["revoked"] = True
                doc["revoked_at"] = now
                doc["revoke_reason"] = reason
                revoked_doc_ids.add(doc_version_id)
            if revision_id:
                rev = self.revisions.get(revision_id)
                if not rev or rev["pack_key"] != pack_key:
                    raise NotFoundError(f"Revision '{revision_id}' not found")
                rev["state"] = "revoked"
                rev["revoked_by"] = operator_id
                rev["revoked_at"] = now
                rev["revoke_reason"] = reason
                for mem in self.memberships.get(revision_id, []):
                    d = self.documents.get(mem["doc_version_id"])
                    if d:
                        d["revoked"] = True
                        d["revoked_at"] = now
                        d["revoke_reason"] = reason
                        revoked_doc_ids.add(mem["doc_version_id"])
            pack["auth_epoch"] = int(pack["auth_epoch"]) + 1
            pack["updated_at"] = now

            affected = 0
            for snap in self.snapshots.values():
                pinned_rev = (snap.get("pack_revisions_json") or {}).get(pack_key)
                if not pinned_rev:
                    continue
                snap_doc_ids = {m["doc_version_id"] for m in self.memberships.get(pinned_rev, [])}
                if (revision_id and pinned_rev == revision_id) or (snap_doc_ids & revoked_doc_ids):
                    snap["flagged_for_review"] = True
                    snap["flag_reason"] = f"revoked:{reason}"
                    snap["updated_at"] = now
                    affected += 1

            return {
                "pack_key": pack_key,
                "revoked_doc_version_ids": sorted(revoked_doc_ids),
                "revoked_revision_id": revision_id,
                "auth_epoch": pack["auth_epoch"],
                "affected_snapshot_count": affected,
            }

    def create_snapshot(
        self, *, mission_id: str, project_id: str | None, scope: str, owner: str
    ) -> dict[str, Any]:
        with self._lock:
            pinned: dict[str, str] = {}
            for pkey, pack in self.packs.items():
                if pack["scope"] == scope and pack["owner"] == owner and pack.get("active_revision_id"):
                    pinned[pkey] = pack["active_revision_id"]
            now = _now_iso()
            snap_id = f"ksnap_{uuid.uuid4().hex[:16]}"
            snap = {
                "snapshot_id": snap_id,
                "mission_id": mission_id,
                "project_id": project_id,
                "scope": scope,
                "owner": owner,
                "pack_revisions_json": pinned,
                "selected_docs_json": [],
                "usage_json": {},
                "flagged_for_review": False,
                "flag_reason": None,
                "created_at": now,
                "updated_at": now,
            }
            self.snapshots[snap_id] = snap
            return dict(snap)

    def get_snapshot(self, snapshot_id: str) -> dict[str, Any] | None:
        with self._lock:
            snap = self.snapshots.get(snapshot_id)
            return dict(snap) if snap else None

    def list_eligible_documents(
        self,
        *,
        scope: str,
        owner: str,
        snapshot_id: str | None = None,
        review_import_id: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            if review_import_id:
                imp = self.imports.get(review_import_id)
                if not imp or imp["scope"] != scope or imp["owner"] != owner:
                    return []
                rev_id = imp["revision_id"]
                return [
                    {**dict(self.documents[m["doc_version_id"]]), "revision_id": rev_id}
                    for m in self.memberships.get(rev_id, [])
                    if m["doc_version_id"] in self.documents
                    and not self.documents[m["doc_version_id"]].get("revoked")
                ]

            if snapshot_id:
                snap = self.snapshots.get(snapshot_id)
                if not snap or snap["scope"] != scope or snap["owner"] != owner:
                    return []
                pinned = snap.get("pack_revisions_json") or {}
                docs: list[dict[str, Any]] = []
                for pkey, rev_id in pinned.items():
                    pack = self.packs.get(pkey)
                    if not pack or pack["scope"] != scope or pack["owner"] != owner:
                        continue
                    for m in self.memberships.get(rev_id, []):
                        d = self.documents.get(m["doc_version_id"])
                        if d and not d.get("revoked"):
                            docs.append({**dict(d), "revision_id": rev_id})
                return docs

            docs = []
            for pack in self.packs.values():
                if pack["scope"] != scope or pack["owner"] != owner:
                    continue
                rev_id = pack.get("active_revision_id")
                if not rev_id:
                    continue
                rev = self.revisions.get(rev_id)
                if not rev or rev["state"] != "published":
                    continue
                for m in self.memberships.get(rev_id, []):
                    d = self.documents.get(m["doc_version_id"])
                    if d and not d.get("revoked"):
                        docs.append({**dict(d), "revision_id": rev_id})
            return docs

    def resume_pending_jobs(self, *, revision_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            out: list[dict[str, Any]] = []
            for job in self.jobs.values():
                if revision_id and job["revision_id"] != revision_id:
                    continue
                if job["state"] == "queued":
                    out.append(dict(job))
            return out

    def claim_pending_jobs(
        self,
        *,
        worker_id: str,
        revision_id: str | None = None,
        limit: int = 50,
        max_retries: int = 5,
        lease_seconds: int = 120,
    ) -> list[dict[str, Any]]:
        from datetime import timedelta

        now_dt = datetime.now(UTC)
        now_iso = now_dt.isoformat()
        expires_iso = (now_dt + timedelta(seconds=max(1, int(lease_seconds)))).isoformat()
        claimed: list[dict[str, Any]] = []
        with self._lock:
            for job in self.jobs.values():
                if len(claimed) >= max(1, int(limit)):
                    break
                if revision_id and job["revision_id"] != revision_id:
                    continue
                state = str(job.get("state") or "")
                retries = int(job.get("retry_count") or 0)
                eligible = False
                if state == "queued":
                    eligible = True
                elif state == "failed" and retries < max_retries:
                    next_at_raw = job.get("next_attempt_at")
                    if not next_at_raw:
                        eligible = True
                    else:
                        try:
                            next_dt = datetime.fromisoformat(str(next_at_raw).replace("Z", "+00:00"))
                            eligible = next_dt <= now_dt
                        except ValueError:
                            eligible = True
                elif state == "leased":
                    lease_raw = job.get("lease_expires_at")
                    if lease_raw:
                        try:
                            lease_dt = datetime.fromisoformat(str(lease_raw).replace("Z", "+00:00"))
                            eligible = lease_dt <= now_dt
                        except ValueError:
                            eligible = True
                if not eligible:
                    continue
                job["state"] = "leased"
                job["lease_owner"] = str(worker_id or "orchestrator-worker")
                job["lease_expires_at"] = expires_iso
                job["updated_at"] = now_iso
                claimed.append(dict(job))
        return claimed

    def get_document_version(self, doc_version_id: str) -> dict[str, Any] | None:
        with self._lock:
            doc = self.documents.get(doc_version_id)
            return dict(doc) if doc else None

    def update_job_state(
        self,
        job_id: str,
        *,
        state: str,
        verified_digest: str | None = None,
        embedding_cache_key: str | None = None,
        error_class: str | None = None,
        increment_retry: bool = False,
        backoff_seconds: float = 0.0,
    ) -> dict[str, Any] | None:
        from datetime import timedelta

        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                return None
            job["state"] = state
            job["lease_owner"] = None
            job["lease_expires_at"] = None
            if verified_digest is not None:
                job["verified_digest"] = verified_digest
            if embedding_cache_key is not None:
                job["embedding_cache_key"] = embedding_cache_key
            if error_class is not None:
                job["error_class"] = error_class
            if increment_retry:
                job["retry_count"] = int(job.get("retry_count") or 0) + 1
            if state == "failed" and backoff_seconds > 0:
                job["next_attempt_at"] = (datetime.now(UTC) + timedelta(seconds=backoff_seconds)).isoformat()
            elif state != "failed":
                job["next_attempt_at"] = None
            job["updated_at"] = _now_iso()
            return dict(job)


class PostgresKnowledgePackStore:
    """PostgreSQL-backed store using V015 additive ``knowledge_*`` tables."""

    def get_pack(self, pack_key: str) -> dict[str, Any] | None:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT pack_key, scope, owner, pack_id, active_revision_id,
                           generation, auth_epoch, created_at, updated_at
                    FROM knowledge_packs WHERE pack_key = %s
                    """,
                    (pack_key,),
                )
                row = cur.fetchone()
        if not row:
            return None
        return {
            "pack_key": row[0],
            "scope": row[1],
            "owner": row[2],
            "pack_id": row[3],
            "active_revision_id": row[4],
            "generation": int(row[5]),
            "auth_epoch": int(row[6]),
            "created_at": _to_iso(row[7]),
            "updated_at": _to_iso(row[8]),
        }

    def get_active_documents_map(self, pack_key: str) -> dict[str, dict[str, Any]]:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT d.logical_doc_id, d.doc_version_id, d.raw_sha256, d.normalized_sha256,
                           d.agents_json, d.summary, d.url, d.source, d.library, d.deliverable
                    FROM knowledge_packs p
                    JOIN knowledge_memberships m ON m.revision_id = p.active_revision_id
                    JOIN knowledge_documents d ON d.doc_version_id = m.doc_version_id
                    WHERE p.pack_key = %s AND d.revoked = FALSE
                    """,
                    (pack_key,),
                )
                rows = cur.fetchall()
        return {
            row[0]: {
                "id": row[0],
                "doc_version_id": row[1],
                "raw_sha256": row[2],
                "normalized_sha256": row[3],
                "agents": _json_to_list(row[4]),
                "summary": row[5],
                "url": row[6],
                "source": row[7],
                "library": row[8],
                "deliverable": row[9],
            }
            for row in rows
        }

    def get_import_by_idempotency(self, idempotency_key: str) -> dict[str, Any] | None:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT import_id, pack_key, scope, owner, pack_id, idempotency_key,
                           candidate_digest, expected_generation, operation, state,
                           operator_id, revision_id, counts_json, diff_json, errors_json,
                           budget_usd, created_at, updated_at
                    FROM knowledge_imports WHERE idempotency_key = %s
                    """,
                    (idempotency_key,),
                )
                row = cur.fetchone()
        return self._row_to_import(row) if row else None

    def get_import(self, import_id: str) -> dict[str, Any] | None:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT import_id, pack_key, scope, owner, pack_id, idempotency_key,
                           candidate_digest, expected_generation, operation, state,
                           operator_id, revision_id, counts_json, diff_json, errors_json,
                           budget_usd, created_at, updated_at
                    FROM knowledge_imports WHERE import_id = %s
                    """,
                    (import_id,),
                )
                row = cur.fetchone()
        return self._row_to_import(row) if row else None

    def list_revisions(self, pack_key: str) -> list[dict[str, Any]]:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT revision_id, pack_key, release_label, candidate_digest,
                           parent_revision_id, state, approval_actor, approved_at,
                           published_by, published_at, revoked_by, revoked_at, created_at
                    FROM knowledge_revisions
                    WHERE pack_key = %s
                    ORDER BY created_at DESC
                    """,
                    (pack_key,),
                )
                rows = cur.fetchall()
        return [
            {
                "revision_id": r[0],
                "pack_key": r[1],
                "release_label": r[2],
                "candidate_digest": r[3],
                "parent_revision_id": r[4],
                "state": r[5],
                "approval_actor": r[6],
                "approved_at": _to_iso(r[7]),
                "published_by": r[8],
                "published_at": _to_iso(r[9]),
                "revoked_by": r[10],
                "revoked_at": _to_iso(r[11]),
                "created_at": _to_iso(r[12]),
            }
            for r in rows
        ]

    def list_jobs(
        self, *, revision_id: str | None = None, state: str | None = None
    ) -> list[dict[str, Any]]:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT job_id, pack_key, revision_id, doc_version_id, target_store,
                           operation, index_profile, state, retry_count, created_at, updated_at
                    FROM knowledge_jobs
                    WHERE (%s::text IS NULL OR revision_id = %s)
                      AND (%s::text IS NULL OR state = %s)
                    ORDER BY created_at ASC
                    """,
                    (revision_id, revision_id, state, state),
                )
                rows = cur.fetchall()
        return [
            {
                "job_id": r[0],
                "pack_key": r[1],
                "revision_id": r[2],
                "doc_version_id": r[3],
                "target_store": r[4],
                "operation": r[5],
                "index_profile": r[6],
                "state": r[7],
                "retry_count": int(r[8]),
                "created_at": _to_iso(r[9]),
                "updated_at": _to_iso(r[10]),
            }
            for r in rows
        ]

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
    ) -> dict[str, Any]:
        existing = self.get_import_by_idempotency(idempotency_key)
        if existing:
            if (
                existing["pack_key"] != pack_key
                or existing["candidate_digest"] != report["candidate_digest"]
                or existing["operation"] != "stage"
            ):
                raise IdempotencyConflictError(
                    f"Idempotency key '{idempotency_key}' already bound to different inputs"
                )
            return {**existing, "idempotent_replay": True}

        rev_id = f"krev_{uuid.uuid4().hex[:16]}"
        import_id = f"kimp_{uuid.uuid4().hex[:16]}"
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO knowledge_packs (pack_key, scope, owner, pack_id)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (pack_key) DO NOTHING
                        """,
                        (pack_key, scope, owner, pack_id),
                    )
                    cur.execute(
                        "SELECT active_revision_id FROM knowledge_packs WHERE pack_key = %s FOR UPDATE",
                        (pack_key,),
                    )
                    parent_rev = cur.fetchone()[0]
                    cur.execute(
                        """
                        INSERT INTO knowledge_revisions (
                            revision_id, pack_key, release_label, candidate_digest,
                            parent_revision_id, policy_version, state, editorial_json
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, 'staged', %s::jsonb)
                        """,
                        (
                            rev_id,
                            pack_key,
                            report["version"],
                            report["candidate_digest"],
                            parent_rev,
                            POLICY_VERSION,
                            json.dumps(report.get("editorial") or {}),
                        ),
                    )
                    for idx, doc in enumerate(report["documents"]):
                        dvid = _make_doc_version_id(pack_key, doc["id"], doc["normalized_sha256"])
                        doc_lang = str(doc.get("language") or "general").strip().lower() or "general"
                        cur.execute(
                            """
                            INSERT INTO knowledge_documents (
                                doc_version_id, pack_key, scope, owner, logical_doc_id,
                                file_path, library, language, title, summary, deliverable,
                                source, url, agents_json, raw_bytes, raw_sha256,
                                normalized_sha256, full_text, metadata_json
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                                    %s::jsonb, %s, %s, %s, %s, %s::jsonb)
                            ON CONFLICT (pack_key, logical_doc_id, normalized_sha256) DO NOTHING
                            """,
                            (
                                dvid,
                                pack_key,
                                scope,
                                owner,
                                doc["id"],
                                doc["file"],
                                doc["library"],
                                doc_lang,
                                doc["title"],
                                doc["summary"],
                                doc["deliverable"],
                                doc["source"],
                                doc["url"],
                                json.dumps(doc["agents"]),
                                int(doc["raw_bytes"]),
                                doc["raw_sha256"],
                                doc["normalized_sha256"],
                                doc["text"],
                                json.dumps({"agent_numbers": list(doc.get("agent_numbers") or [])}),
                            ),
                        )
                        cur.execute(
                            """
                            SELECT doc_version_id FROM knowledge_documents
                            WHERE pack_key = %s AND logical_doc_id = %s AND normalized_sha256 = %s
                            """,
                            (pack_key, doc["id"], doc["normalized_sha256"]),
                        )
                        canonical_dvid = cur.fetchone()[0]
                        for chunk in chunk_document_text(doc["text"]):
                            cid = _make_chunk_id(canonical_dvid, int(chunk["seq"]))
                            cur.execute(
                                """
                                INSERT INTO knowledge_chunks (
                                    chunk_id, doc_version_id, section_path, seq,
                                    char_start, char_end, text_digest, parser_version,
                                    tokenizer_version, chunk_text, search_tsv
                                )
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                                        to_tsvector('english', %s))
                                ON CONFLICT (doc_version_id, seq) DO NOTHING
                                """,
                                (
                                    cid,
                                    canonical_dvid,
                                    chunk["section_path"],
                                    int(chunk["seq"]),
                                    int(chunk["char_start"]),
                                    int(chunk["char_end"]),
                                    chunk["text_digest"],
                                    chunk["parser_version"],
                                    chunk["tokenizer_version"],
                                    chunk["chunk_text"],
                                    f"{doc['title']} {doc['summary']} {doc['deliverable']} {chunk['chunk_text']}",
                                ),
                            )
                        cur.execute(
                            """
                            INSERT INTO knowledge_memberships (
                                revision_id, logical_doc_id, doc_version_id, agents_json, ordinal
                            )
                            VALUES (%s, %s, %s, %s::jsonb, %s)
                            """,
                            (rev_id, doc["id"], canonical_dvid, json.dumps(doc["agents"]), idx),
                        )
                    counts = {
                        "eligible": report["eligible_count"],
                        "excluded_unlisted": len(report.get("excluded_unlisted_files") or []),
                        "total_raw_bytes": report["total_raw_bytes"],
                    }
                    cur.execute(
                        """
                        INSERT INTO knowledge_imports (
                            import_id, pack_key, scope, owner, pack_id, idempotency_key,
                            candidate_digest, expected_generation, operation, state,
                            operator_id, revision_id, counts_json, diff_json, errors_json
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'stage', 'staged',
                                %s, %s, %s::jsonb, %s::jsonb, '[]'::jsonb)
                        """,
                        (
                            import_id,
                            pack_key,
                            scope,
                            owner,
                            pack_id,
                            idempotency_key,
                            report["candidate_digest"],
                            int(expected_generation),
                            operator_id,
                            rev_id,
                            json.dumps(counts),
                            json.dumps(report.get("diff") or {}),
                        ),
                    )
        saved = self.get_import(import_id)
        return {**(saved or {}), "idempotent_replay": False}

    def approve_import(
        self, *, import_id: str, approver_id: str, expected_digest: str
    ) -> dict[str, Any]:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT candidate_digest, state, revision_id
                        FROM knowledge_imports WHERE import_id = %s FOR UPDATE
                        """,
                        (import_id,),
                    )
                    row = cur.fetchone()
                    if not row:
                        raise NotFoundError(f"Import '{import_id}' not found")
                    digest, state, rev_id = row
                    if digest != expected_digest:
                        raise DigestMismatchError("Approval digest does not match staged candidate digest")
                    if state == "approved":
                        return self.get_import(import_id) or {}
                    if state != "staged":
                        raise InvalidStateError(f"Cannot approve import in state '{state}'")
                    cur.execute(
                        """
                        UPDATE knowledge_revisions
                        SET state = 'approved', approval_actor = %s, approved_at = NOW()
                        WHERE revision_id = %s
                        """,
                        (approver_id, rev_id),
                    )
                    cur.execute(
                        """
                        UPDATE knowledge_imports
                        SET state = 'approved', updated_at = NOW()
                        WHERE import_id = %s
                        """,
                        (import_id,),
                    )
        return {**(self.get_import(import_id) or {}), "approval_actor": approver_id}

    def publish_import(
        self,
        *,
        import_id: str,
        publisher_id: str,
        expected_generation: int,
        expected_digest: str,
        policy: str,
        vector_stores_enabled: dict[str, bool],
    ) -> dict[str, Any]:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT pack_key, candidate_digest, state, revision_id
                        FROM knowledge_imports WHERE import_id = %s FOR UPDATE
                        """,
                        (import_id,),
                    )
                    row = cur.fetchone()
                    if not row:
                        raise NotFoundError(f"Import '{import_id}' not found")
                    pack_key, digest, state, rev_id = row
                    if digest != expected_digest:
                        raise DigestMismatchError("Publish digest does not match staged candidate digest")
                    if state == "published":
                        cur.execute(
                            "SELECT generation FROM knowledge_packs WHERE pack_key = %s",
                            (pack_key,),
                        )
                        gen = int(cur.fetchone()[0])
                        jobs = self.list_jobs(revision_id=rev_id)
                        return {
                            "import_id": import_id,
                            "pack_key": pack_key,
                            "revision_id": rev_id,
                            "generation": gen,
                            "candidate_digest": digest,
                            "policy": policy,
                            "store_status": _store_status_summary(jobs),
                            "jobs_enqueued": len(jobs),
                            "idempotent_replay": True,
                        }
                    if state != "approved":
                        raise InvalidStateError(
                            f"Import must be explicitly approved before publishing (state='{state}')"
                        )
                    cur.execute(
                        """
                        SELECT active_revision_id, generation
                        FROM knowledge_packs WHERE pack_key = %s FOR UPDATE
                        """,
                        (pack_key,),
                    )
                    prior_rev_id, current_gen = cur.fetchone()
                    if int(current_gen) != int(expected_generation):
                        raise GenerationConflictError(
                            f"Stale generation: expected {expected_generation}, active is {current_gen}"
                        )
                    cur.execute(
                        "SELECT release_label, candidate_digest FROM knowledge_revisions WHERE revision_id = %s",
                        (rev_id,),
                    )
                    rel_label, rev_digest = cur.fetchone()
                    cur.execute(
                        """
                        SELECT 1 FROM knowledge_revisions
                        WHERE pack_key = %s AND release_label = %s
                          AND revision_id <> %s
                          AND state IN ('published', 'superseded', 'revoked')
                          AND candidate_digest <> %s
                        LIMIT 1
                        """,
                        (pack_key, rel_label, rev_id, rev_digest),
                    )
                    if cur.fetchone():
                        raise LabelConflictError(
                            f"Release label '{rel_label}' already published with different content"
                        )
                    if prior_rev_id and prior_rev_id != rev_id:
                        cur.execute(
                            """
                            UPDATE knowledge_revisions SET state = 'superseded'
                            WHERE revision_id = %s AND state = 'published'
                            """,
                            (prior_rev_id,),
                        )
                    cur.execute(
                        """
                        UPDATE knowledge_revisions
                        SET state = 'published', published_by = %s, published_at = NOW()
                        WHERE revision_id = %s
                        """,
                        (publisher_id, rev_id),
                    )
                    new_gen = int(current_gen) + 1
                    cur.execute(
                        """
                        UPDATE knowledge_packs
                        SET active_revision_id = %s, generation = %s, updated_at = NOW()
                        WHERE pack_key = %s
                        """,
                        (rev_id, new_gen, pack_key),
                    )
                    cur.execute(
                        "UPDATE knowledge_imports SET state = 'published', updated_at = NOW() WHERE import_id = %s",
                        (import_id,),
                    )
                    cur.execute(
                        "SELECT doc_version_id FROM knowledge_memberships WHERE revision_id = %s ORDER BY ordinal ASC",
                        (rev_id,),
                    )
                    doc_vids = [r[0] for r in cur.fetchall()]
                    job_rows = _build_job_plan(
                        pack_key=pack_key,
                        revision_id=rev_id,
                        doc_version_ids=doc_vids,
                        vector_stores_enabled=vector_stores_enabled,
                    )
                    for job in job_rows:
                        cur.execute(
                            """
                            INSERT INTO knowledge_jobs (
                                job_id, pack_key, revision_id, doc_version_id,
                                target_store, operation, index_profile, state
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (job_id) DO NOTHING
                            """,
                            (
                                job["job_id"],
                                job["pack_key"],
                                job["revision_id"],
                                job["doc_version_id"],
                                job["target_store"],
                                job["operation"],
                                job["index_profile"],
                                job["state"],
                            ),
                        )
        return {
            "import_id": import_id,
            "pack_key": pack_key,
            "revision_id": rev_id,
            "generation": new_gen,
            "candidate_digest": digest,
            "policy": policy,
            "store_status": _store_status_summary(job_rows),
            "jobs_enqueued": len(job_rows),
            "idempotent_replay": False,
        }

    def rollback_pack(
        self,
        *,
        pack_key: str,
        target_revision_id: str,
        expected_generation: int,
        operator_id: str,
        reason: str,
    ) -> dict[str, Any]:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT active_revision_id, generation FROM knowledge_packs WHERE pack_key = %s FOR UPDATE",
                        (pack_key,),
                    )
                    row = cur.fetchone()
                    if not row:
                        raise NotFoundError(f"Pack '{pack_key}' not found")
                    prior_rev_id, current_gen = row
                    if int(current_gen) != int(expected_generation):
                        raise GenerationConflictError(
                            f"Stale generation: expected {expected_generation}, active is {current_gen}"
                        )
                    cur.execute(
                        "SELECT state FROM knowledge_revisions WHERE revision_id = %s AND pack_key = %s",
                        (target_revision_id, pack_key),
                    )
                    trow = cur.fetchone()
                    if not trow:
                        raise NotFoundError(f"Revision '{target_revision_id}' not found in '{pack_key}'")
                    if trow[0] not in {"published", "superseded"}:
                        raise InvalidStateError(f"Cannot roll back to revision in state '{trow[0]}'")
                    if prior_rev_id and prior_rev_id != target_revision_id:
                        cur.execute(
                            "UPDATE knowledge_revisions SET state = 'superseded' WHERE revision_id = %s AND state = 'published'",
                            (prior_rev_id,),
                        )
                    cur.execute(
                        "UPDATE knowledge_revisions SET state = 'published' WHERE revision_id = %s",
                        (target_revision_id,),
                    )
                    new_gen = int(current_gen) + 1
                    cur.execute(
                        "UPDATE knowledge_packs SET active_revision_id = %s, generation = %s, updated_at = NOW() WHERE pack_key = %s",
                        (target_revision_id, new_gen, pack_key),
                    )
        return {
            "pack_key": pack_key,
            "active_revision_id": target_revision_id,
            "previous_revision_id": prior_rev_id,
            "generation": new_gen,
            "operator_id": operator_id,
            "reason": reason,
        }

    def revoke(
        self,
        *,
        pack_key: str,
        doc_version_id: str | None,
        revision_id: str | None,
        operator_id: str,
        reason: str,
    ) -> dict[str, Any]:
        if not doc_version_id and not revision_id:
            raise PackValidationError("Provide either doc_version_id or revision_id to revoke")
        revoked_ids: list[str] = []
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT auth_epoch FROM knowledge_packs WHERE pack_key = %s FOR UPDATE",
                        (pack_key,),
                    )
                    row = cur.fetchone()
                    if not row:
                        raise NotFoundError(f"Pack '{pack_key}' not found")
                    new_epoch = int(row[0]) + 1
                    if doc_version_id:
                        cur.execute(
                            """
                            UPDATE knowledge_documents
                            SET revoked = TRUE, revoked_at = NOW(), revoke_reason = %s
                            WHERE doc_version_id = %s AND pack_key = %s
                            """,
                            (reason, doc_version_id, pack_key),
                        )
                        if cur.rowcount == 0:
                            raise NotFoundError(f"Document version '{doc_version_id}' not found")
                        revoked_ids.append(doc_version_id)
                    if revision_id:
                        cur.execute(
                            """
                            UPDATE knowledge_revisions
                            SET state = 'revoked', revoked_by = %s, revoked_at = NOW(), revoke_reason = %s
                            WHERE revision_id = %s AND pack_key = %s
                            """,
                            (operator_id, reason, revision_id, pack_key),
                        )
                        if cur.rowcount == 0:
                            raise NotFoundError(f"Revision '{revision_id}' not found")
                        cur.execute(
                            """
                            UPDATE knowledge_documents d
                            SET revoked = TRUE, revoked_at = NOW(), revoke_reason = %s
                            FROM knowledge_memberships m
                            WHERE m.revision_id = %s AND m.doc_version_id = d.doc_version_id
                            RETURNING d.doc_version_id
                            """,
                            (reason, revision_id),
                        )
                        revoked_ids.extend(r[0] for r in cur.fetchall())
                    cur.execute(
                        "UPDATE knowledge_packs SET auth_epoch = %s, updated_at = NOW() WHERE pack_key = %s",
                        (new_epoch, pack_key),
                    )
                    cur.execute(
                        """
                        UPDATE knowledge_snapshots
                        SET flagged_for_review = TRUE, flag_reason = %s, updated_at = NOW()
                        WHERE pack_revisions_json ? %s
                        """,
                        (f"revoked:{reason}", pack_key),
                    )
                    affected = cur.rowcount
        return {
            "pack_key": pack_key,
            "revoked_doc_version_ids": sorted(set(revoked_ids)),
            "revoked_revision_id": revision_id,
            "auth_epoch": new_epoch,
            "affected_snapshot_count": affected,
        }

    def create_snapshot(
        self, *, mission_id: str, project_id: str | None, scope: str, owner: str
    ) -> dict[str, Any]:
        snap_id = f"ksnap_{uuid.uuid4().hex[:16]}"
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT pack_key, active_revision_id FROM knowledge_packs
                        WHERE scope = %s AND owner = %s AND active_revision_id IS NOT NULL
                        """,
                        (scope, owner),
                    )
                    pinned = {r[0]: r[1] for r in cur.fetchall()}
                    cur.execute(
                        """
                        INSERT INTO knowledge_snapshots (
                            snapshot_id, mission_id, project_id, scope, owner, pack_revisions_json
                        )
                        VALUES (%s, %s, %s, %s, %s, %s::jsonb)
                        RETURNING created_at, updated_at
                        """,
                        (snap_id, mission_id, project_id, scope, owner, json.dumps(pinned)),
                    )
                    ts = cur.fetchone()
        return {
            "snapshot_id": snap_id,
            "mission_id": mission_id,
            "project_id": project_id,
            "scope": scope,
            "owner": owner,
            "pack_revisions_json": pinned,
            "flagged_for_review": False,
            "created_at": _to_iso(ts[0]),
            "updated_at": _to_iso(ts[1]),
        }

    def get_snapshot(self, snapshot_id: str) -> dict[str, Any] | None:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT snapshot_id, mission_id, project_id, scope, owner,
                           pack_revisions_json, flagged_for_review, flag_reason,
                           created_at, updated_at
                    FROM knowledge_snapshots WHERE snapshot_id = %s
                    """,
                    (snapshot_id,),
                )
                row = cur.fetchone()
        if not row:
            return None
        return {
            "snapshot_id": row[0],
            "mission_id": row[1],
            "project_id": row[2],
            "scope": row[3],
            "owner": row[4],
            "pack_revisions_json": _json_to_dict(row[5]),
            "flagged_for_review": bool(row[6]),
            "flag_reason": row[7],
            "created_at": _to_iso(row[8]),
            "updated_at": _to_iso(row[9]),
        }

    def list_eligible_documents(
        self,
        *,
        scope: str,
        owner: str,
        snapshot_id: str | None = None,
        review_import_id: str | None = None,
    ) -> list[dict[str, Any]]:
        with get_connection() as conn:
            with conn.cursor() as cur:
                if review_import_id:
                    cur.execute(
                        """
                        SELECT d.doc_version_id, d.pack_key, m.revision_id, d.logical_doc_id,
                               d.library, d.language, d.title, d.summary, d.deliverable,
                               d.source, d.url, d.agents_json, d.full_text, d.normalized_sha256
                        FROM knowledge_imports i
                        JOIN knowledge_memberships m ON m.revision_id = i.revision_id
                        JOIN knowledge_documents d ON d.doc_version_id = m.doc_version_id
                        WHERE i.import_id = %s AND i.scope = %s AND i.owner = %s
                          AND d.revoked = FALSE
                        """,
                        (review_import_id, scope, owner),
                    )
                elif snapshot_id:
                    cur.execute(
                        """
                        SELECT d.doc_version_id, d.pack_key, kv.value, d.logical_doc_id,
                               d.library, d.language, d.title, d.summary, d.deliverable,
                               d.source, d.url, d.agents_json, d.full_text, d.normalized_sha256
                        FROM knowledge_snapshots s
                        CROSS JOIN LATERAL jsonb_each_text(s.pack_revisions_json) AS kv(key, value)
                        JOIN knowledge_packs p ON p.pack_key = kv.key
                        JOIN knowledge_memberships m ON m.revision_id = kv.value
                        JOIN knowledge_documents d ON d.doc_version_id = m.doc_version_id
                        WHERE s.snapshot_id = %s AND s.scope = %s AND s.owner = %s
                          AND p.scope = %s AND p.owner = %s AND d.revoked = FALSE
                        """,
                        (snapshot_id, scope, owner, scope, owner),
                    )
                else:
                    cur.execute(
                        """
                        SELECT d.doc_version_id, d.pack_key, p.active_revision_id, d.logical_doc_id,
                               d.library, d.language, d.title, d.summary, d.deliverable,
                               d.source, d.url, d.agents_json, d.full_text, d.normalized_sha256
                        FROM knowledge_packs p
                        JOIN knowledge_revisions r ON r.revision_id = p.active_revision_id
                        JOIN knowledge_memberships m ON m.revision_id = p.active_revision_id
                        JOIN knowledge_documents d ON d.doc_version_id = m.doc_version_id
                        WHERE p.scope = %s AND p.owner = %s
                          AND r.state = 'published' AND d.revoked = FALSE
                        """,
                        (scope, owner),
                    )
                rows = cur.fetchall()
        return [
            {
                "doc_version_id": r[0],
                "pack_key": r[1],
                "revision_id": r[2],
                "logical_doc_id": r[3],
                "library": r[4],
                "language": r[5],
                "title": r[6],
                "summary": r[7],
                "deliverable": r[8],
                "source": r[9],
                "url": r[10],
                "agents": _json_to_list(r[11]),
                "full_text": r[12],
                "normalized_sha256": r[13],
            }
            for r in rows
        ]

    def search_eligible_documents(
        self,
        *,
        query: str,
        scope: str,
        owner: str,
        snapshot_id: str | None = None,
        review_import_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Prefilter eligible documents via the PostgreSQL ``search_tsv`` GIN index."""
        q_clean = str(query or "").strip()
        if not q_clean:
            return []
        safe_limit = max(1, min(int(limit or 50), 200))
        with get_connection() as conn:
            with conn.cursor() as cur:
                if review_import_id:
                    cur.execute(
                        """
                        SELECT d.doc_version_id, d.pack_key, m.revision_id, d.logical_doc_id,
                               d.library, d.language, d.title, d.summary, d.deliverable,
                               d.source, d.url, d.agents_json, d.full_text, d.normalized_sha256
                        FROM knowledge_imports i
                        JOIN knowledge_memberships m ON m.revision_id = i.revision_id
                        JOIN knowledge_documents d ON d.doc_version_id = m.doc_version_id
                        JOIN knowledge_chunks c ON c.doc_version_id = d.doc_version_id
                        WHERE i.import_id = %s AND i.scope = %s AND i.owner = %s
                          AND d.revoked = FALSE
                          AND c.search_tsv @@ websearch_to_tsquery('english', %s)
                        GROUP BY d.doc_version_id, d.pack_key, m.revision_id, d.logical_doc_id,
                                 d.library, d.language, d.title, d.summary, d.deliverable,
                                 d.source, d.url, d.agents_json, d.full_text, d.normalized_sha256
                        ORDER BY MAX(ts_rank_cd(c.search_tsv, websearch_to_tsquery('english', %s))) DESC
                        LIMIT %s
                        """,
                        (review_import_id, scope, owner, q_clean, q_clean, safe_limit),
                    )
                elif snapshot_id:
                    cur.execute(
                        """
                        SELECT d.doc_version_id, d.pack_key, kv.value, d.logical_doc_id,
                               d.library, d.language, d.title, d.summary, d.deliverable,
                               d.source, d.url, d.agents_json, d.full_text, d.normalized_sha256
                        FROM knowledge_snapshots s
                        CROSS JOIN LATERAL jsonb_each_text(s.pack_revisions_json) AS kv(key, value)
                        JOIN knowledge_packs p ON p.pack_key = kv.key
                        JOIN knowledge_memberships m ON m.revision_id = kv.value
                        JOIN knowledge_documents d ON d.doc_version_id = m.doc_version_id
                        JOIN knowledge_chunks c ON c.doc_version_id = d.doc_version_id
                        WHERE s.snapshot_id = %s AND s.scope = %s AND s.owner = %s
                          AND p.scope = %s AND p.owner = %s AND d.revoked = FALSE
                          AND c.search_tsv @@ websearch_to_tsquery('english', %s)
                        GROUP BY d.doc_version_id, d.pack_key, kv.value, d.logical_doc_id,
                                 d.library, d.language, d.title, d.summary, d.deliverable,
                                 d.source, d.url, d.agents_json, d.full_text, d.normalized_sha256
                        ORDER BY MAX(ts_rank_cd(c.search_tsv, websearch_to_tsquery('english', %s))) DESC
                        LIMIT %s
                        """,
                        (snapshot_id, scope, owner, scope, owner, q_clean, q_clean, safe_limit),
                    )
                else:
                    cur.execute(
                        """
                        SELECT d.doc_version_id, d.pack_key, p.active_revision_id, d.logical_doc_id,
                               d.library, d.language, d.title, d.summary, d.deliverable,
                               d.source, d.url, d.agents_json, d.full_text, d.normalized_sha256
                        FROM knowledge_packs p
                        JOIN knowledge_revisions r ON r.revision_id = p.active_revision_id
                        JOIN knowledge_memberships m ON m.revision_id = p.active_revision_id
                        JOIN knowledge_documents d ON d.doc_version_id = m.doc_version_id
                        JOIN knowledge_chunks c ON c.doc_version_id = d.doc_version_id
                        WHERE p.scope = %s AND p.owner = %s
                          AND r.state = 'published' AND d.revoked = FALSE
                          AND c.search_tsv @@ websearch_to_tsquery('english', %s)
                        GROUP BY d.doc_version_id, d.pack_key, p.active_revision_id, d.logical_doc_id,
                                 d.library, d.language, d.title, d.summary, d.deliverable,
                                 d.source, d.url, d.agents_json, d.full_text, d.normalized_sha256
                        ORDER BY MAX(ts_rank_cd(c.search_tsv, websearch_to_tsquery('english', %s))) DESC
                        LIMIT %s
                        """,
                        (scope, owner, q_clean, q_clean, safe_limit),
                    )
                rows = cur.fetchall()
        return [
            {
                "doc_version_id": r[0],
                "pack_key": r[1],
                "revision_id": r[2],
                "logical_doc_id": r[3],
                "library": r[4],
                "language": r[5],
                "title": r[6],
                "summary": r[7],
                "deliverable": r[8],
                "source": r[9],
                "url": r[10],
                "agents": _json_to_list(r[11]),
                "full_text": r[12],
                "normalized_sha256": r[13],
            }
            for r in rows
        ]

    def resume_pending_jobs(self, *, revision_id: str | None = None) -> list[dict[str, Any]]:
        return self.list_jobs(revision_id=revision_id, state="queued")

    def claim_pending_jobs(
        self,
        *,
        worker_id: str,
        revision_id: str | None = None,
        limit: int = 50,
        max_retries: int = 5,
        lease_seconds: int = 120,
    ) -> list[dict[str, Any]]:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        WITH candidates AS (
                            SELECT job_id
                            FROM knowledge_jobs
                            WHERE (
                                state = 'queued'
                                OR (
                                    state = 'failed'
                                    AND retry_count < %s
                                    AND (next_attempt_at IS NULL OR next_attempt_at <= NOW())
                                )
                                OR (
                                    state = 'leased'
                                    AND lease_expires_at IS NOT NULL
                                    AND lease_expires_at <= NOW()
                                )
                            )
                              AND (%s::text IS NULL OR revision_id = %s)
                            ORDER BY created_at ASC
                            FOR UPDATE SKIP LOCKED
                            LIMIT %s
                        )
                        UPDATE knowledge_jobs j
                        SET state = 'leased',
                            lease_owner = %s,
                            lease_expires_at = NOW() + (%s * INTERVAL '1 second'),
                            updated_at = NOW()
                        FROM candidates c
                        WHERE j.job_id = c.job_id
                        RETURNING j.job_id, j.pack_key, j.revision_id, j.doc_version_id,
                                  j.target_store, j.operation, j.index_profile, j.state,
                                  j.retry_count, j.lease_owner, j.lease_expires_at,
                                  j.created_at, j.updated_at
                        """,
                        (
                            int(max_retries),
                            revision_id,
                            revision_id,
                            max(1, int(limit)),
                            str(worker_id or "orchestrator-worker"),
                            max(1, int(lease_seconds)),
                        ),
                    )
                    rows = cur.fetchall()
        return [
            {
                "job_id": r[0],
                "pack_key": r[1],
                "revision_id": r[2],
                "doc_version_id": r[3],
                "target_store": r[4],
                "operation": r[5],
                "index_profile": r[6],
                "state": r[7],
                "retry_count": int(r[8]),
                "lease_owner": r[9],
                "lease_expires_at": _to_iso(r[10]),
                "created_at": _to_iso(r[11]),
                "updated_at": _to_iso(r[12]),
            }
            for r in rows
        ]

    def get_document_version(self, doc_version_id: str) -> dict[str, Any] | None:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT doc_version_id, pack_key, scope, owner, logical_doc_id,
                           library, language, title, summary, deliverable, source,
                           url, agents_json, raw_sha256, normalized_sha256, full_text,
                           revoked
                    FROM knowledge_documents
                    WHERE doc_version_id = %s
                    """,
                    (doc_version_id,),
                )
                row = cur.fetchone()
        if not row:
            return None
        return {
            "doc_version_id": row[0],
            "pack_key": row[1],
            "scope": row[2],
            "owner": row[3],
            "logical_doc_id": row[4],
            "library": row[5],
            "language": row[6],
            "title": row[7],
            "summary": row[8],
            "deliverable": row[9],
            "source": row[10],
            "url": row[11],
            "agents": _json_to_list(row[12]),
            "raw_sha256": row[13],
            "normalized_sha256": row[14],
            "full_text": row[15],
            "revoked": bool(row[16]),
        }

    def update_job_state(
        self,
        job_id: str,
        *,
        state: str,
        verified_digest: str | None = None,
        embedding_cache_key: str | None = None,
        error_class: str | None = None,
        increment_retry: bool = False,
    ) -> dict[str, Any] | None:
        inc_flag = bool(increment_retry)
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE knowledge_jobs
                    SET state = %s,
                        lease_owner = NULL,
                        lease_expires_at = NULL,
                        verified_digest = COALESCE(%s, verified_digest),
                        embedding_cache_key = COALESCE(%s, embedding_cache_key),
                        error_class = COALESCE(%s, error_class),
                        retry_count = CASE WHEN %s THEN retry_count + 1 ELSE retry_count END,
                        next_attempt_at = CASE
                            WHEN %s = 'failed' THEN
                                NOW() + (
                                    LEAST(
                                        300,
                                        5 * POWER(2, CASE WHEN %s THEN retry_count + 1 ELSE retry_count END)
                                    ) * INTERVAL '1 second'
                                )
                            ELSE NULL
                        END,
                        updated_at = NOW()
                    WHERE job_id = %s
                    RETURNING job_id, state, retry_count, updated_at
                    """,
                    (
                        state,
                        verified_digest,
                        embedding_cache_key,
                        error_class,
                        inc_flag,
                        state,
                        inc_flag,
                        job_id,
                    ),
                )
                row = cur.fetchone()
        if not row:
            return None
        return {
            "job_id": row[0],
            "state": row[1],
            "retry_count": int(row[2]),
            "updated_at": _to_iso(row[3]),
        }

    @staticmethod
    def _row_to_import(row: Any) -> dict[str, Any]:
        return {
            "import_id": row[0],
            "pack_key": row[1],
            "scope": row[2],
            "owner": row[3],
            "pack_id": row[4],
            "idempotency_key": row[5],
            "candidate_digest": row[6],
            "expected_generation": int(row[7]),
            "operation": row[8],
            "state": row[9],
            "operator_id": row[10],
            "revision_id": row[11],
            "counts_json": _json_to_dict(row[12]),
            "diff_json": _json_to_dict(row[13]),
            "errors_json": _json_to_list(row[14]),
            "budget_usd": float(row[15] or 0.0),
            "created_at": _to_iso(row[16]),
            "updated_at": _to_iso(row[17]),
        }


class KnowledgePackService:
    """High-level orchestrator service for governed Knowledge Lake packs."""

    def __init__(
        self,
        store: KnowledgePackStore,
        *,
        catalog_dir: str | Path = "knowledge/packs",
        extra_catalog_dirs: list[str | Path] | tuple[str | Path, ...] | None = None,
        vector_stores_enabled: dict[str, bool] | None = None,
    ) -> None:
        self.store = store
        self.catalog_dir = Path(catalog_dir)
        self.extra_catalog_dirs = tuple(
            Path(d) for d in (extra_catalog_dirs or ()) if str(d or "").strip()
        )
        self.vector_stores_enabled = (
            dict(vector_stores_enabled)
            if vector_stores_enabled is not None
            else {"qdrant": True, "milvus": True, "neo4j": True}
        )

    def list_packs(self) -> list[dict[str, Any]]:
        return list_registered_packs(
            self.catalog_dir,
            extra_catalog_dirs=self.extra_catalog_dirs,
        )

    def upload_archive(
        self,
        archive_bytes: bytes,
        *,
        pack_name: str | None = None,
    ) -> dict[str, Any]:
        import tempfile

        target = self.extra_catalog_dirs[0] if self.extra_catalog_dirs else Path(tempfile.gettempdir()) / "thefactory-knowledge-packs"
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError:
            target = Path(tempfile.gettempdir()) / "thefactory-knowledge-packs"
        if target not in self.extra_catalog_dirs:
            self.extra_catalog_dirs = (*self.extra_catalog_dirs, target)
        return upload_pack_archive(archive_bytes, target, pack_name=pack_name)

    def preview(
        self,
        pack_name: str,
        *,
        scope: str = "organization",
        owner: str = "default",
    ) -> dict[str, Any]:
        pack_dir = resolve_registered_pack_dir(
            self.catalog_dir,
            pack_name,
            extra_catalog_dirs=self.extra_catalog_dirs,
        )
        pack_key = make_pack_key(scope, owner, pack_dir.name)
        pack_row = self.store.get_pack(pack_key)
        active_docs = self.store.get_active_documents_map(pack_key)
        report = preview_pack(
            pack_dir,
            active_documents=active_docs or None,
            base_generation=int(pack_row["generation"]) if pack_row else 0,
        )
        slim = strip_document_bodies(report)
        slim["pack_key"] = pack_key
        slim["scope"] = scope
        slim["owner"] = owner
        return slim

    def stage(
        self,
        pack_name: str,
        *,
        scope: str = "organization",
        owner: str = "default",
        operator_id: str,
        idempotency_key: str,
        expected_digest: str | None = None,
        expected_generation: int = 0,
    ) -> dict[str, Any]:
        if not str(idempotency_key or "").strip():
            raise PackValidationError("idempotency_key is required")
        pack_dir = resolve_registered_pack_dir(
            self.catalog_dir,
            pack_name,
            extra_catalog_dirs=self.extra_catalog_dirs,
        )
        pack_key = make_pack_key(scope, owner, pack_dir.name)
        active_docs = self.store.get_active_documents_map(pack_key)
        report = preview_pack(
            pack_dir,
            active_documents=active_docs or None,
            base_generation=expected_generation,
        )
        if not report["valid"]:
            raise PackValidationError(
                "Pack validation failed; candidate rejected with zero writes",
                errors=report["validation_errors"],
            )
        if expected_digest and report["candidate_digest"] != expected_digest:
            raise DigestMismatchError("Pack bytes changed since preview")
        return self.store.stage_pack(
            pack_key=pack_key,
            scope=scope,
            owner=owner,
            pack_id=pack_dir.name,
            operator_id=operator_id,
            idempotency_key=idempotency_key,
            expected_generation=expected_generation,
            report=report,
        )

    def approve(
        self,
        *,
        import_id: str,
        approver_id: str,
        expected_digest: str,
    ) -> dict[str, Any]:
        if not str(approver_id or "").strip():
            raise PackValidationError("approver_id is required")
        return self.store.approve_import(
            import_id=import_id,
            approver_id=approver_id,
            expected_digest=expected_digest,
        )

    def publish(
        self,
        *,
        import_id: str,
        publisher_id: str,
        expected_generation: int,
        expected_digest: str,
        policy: str = "local_first",
    ) -> dict[str, Any]:
        if not str(publisher_id or "").strip():
            raise PackValidationError("publisher_id is required")
        return self.store.publish_import(
            import_id=import_id,
            publisher_id=publisher_id,
            expected_generation=expected_generation,
            expected_digest=expected_digest,
            policy=policy,
            vector_stores_enabled=self.vector_stores_enabled,
        )

    def rollback(
        self,
        *,
        pack_key: str,
        target_revision_id: str,
        expected_generation: int,
        operator_id: str,
        reason: str,
    ) -> dict[str, Any]:
        return self.store.rollback_pack(
            pack_key=pack_key,
            target_revision_id=target_revision_id,
            expected_generation=expected_generation,
            operator_id=operator_id,
            reason=reason,
        )

    def revoke(
        self,
        *,
        pack_key: str,
        operator_id: str,
        reason: str,
        doc_version_id: str | None = None,
        revision_id: str | None = None,
    ) -> dict[str, Any]:
        return self.store.revoke(
            pack_key=pack_key,
            doc_version_id=doc_version_id,
            revision_id=revision_id,
            operator_id=operator_id,
            reason=reason,
        )

    def create_snapshot(
        self,
        *,
        mission_id: str,
        project_id: str | None = None,
        scope: str = "organization",
        owner: str = "default",
    ) -> dict[str, Any]:
        return self.store.create_snapshot(
            mission_id=mission_id,
            project_id=project_id,
            scope=scope,
            owner=owner,
        )

    def query(
        self,
        query: str,
        *,
        scope: str = "organization",
        owner: str = "default",
        language: str = "general",
        agent_id: str | None = None,
        top_k: int = 5,
        snapshot_id: str | None = None,
        review_import_id: str | None = None,
    ) -> dict[str, Any]:
        docs: list[dict[str, Any]] = []
        search_fn = getattr(self.store, "search_eligible_documents", None)
        if callable(search_fn):
            try:
                prefiltered = search_fn(
                    query=query,
                    scope=scope,
                    owner=owner,
                    snapshot_id=snapshot_id,
                    review_import_id=review_import_id,
                    limit=max(top_k * 6, 50),
                )
                if len(prefiltered) >= top_k:
                    docs = prefiltered
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("search_eligible_documents fallback to full scan: %s", exc)
        if not docs:
            docs = self.store.list_eligible_documents(
                scope=scope,
                owner=owner,
                snapshot_id=snapshot_id,
                review_import_id=review_import_id,
            )
        hits = _rank_documents(
            docs,
            query=query,
            language=language,
            agent_id=agent_id,
            top_k=top_k,
        )
        return {
            "query": query,
            "scope": scope,
            "owner": owner,
            "language": language,
            "snapshot_id": snapshot_id,
            "review_import_id": review_import_id,
            "eligible_doc_count": len(docs),
            "results": hits,
        }


__all__ = [
    "DigestMismatchError",
    "GenerationConflictError",
    "IdempotencyConflictError",
    "InMemoryKnowledgePackStore",
    "InvalidStateError",
    "KnowledgePackError",
    "KnowledgePackService",
    "KnowledgePackStore",
    "LabelConflictError",
    "NotFoundError",
    "PackValidationError",
    "PostgresKnowledgePackStore",
    "chunk_document_text",
    "list_registered_packs",
    "make_pack_key",
    "resolve_registered_pack_dir",
    "upload_pack_archive",
]
