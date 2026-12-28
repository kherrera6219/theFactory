"""In-memory Knowledge Lake pack store matching PostgresKnowledgePackStore semantics."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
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
    _now_iso,
    _store_status_summary,
)
from .knowledge_pack_search import chunk_document_text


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

    def _check_label_conflict(self, rev: dict[str, Any]) -> None:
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

    def _replay_published_import(self, import_id: str, imp: dict[str, Any], policy: str) -> dict[str, Any]:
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
                return self._replay_published_import(import_id, imp, policy)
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
            self._check_label_conflict(rev)

            now = _now_iso()
            prior_rev_id = pack.get("active_revision_id")
            if (
                prior_rev_id
                and prior_rev_id in self.revisions
                and prior_rev_id != rev["revision_id"]
                and self.revisions[prior_rev_id]["state"] == "published"
            ):
                self.revisions[prior_rev_id]["state"] = "superseded"

            rev.update({"state": "published", "published_by": publisher_id, "published_at": now})
            pack.update({"active_revision_id": rev["revision_id"], "generation": int(pack["generation"]) + 1, "updated_at": now})
            imp.update({"state": "published", "updated_at": now})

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

    def _mark_doc_revoked(self, doc_version_id: str, pack_key: str, now: str, reason: str, revoked_doc_ids: set[str]) -> None:
        doc = self.documents.get(doc_version_id)
        if not doc or doc["pack_key"] != pack_key:
            raise NotFoundError(f"Document version '{doc_version_id}' not found")
        doc.update({"revoked": True, "revoked_at": now, "revoke_reason": reason})
        revoked_doc_ids.add(doc_version_id)

    def _is_doc_shared_in_other_live_revision(
        self, doc_version_id: str, excluded_revision_id: str
    ) -> bool:
        for other_rev_id, members in self.memberships.items():
            if other_rev_id == excluded_revision_id:
                continue
            other_rev = self.revisions.get(other_rev_id)
            if not other_rev or other_rev.get("state") == "revoked":
                continue
            if any(m["doc_version_id"] == doc_version_id for m in members):
                return True
        return False

    def _mark_revision_revoked(
        self,
        revision_id: str,
        pack_key: str,
        operator_id: str,
        now: str,
        reason: str,
        revoked_doc_ids: set[str],
    ) -> None:
        rev = self.revisions.get(revision_id)
        if not rev or rev["pack_key"] != pack_key:
            raise NotFoundError(f"Revision '{revision_id}' not found")
        rev.update({"state": "revoked", "revoked_by": operator_id, "revoked_at": now, "revoke_reason": reason})
        for mem in self.memberships.get(revision_id, []):
            dvid = mem["doc_version_id"]
            if self._is_doc_shared_in_other_live_revision(dvid, revision_id):
                continue
            d = self.documents.get(dvid)
            if d:
                d.update({"revoked": True, "revoked_at": now, "revoke_reason": reason})
                revoked_doc_ids.add(dvid)

    def _flag_affected_snapshots(
        self,
        pack_key: str,
        revision_id: str | None,
        revoked_doc_ids: set[str],
        now: str,
        reason: str,
    ) -> int:
        affected = 0
        for snap in self.snapshots.values():
            pinned_rev = (snap.get("pack_revisions_json") or {}).get(pack_key)
            if not pinned_rev:
                continue
            snap_doc_ids = {m["doc_version_id"] for m in self.memberships.get(pinned_rev, [])}
            if (revision_id and pinned_rev == revision_id) or (snap_doc_ids & revoked_doc_ids):
                snap.update({"flagged_for_review": True, "flag_reason": f"revoked:{reason}", "updated_at": now})
                affected += 1
        return affected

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
                self._mark_doc_revoked(doc_version_id, pack_key, now, reason, revoked_doc_ids)
            if revision_id:
                self._mark_revision_revoked(revision_id, pack_key, operator_id, now, reason, revoked_doc_ids)
            pack["auth_epoch"] = int(pack["auth_epoch"]) + 1
            pack["updated_at"] = now
            affected = self._flag_affected_snapshots(pack_key, revision_id, revoked_doc_ids, now, reason)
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
            snap: dict[str, Any] = {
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

    def _active_docs_for_revision(self, rev_id: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in self.memberships.get(rev_id, []):
            d = self.documents.get(m["doc_version_id"])
            if d and not d.get("revoked"):
                out.append({**dict(d), "revision_id": rev_id})
        return out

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
                return self._active_docs_for_revision(imp["revision_id"])

            if snapshot_id:
                snap = self.snapshots.get(snapshot_id)
                if not snap or snap["scope"] != scope or snap["owner"] != owner:
                    return []
                docs: list[dict[str, Any]] = []
                for pkey, rev_id in (snap.get("pack_revisions_json") or {}).items():
                    pack = self.packs.get(pkey)
                    rev = self.revisions.get(rev_id)
                    if (
                        pack
                        and pack["scope"] == scope
                        and pack["owner"] == owner
                        and (rev is None or rev.get("state") != "revoked")
                    ):
                        docs.extend(self._active_docs_for_revision(rev_id))
                return docs

            docs = []
            for pack in self.packs.values():
                if pack["scope"] != scope or pack["owner"] != owner:
                    continue
                rev_id = pack.get("active_revision_id")
                rev = self.revisions.get(rev_id) if rev_id else None
                if rev_id and rev and rev["state"] == "published":
                    docs.extend(self._active_docs_for_revision(rev_id))
            return docs

    def get_scope_auth_epoch(self, *, scope: str, owner: str) -> int:
        with self._lock:
            epoch = 0
            for pack in self.packs.values():
                if pack["scope"] == scope and pack["owner"] == owner:
                    epoch = max(epoch, int(pack.get("auth_epoch") or 1))
            return epoch

    def _matching_docs_for_revision(self, rev_id: str, wanted: set[str]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in self.memberships.get(rev_id, []):
            if str(m.get("logical_doc_id") or "") not in wanted:
                continue
            d = self.documents.get(m["doc_version_id"])
            if d and not d.get("revoked"):
                out.append({**dict(d), "revision_id": rev_id})
        return out

    def get_documents_by_logical_ids(
        self,
        *,
        scope: str,
        owner: str,
        logical_ids: list[str],
        snapshot_id: str | None = None,
    ) -> list[dict[str, Any]]:
        wanted = {str(item) for item in logical_ids if str(item or "").strip()}
        if not wanted:
            return []
        with self._lock:
            if snapshot_id:
                snap = self.snapshots.get(snapshot_id)
                if not snap or snap["scope"] != scope or snap["owner"] != owner:
                    return []
                docs: list[dict[str, Any]] = []
                for pkey, rev_id in (snap.get("pack_revisions_json") or {}).items():
                    pack = self.packs.get(pkey)
                    rev = self.revisions.get(rev_id)
                    if (
                        pack
                        and pack["scope"] == scope
                        and pack["owner"] == owner
                        and (rev is None or rev.get("state") != "revoked")
                    ):
                        docs.extend(self._matching_docs_for_revision(rev_id, wanted))
                return docs

            docs = []
            for pack in self.packs.values():
                if pack["scope"] != scope or pack["owner"] != owner:
                    continue
                rev_id = pack.get("active_revision_id")
                rev = self.revisions.get(rev_id) if rev_id else None
                if rev_id and rev and rev["state"] == "published":
                    docs.extend(self._matching_docs_for_revision(rev_id, wanted))
            return docs

    def list_document_chunks(self, doc_version_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(c) for c in self.chunks.get(doc_version_id, [])]

    def resume_pending_jobs(self, *, revision_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            out: list[dict[str, Any]] = []
            for job in self.jobs.values():
                if revision_id and job["revision_id"] != revision_id:
                    continue
                if job["state"] == "queued":
                    out.append(dict(job))
            return out

    @staticmethod
    def _is_job_claimable(job: dict[str, Any], now_dt: datetime, max_retries: int) -> bool:
        state = str(job.get("state") or "")
        if state == "queued":
            return True
        if state == "failed" and int(job.get("retry_count") or 0) < max_retries:
            raw_ts = job.get("next_attempt_at")
        elif state == "leased":
            raw_ts = job.get("lease_expires_at")
            if not raw_ts:
                return False
        else:
            return False
        if not raw_ts:
            return True
        try:
            return datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00")) <= now_dt
        except ValueError:
            return True

    def claim_pending_jobs(
        self,
        *,
        worker_id: str,
        revision_id: str | None = None,
        limit: int = 50,
        max_retries: int = 5,
        lease_seconds: int = 120,
    ) -> list[dict[str, Any]]:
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
                if not self._is_job_claimable(job, now_dt, max_retries):
                    continue
                job.update({"state": "leased", "lease_owner": str(worker_id or "orchestrator-worker"), "lease_expires_at": expires_iso, "updated_at": now_iso})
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
                job["next_attempt_at"] = (
                    datetime.now(UTC) + timedelta(seconds=backoff_seconds)
                ).isoformat()
            elif state != "failed":
                job["next_attempt_at"] = None
            job["updated_at"] = _now_iso()
            return dict(job)
