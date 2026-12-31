"""PostgreSQL read, search, and worker-queue methods for PostgresKnowledgePackStore."""

from __future__ import annotations

import sys
from typing import Any

from .storage_core import _json_to_dict, _json_to_list, _to_iso, get_connection


def _get_connection() -> Any:
    """Resolve ``get_connection`` through ``knowledge_pack_service`` if monkeypatched."""
    facade = sys.modules.get("orchestrator.knowledge_pack_service")
    if facade is not None and hasattr(facade, "get_connection"):
        return facade.get_connection()
    return get_connection()


class _PostgresKnowledgePackQueriesMixin:
    """Read, search, snapshot lookup, and durable job-queue operations on V015 tables."""

    def get_pack(self, pack_key: str) -> dict[str, Any] | None:
        with _get_connection() as conn:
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
        with _get_connection() as conn:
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
        with _get_connection() as conn:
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
        with _get_connection() as conn:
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

    def list_revisions(self, pack_key: str, *, limit: int = 200) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 500))
        with _get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT revision_id, pack_key, release_label, candidate_digest,
                           parent_revision_id, state, approval_actor, approved_at,
                           published_by, published_at, revoked_by, revoked_at, created_at
                    FROM knowledge_revisions
                    WHERE pack_key = %s
                    ORDER BY created_at DESC
                    LIMIT %s
                    """,
                    (pack_key, safe_limit),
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
        self,
        *,
        revision_id: str | None = None,
        state: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 2000))
        with _get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT job_id, pack_key, revision_id, doc_version_id, target_store,
                           operation, index_profile, state, retry_count, created_at, updated_at
                    FROM knowledge_jobs
                    WHERE (%s::text IS NULL OR revision_id = %s)
                      AND (%s::text IS NULL OR state = %s)
                    ORDER BY created_at ASC
                    LIMIT %s
                    """,
                    (revision_id, revision_id, state, state, safe_limit),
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

    def get_snapshot(self, snapshot_id: str) -> dict[str, Any] | None:
        with _get_connection() as conn:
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
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 2000))
        with _get_connection() as conn:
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
                        LIMIT %s
                        """,
                        (review_import_id, scope, owner, safe_limit),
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
                        JOIN knowledge_revisions r ON r.revision_id = kv.value
                        JOIN knowledge_memberships m ON m.revision_id = kv.value
                        JOIN knowledge_documents d ON d.doc_version_id = m.doc_version_id
                        WHERE s.snapshot_id = %s AND s.scope = %s AND s.owner = %s
                          AND p.scope = %s AND p.owner = %s
                          AND r.state <> 'revoked' AND d.revoked = FALSE
                        LIMIT %s
                        """,
                        (snapshot_id, scope, owner, scope, owner, safe_limit),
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
                        LIMIT %s
                        """,
                        (scope, owner, safe_limit),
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
        with _get_connection() as conn:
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
                        JOIN knowledge_revisions r ON r.revision_id = kv.value
                        JOIN knowledge_memberships m ON m.revision_id = kv.value
                        JOIN knowledge_documents d ON d.doc_version_id = m.doc_version_id
                        JOIN knowledge_chunks c ON c.doc_version_id = d.doc_version_id
                        WHERE s.snapshot_id = %s AND s.scope = %s AND s.owner = %s
                          AND p.scope = %s AND p.owner = %s
                          AND r.state <> 'revoked' AND d.revoked = FALSE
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

    def get_scope_auth_epoch(self, *, scope: str, owner: str) -> int:
        """Return max auth_epoch for ``(scope, owner)`` without loading documents."""
        with _get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT COALESCE(MAX(auth_epoch), 0)
                    FROM knowledge_packs
                    WHERE scope = %s AND owner = %s
                    """,
                    (scope, owner),
                )
                row = cur.fetchone()
        return int(row[0] or 0) if row else 0

    def get_documents_by_logical_ids(
        self,
        *,
        scope: str,
        owner: str,
        logical_ids: list[str],
        snapshot_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Rehydrate only specific eligible documents by ``logical_doc_id``."""
        ids = [str(item) for item in logical_ids if str(item or "").strip()]
        if not ids:
            return []
        with _get_connection() as conn:
            with conn.cursor() as cur:
                if snapshot_id:
                    cur.execute(
                        """
                        SELECT d.doc_version_id, d.pack_key, kv.value, d.logical_doc_id,
                               d.library, d.language, d.title, d.summary, d.deliverable,
                               d.source, d.url, d.agents_json, d.full_text, d.normalized_sha256
                        FROM knowledge_snapshots s
                        CROSS JOIN LATERAL jsonb_each_text(s.pack_revisions_json) AS kv(key, value)
                        JOIN knowledge_packs p ON p.pack_key = kv.key
                        JOIN knowledge_revisions r ON r.revision_id = kv.value
                        JOIN knowledge_memberships m ON m.revision_id = kv.value
                        JOIN knowledge_documents d ON d.doc_version_id = m.doc_version_id
                        WHERE s.snapshot_id = %s AND s.scope = %s AND s.owner = %s
                          AND p.scope = %s AND p.owner = %s
                          AND r.state <> 'revoked' AND d.revoked = FALSE
                          AND d.logical_doc_id = ANY(%s)
                        """,
                        (snapshot_id, scope, owner, scope, owner, ids),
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
                          AND d.logical_doc_id = ANY(%s)
                        """,
                        (scope, owner, ids),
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

    def list_document_chunks(
        self, doc_version_id: str, *, limit: int = 500
    ) -> list[dict[str, Any]]:
        """Return ordered V015 ``knowledge_chunks`` for one document version."""
        safe_limit = max(1, min(int(limit), 2000))
        with _get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT chunk_id, doc_version_id, section_path, seq,
                           char_start, char_end, text_digest, chunk_text
                    FROM knowledge_chunks
                    WHERE doc_version_id = %s
                    ORDER BY seq ASC
                    LIMIT %s
                    """,
                    (doc_version_id, safe_limit),
                )
                rows = cur.fetchall()
        return [
            {
                "chunk_id": r[0],
                "doc_version_id": r[1],
                "section_path": r[2],
                "seq": int(r[3]),
                "char_start": int(r[4]),
                "char_end": int(r[5]),
                "text_digest": r[6],
                "chunk_text": r[7],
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
        with _get_connection() as conn:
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
        with _get_connection() as conn:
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
        with _get_connection() as conn:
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
