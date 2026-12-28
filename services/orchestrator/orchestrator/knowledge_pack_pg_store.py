"""PostgreSQL transactional write store for Knowledge Lake V015 tables."""

from __future__ import annotations

import uuid
from typing import Any

from .knowledge_pack_catalog import (
    POLICY_VERSION,
    DigestMismatchError,
    GenerationConflictError,
    IdempotencyConflictError,
    InvalidStateError,
    LabelConflictError,
    NotFoundError,
    PackValidationError,
    _build_job_plan,
    _make_chunk_id,
    _make_doc_version_id,
    _store_status_summary,
)
from .knowledge_pack_pg_queries import _get_connection, _PostgresKnowledgePackQueriesMixin
from .knowledge_pack_search import chunk_document_text
from .storage_core import _to_iso, safe_pg_json_dumps


class PostgresKnowledgePackStore(_PostgresKnowledgePackQueriesMixin):
    """PostgreSQL-backed store using V015 additive ``knowledge_*`` tables."""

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
        with _get_connection() as conn:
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
                            safe_pg_json_dumps(report.get("editorial") or {}),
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
                                safe_pg_json_dumps(doc["agents"]),
                                int(doc["raw_bytes"]),
                                doc["raw_sha256"],
                                doc["normalized_sha256"],
                                doc["text"],
                                safe_pg_json_dumps({"agent_numbers": list(doc.get("agent_numbers") or [])}),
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
                            (rev_id, doc["id"], canonical_dvid, safe_pg_json_dumps(doc["agents"]), idx),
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
                            safe_pg_json_dumps(counts),
                            safe_pg_json_dumps(report.get("diff") or {}),
                        ),
                    )
        saved = self.get_import(import_id)
        return {**(saved or {}), "idempotent_replay": False}

    def approve_import(
        self, *, import_id: str, approver_id: str, expected_digest: str
    ) -> dict[str, Any]:
        with _get_connection() as conn:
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
        with _get_connection() as conn:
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
        with _get_connection() as conn:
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
                        raise NotFoundError(
                            f"Revision '{target_revision_id}' not found in '{pack_key}'"
                        )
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
        with _get_connection() as conn:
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
                            WHERE m.revision_id = %s
                              AND m.doc_version_id = d.doc_version_id
                              AND NOT EXISTS (
                                  SELECT 1
                                  FROM knowledge_memberships m2
                                  JOIN knowledge_revisions r2 ON r2.revision_id = m2.revision_id
                                  WHERE m2.doc_version_id = d.doc_version_id
                                    AND m2.revision_id <> %s
                                    AND r2.state <> 'revoked'
                              )
                            RETURNING d.doc_version_id
                            """,
                            (reason, revision_id, revision_id),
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
        with _get_connection() as conn:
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
                        (snap_id, mission_id, project_id, scope, owner, safe_pg_json_dumps(pinned)),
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
