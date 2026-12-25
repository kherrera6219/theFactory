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

Domain logic is modularized across:
- ``knowledge_pack_catalog``   : domain exceptions, catalog/archive upload, job-plan helpers, Store Protocol.
- ``knowledge_pack_search``    : deterministic document chunking and weighted lexical ranking.
- ``knowledge_pack_storage``   : thread-safe ``InMemoryKnowledgePackStore``.
- ``knowledge_pack_pg_queries``: PostgreSQL V015 read, search, and worker-queue mixin.
- ``knowledge_pack_pg_store``  : PostgreSQL V015 transactional lifecycle write store.

All public and helper symbols remain re-exported here for full backward compatibility.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any

from .knowledge_pack_catalog import (  # noqa: F401
    MAX_PACK_ARCHIVE_BYTES,
    MAX_PACK_ARCHIVE_FILES,
    MAX_PACK_EXTRACTED_BYTES,
    PARSER_VERSION,
    POLICY_VERSION,
    TOKENIZER_VERSION,
    VALID_SCOPES,
    DigestMismatchError,
    GenerationConflictError,
    IdempotencyConflictError,
    InvalidStateError,
    KnowledgePackError,
    KnowledgePackStore,
    LabelConflictError,
    NotFoundError,
    PackValidationError,
    _build_job_plan,
    _catalog_roots,
    _make_chunk_id,
    _make_doc_version_id,
    _make_job_id,
    _now_iso,
    _sha256_text,
    _store_status_summary,
    list_registered_packs,
    make_pack_key,
    resolve_registered_pack_dir,
    upload_pack_archive,
)
from .knowledge_pack_importer import (  # noqa: F401
    _tokenize,
    preview_pack,
    resolve_agent_id,
    strip_document_bodies,
)
from .knowledge_pack_pg_store import PostgresKnowledgePackStore  # noqa: F401
from .knowledge_pack_search import (  # noqa: F401
    _HEADING_SPLIT_RE,
    DEFAULT_CHUNK_MAX_CHARS,
    DEFAULT_CHUNK_TARGET_CHARS,
    _rank_documents,
    chunk_document_text,
)
from .knowledge_pack_storage import InMemoryKnowledgePackStore  # noqa: F401
from .storage_core import _json_to_dict, _json_to_list, _to_iso, get_connection  # noqa: F401

LOGGER = logging.getLogger(__name__)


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
        target = (
            self.extra_catalog_dirs[0]
            if self.extra_catalog_dirs
            else Path(tempfile.gettempdir()) / "thefactory-knowledge-packs"
        )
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
