"""Behavioral unit tests driving Knowledge Pack, Mission Flow v2, and Orchestrator helpers >= 82%."""

from __future__ import annotations

import asyncio
import io
import json
import stat
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from orchestrator import (
    build_tiers,
    compliance_scanner,
    expanded_roles,
    knowledge_pack_catalog,
    knowledge_pack_pg_queries,
    knowledge_pack_pg_store,
    knowledge_pack_service,
    knowledge_pack_worker,
    lifecycle_interface,
    project_bus,
    system_maintenance,
)
from orchestrator.llm_delegation import prompts, providers_clients
from orchestrator.mission_flow_v2 import (
    build_merge_helpers,
    build_wave_gates,
    delivery_artifacts,
    delivery_docs_and_exports,
    runtime_qc_helpers,
)
from orchestrator.models import MissionState

# ---------------------------------------------------------------------------
# Fake PostgreSQL connection/cursor for knowledge_pack_pg_store & _queries
# ---------------------------------------------------------------------------


class _FakeCursor:
    def __init__(self, fetchone_seq: list[Any] | None = None, fetchall_seq: list[Any] | None = None, rowcount: int = 1) -> None:
        self.fetchone_seq = list(fetchone_seq or [])
        self.fetchall_seq = list(fetchall_seq or [])
        self.rowcount = rowcount
        self.executed: list[tuple[str, Any]] = []

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *_args: Any) -> None:
        return None

    def execute(self, sql: str, params: Any = None) -> None:
        self.executed.append((sql, params))

    def fetchone(self) -> Any:
        return self.fetchone_seq.pop(0) if self.fetchone_seq else None

    def fetchall(self) -> list[Any]:
        return self.fetchall_seq.pop(0) if self.fetchall_seq else []


class _FakeConn:
    def __init__(self, cur: _FakeCursor) -> None:
        self.cur = cur

    def __enter__(self) -> _FakeConn:
        return self

    def __exit__(self, *_args: Any) -> None:
        return None

    def transaction(self) -> _FakeConn:
        return self

    def cursor(self) -> _FakeCursor:
        return self.cur


def _import_row(state: str = "staged", digest: str = "d" * 64) -> tuple[Any, ...]:
    now = datetime.now(UTC)
    return (
        "kimp_1",
        "organization/default/p1",
        "organization",
        "default",
        "p1",
        "idem-1",
        digest,
        0,
        "stage",
        state,
        "op-1",
        "krev_1",
        {"eligible": 1},
        {},
        [],
        0.0,
        now,
        now,
    )


def _doc_row() -> tuple[Any, ...]:
    return (
        "kdoc_1",
        "organization/default/p1",
        "krev_1",
        "L1",
        "lib",
        "python",
        "Title",
        "Summary",
        "Deliv",
        "src",
        "https://example.test",
        ["AGENT-01-PM"],
        "Full text body",
        "n" * 64,
    )


def test_knowledge_pack_pg_queries_all_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    store = knowledge_pack_pg_store.PostgresKnowledgePackStore()
    now = datetime.now(UTC)

    # get_pack present & missing
    cur = _FakeCursor(fetchone_seq=[("organization/default/p1", "organization", "default", "p1", "krev_1", 1, 2, now, now), None])
    monkeypatch.setattr(knowledge_pack_pg_queries, "_get_connection", lambda: _FakeConn(cur))
    assert store.get_pack("organization/default/p1")["generation"] == 1
    assert store.get_pack("missing") is None

    # get_active_documents_map
    cur = _FakeCursor(fetchall_seq=[[("L1", "kdoc_1", "r" * 64, "n" * 64, ["A"], "sum", "url", "src", "lib", "deliv")]])
    monkeypatch.setattr(knowledge_pack_pg_queries, "_get_connection", lambda: _FakeConn(cur))
    assert "L1" in store.get_active_documents_map("organization/default/p1")

    # get_import_by_idempotency / get_import
    cur = _FakeCursor(fetchone_seq=[_import_row(), _import_row(state="approved")])
    monkeypatch.setattr(knowledge_pack_pg_queries, "_get_connection", lambda: _FakeConn(cur))
    assert store.get_import_by_idempotency("idem-1")["state"] == "staged"
    assert store.get_import("kimp_1")["state"] == "approved"

    # list_revisions / list_jobs / resume_pending_jobs
    cur = _FakeCursor(
        fetchall_seq=[
            [("krev_1", "p", "1.0", "d" * 64, None, "published", "a", now, "b", now, None, None, now)],
            [("j1", "p", "r", "d", "qdrant", "upsert", "default", "queued", 0, now, now)],
            [("j1", "p", "r", "d", "qdrant", "upsert", "default", "queued", 0, now, now)],
        ]
    )
    monkeypatch.setattr(knowledge_pack_pg_queries, "_get_connection", lambda: _FakeConn(cur))
    assert store.list_revisions("p")[0]["state"] == "published"
    assert store.list_jobs(revision_id="r")[0]["job_id"] == "j1"
    assert store.resume_pending_jobs(revision_id="r")[0]["state"] == "queued"

    # get_snapshot present & missing
    cur = _FakeCursor(fetchone_seq=[("ks1", "m1", "pr1", "organization", "default", {"p": "r"}, False, None, now, now), None])
    monkeypatch.setattr(knowledge_pack_pg_queries, "_get_connection", lambda: _FakeConn(cur))
    assert store.get_snapshot("ks1")["snapshot_id"] == "ks1"
    assert store.get_snapshot("missing") is None

    # list_eligible_documents across all 3 branches
    cur = _FakeCursor(fetchall_seq=[[_doc_row()], [_doc_row()], [_doc_row()]])
    monkeypatch.setattr(knowledge_pack_pg_queries, "_get_connection", lambda: _FakeConn(cur))
    assert len(store.list_eligible_documents(scope="organization", owner="default", review_import_id="imp")) == 1
    assert len(store.list_eligible_documents(scope="organization", owner="default", snapshot_id="ks1")) == 1
    assert len(store.list_eligible_documents(scope="organization", owner="default")) == 1

    # search_eligible_documents empty + all 3 branches
    assert store.search_eligible_documents(query="   ", scope="organization", owner="default") == []
    cur = _FakeCursor(fetchall_seq=[[_doc_row()], [_doc_row()], [_doc_row()]])
    monkeypatch.setattr(knowledge_pack_pg_queries, "_get_connection", lambda: _FakeConn(cur))
    assert len(store.search_eligible_documents(query="q", scope="organization", owner="default", review_import_id="imp")) == 1
    assert len(store.search_eligible_documents(query="q", scope="organization", owner="default", snapshot_id="ks1")) == 1
    assert len(store.search_eligible_documents(query="q", scope="organization", owner="default")) == 1

    # claim_pending_jobs, get_document_version, update_job_state
    cur = _FakeCursor(
        fetchall_seq=[[("j1", "p", "r", "d", "qdrant", "upsert", "default", "leased", 0, "w1", now, now, now)]],
        fetchone_seq=[
            ("kdoc_1", "p", "organization", "default", "L1", "lib", "py", "T", "S", "D", "src", "u", ["A"], "r", "n", "body", False),
            None,
            ("j1", "verified", 0, now),
            None,
        ],
    )
    monkeypatch.setattr(knowledge_pack_pg_queries, "_get_connection", lambda: _FakeConn(cur))
    assert store.claim_pending_jobs(worker_id="w1")[0]["lease_owner"] == "w1"
    assert store.get_document_version("kdoc_1")["logical_doc_id"] == "L1"
    assert store.get_document_version("missing") is None
    assert store.update_job_state("j1", state="verified")["state"] == "verified"
    assert store.update_job_state("missing", state="verified") is None


def test_knowledge_pack_pg_store_lifecycle(monkeypatch: pytest.MonkeyPatch) -> None:
    store = knowledge_pack_pg_store.PostgresKnowledgePackStore()
    now = datetime.now(UTC)
    report = {
        "version": "1.0.0",
        "candidate_digest": "d" * 64,
        "eligible_count": 1,
        "total_raw_bytes": 100,
        "excluded_unlisted_files": [],
        "documents": [
            {
                "id": "L1",
                "file": "doc.md",
                "library": "lib",
                "language": "python",
                "title": "Doc",
                "summary": "Sum",
                "deliverable": "Deliv",
                "source": "src",
                "url": "https://example.test",
                "agents": ["AGENT-01-PM"],
                "raw_bytes": 100,
                "raw_sha256": "r" * 64,
                "normalized_sha256": "n" * 64,
                "text": "# Heading\nBody content here.",
            }
        ],
    }

    # idempotent replay + conflict
    monkeypatch.setattr(store, "get_import_by_idempotency", lambda _k: {"pack_key": "organization/default/p1", "candidate_digest": "d" * 64, "operation": "stage"})
    assert store.stage_pack(pack_key="organization/default/p1", scope="organization", owner="default", pack_id="p1", operator_id="op", idempotency_key="k1", expected_generation=0, report=report)["idempotent_replay"] is True
    with pytest.raises(knowledge_pack_catalog.IdempotencyConflictError):
        store.stage_pack(pack_key="organization/default/other", scope="organization", owner="default", pack_id="p1", operator_id="op", idempotency_key="k1", expected_generation=0, report=report)

    # fresh stage
    monkeypatch.setattr(store, "get_import_by_idempotency", lambda _k: None)
    monkeypatch.setattr(store, "get_import", lambda _id: {"import_id": _id, "state": "staged"})
    cur = _FakeCursor(fetchone_seq=[(None,), ("kdoc_1",)])
    monkeypatch.setattr(knowledge_pack_pg_store, "_get_connection", lambda: _FakeConn(cur))
    assert store.stage_pack(pack_key="organization/default/p1", scope="organization", owner="default", pack_id="p1", operator_id="op", idempotency_key="k2", expected_generation=0, report=report)["idempotent_replay"] is False

    # approve_import: missing, digest mismatch, already approved, invalid state, success
    cur = _FakeCursor(fetchone_seq=[None, ("x" * 64, "staged", "r1"), ("d" * 64, "approved", "r1"), ("d" * 64, "published", "r1"), ("d" * 64, "staged", "r1")])
    monkeypatch.setattr(knowledge_pack_pg_store, "_get_connection", lambda: _FakeConn(cur))
    with pytest.raises(knowledge_pack_catalog.NotFoundError):
        store.approve_import(import_id="i", approver_id="a", expected_digest="d" * 64)
    with pytest.raises(knowledge_pack_catalog.DigestMismatchError):
        store.approve_import(import_id="i", approver_id="a", expected_digest="d" * 64)
    assert store.approve_import(import_id="i", approver_id="a", expected_digest="d" * 64)["state"] == "staged"
    with pytest.raises(knowledge_pack_catalog.InvalidStateError):
        store.approve_import(import_id="i", approver_id="a", expected_digest="d" * 64)
    assert store.approve_import(import_id="i", approver_id="a", expected_digest="d" * 64)["approval_actor"] == "a"

    # publish_import: missing, digest mismatch, replay, not approved, stale gen, label conflict, success
    monkeypatch.setattr(store, "list_jobs", lambda **_kw: [{"target_store": "qdrant", "state": "queued"}])
    cur = _FakeCursor(
        fetchone_seq=[
            None,
            ("pk", "x" * 64, "approved", "r1"),
            ("pk", "d" * 64, "published", "r1"), (2,),
            ("pk", "d" * 64, "staged", "r1"),
            ("pk", "d" * 64, "approved", "r1"), ("r0", 1),
            ("pk", "d" * 64, "approved", "r1"), ("r0", 0), ("1.0", "d" * 64), (1,),
            ("pk", "d" * 64, "approved", "r1"), ("r0", 0), ("1.0", "d" * 64), None,
        ],
        fetchall_seq=[[("kdoc_1",)]],
    )
    monkeypatch.setattr(knowledge_pack_pg_store, "_get_connection", lambda: _FakeConn(cur))
    with pytest.raises(knowledge_pack_catalog.NotFoundError):
        store.publish_import(import_id="i", publisher_id="p", expected_generation=0, expected_digest="d" * 64, policy="local_first", vector_stores_enabled={})
    with pytest.raises(knowledge_pack_catalog.DigestMismatchError):
        store.publish_import(import_id="i", publisher_id="p", expected_generation=0, expected_digest="d" * 64, policy="local_first", vector_stores_enabled={})
    assert store.publish_import(import_id="i", publisher_id="p", expected_generation=0, expected_digest="d" * 64, policy="local_first", vector_stores_enabled={})["idempotent_replay"] is True
    with pytest.raises(knowledge_pack_catalog.InvalidStateError):
        store.publish_import(import_id="i", publisher_id="p", expected_generation=0, expected_digest="d" * 64, policy="local_first", vector_stores_enabled={})
    with pytest.raises(knowledge_pack_catalog.GenerationConflictError):
        store.publish_import(import_id="i", publisher_id="p", expected_generation=0, expected_digest="d" * 64, policy="local_first", vector_stores_enabled={})
    with pytest.raises(knowledge_pack_catalog.LabelConflictError):
        store.publish_import(import_id="i", publisher_id="p", expected_generation=0, expected_digest="d" * 64, policy="local_first", vector_stores_enabled={})
    pub = store.publish_import(import_id="i", publisher_id="p", expected_generation=0, expected_digest="d" * 64, policy="local_first", vector_stores_enabled={"qdrant": True})
    assert pub["generation"] == 1 and pub["idempotent_replay"] is False

    # rollback_pack: missing pack, stale gen, missing rev, invalid state, success
    cur = _FakeCursor(fetchone_seq=[None, ("r1", 2), ("r1", 1), None, ("r1", 1), ("staged",), ("r1", 1), ("superseded",)])
    monkeypatch.setattr(knowledge_pack_pg_store, "_get_connection", lambda: _FakeConn(cur))
    with pytest.raises(knowledge_pack_catalog.NotFoundError):
        store.rollback_pack(pack_key="pk", target_revision_id="r0", expected_generation=1, operator_id="op", reason="bad")
    with pytest.raises(knowledge_pack_catalog.GenerationConflictError):
        store.rollback_pack(pack_key="pk", target_revision_id="r0", expected_generation=1, operator_id="op", reason="bad")
    with pytest.raises(knowledge_pack_catalog.NotFoundError):
        store.rollback_pack(pack_key="pk", target_revision_id="r0", expected_generation=1, operator_id="op", reason="bad")
    with pytest.raises(knowledge_pack_catalog.InvalidStateError):
        store.rollback_pack(pack_key="pk", target_revision_id="r0", expected_generation=1, operator_id="op", reason="bad")
    assert store.rollback_pack(pack_key="pk", target_revision_id="r0", expected_generation=1, operator_id="op", reason="revert")["generation"] == 2

    # revoke: validation, missing pack, doc+rev success
    with pytest.raises(knowledge_pack_catalog.PackValidationError):
        store.revoke(pack_key="pk", doc_version_id=None, revision_id=None, operator_id="op", reason="r")
    cur = _FakeCursor(fetchone_seq=[None, (1,)], fetchall_seq=[[("kdoc_2",)]])
    monkeypatch.setattr(knowledge_pack_pg_store, "_get_connection", lambda: _FakeConn(cur))
    with pytest.raises(knowledge_pack_catalog.NotFoundError):
        store.revoke(pack_key="pk", doc_version_id="kdoc_1", revision_id=None, operator_id="op", reason="r")
    revoked = store.revoke(pack_key="pk", doc_version_id="kdoc_1", revision_id="r1", operator_id="op", reason="bad")
    assert revoked["auth_epoch"] == 2 and "kdoc_2" in revoked["revoked_doc_version_ids"]

    # create_snapshot
    cur = _FakeCursor(fetchall_seq=[[("pk", "r1")]], fetchone_seq=[(now, now)])
    monkeypatch.setattr(knowledge_pack_pg_store, "_get_connection", lambda: _FakeConn(cur))
    snap = store.create_snapshot(mission_id="m1", project_id="p1", scope="organization", owner="default")
    assert snap["pack_revisions_json"] == {"pk": "r1"}


# ---------------------------------------------------------------------------
# knowledge_pack_catalog, _service, _worker
# ---------------------------------------------------------------------------


def _make_pack_zip(files: dict[str, str], *, symlink: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            info = zipfile.ZipInfo(name)
            if symlink:
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, content)
    return buf.getvalue()


def test_knowledge_pack_catalog_upload_and_errors(tmp_path: Path) -> None:
    with pytest.raises(knowledge_pack_catalog.PackValidationError):
        knowledge_pack_catalog.make_pack_key("bad", "default", "p1")
    with pytest.raises(knowledge_pack_catalog.PackValidationError):
        knowledge_pack_catalog.make_pack_key("organization", "default", "../escape")
    assert knowledge_pack_catalog.make_pack_key("project", "org", "p1") == "project/org/p1"

    assert knowledge_pack_catalog._store_status_summary(
        [{"target_store": "qdrant", "state": "verified"}, {"target_store": "milvus", "state": "failed"}, {"target_store": "neo4j", "state": "queued"}, {"target_store": "sigma", "state": "disabled"}]
    ) == {"postgres": "ready", "qdrant": "verified", "milvus": "failed", "neo4j": "pending", "sigma": "disabled"}

    with pytest.raises(knowledge_pack_catalog.PackValidationError):
        knowledge_pack_catalog.upload_pack_archive(b"", tmp_path)
    with pytest.raises(knowledge_pack_catalog.PackValidationError):
        knowledge_pack_catalog.upload_pack_archive(b"not-a-zip", tmp_path)
    with pytest.raises(knowledge_pack_catalog.PackValidationError):
        knowledge_pack_catalog.upload_pack_archive(_make_pack_zip({"../evil.txt": "x"}), tmp_path)
    with pytest.raises(knowledge_pack_catalog.PackValidationError):
        knowledge_pack_catalog.upload_pack_archive(_make_pack_zip({"link": "target"}, symlink=True), tmp_path)
    with pytest.raises(knowledge_pack_catalog.PackValidationError):
        knowledge_pack_catalog.upload_pack_archive(_make_pack_zip({"only.txt": "x"}), tmp_path)

    valid_zip = _make_pack_zip({"sub/manifest.json": json.dumps({"pack_id": "demo"})})
    with patch.object(knowledge_pack_catalog, "preview_pack", return_value={"pack_id": "demo", "valid": True, "validation_errors": [], "documents": []}):
        res = knowledge_pack_catalog.upload_pack_archive(valid_zip, tmp_path / "dest")
    assert res["pack_id"] == "demo"
    assert (tmp_path / "dest" / "demo" / "manifest.json").is_file()

    # overwrite existing pack safely
    with patch.object(knowledge_pack_catalog, "preview_pack", return_value={"pack_id": "demo", "valid": True, "validation_errors": [], "documents": []}):
        res2 = knowledge_pack_catalog.upload_pack_archive(valid_zip, tmp_path / "dest")
    assert res2["source"] == "custom"

    with pytest.raises(knowledge_pack_catalog.NotFoundError):
        knowledge_pack_catalog.resolve_registered_pack_dir(tmp_path / "missing", "demo")
    with pytest.raises(knowledge_pack_catalog.PackValidationError):
        knowledge_pack_catalog.resolve_registered_pack_dir(tmp_path / "dest", "../demo")
    with pytest.raises(knowledge_pack_catalog.NotFoundError):
        knowledge_pack_catalog.resolve_registered_pack_dir(tmp_path / "dest", "absent")
    assert knowledge_pack_catalog.resolve_registered_pack_dir(tmp_path / "dest", "demo").name == "demo"


def test_knowledge_pack_service_branches(tmp_path: Path) -> None:
    pack_dir = tmp_path / "catalog" / "demo"
    pack_dir.mkdir(parents=True)
    (pack_dir / "manifest.json").write_text("{}", encoding="utf-8")

    store = knowledge_pack_service.InMemoryKnowledgePackStore()
    svc = knowledge_pack_service.KnowledgePackService(store, catalog_dir=tmp_path / "catalog")
    with patch.object(knowledge_pack_service, "preview_pack", return_value={"pack_id": "demo", "version": "1.0", "release_status": "active", "eligible_count": 0, "total_raw_bytes": 0, "candidate_digest": "c" * 64, "valid": True, "validation_errors": [], "documents": []}):
        assert len(svc.list_packs()) == 1
        assert svc.preview("demo")["pack_key"] == "organization/default/demo"
        with pytest.raises(knowledge_pack_service.PackValidationError):
            svc.stage("demo", operator_id="op", idempotency_key="")
        with pytest.raises(knowledge_pack_service.DigestMismatchError):
            svc.stage("demo", operator_id="op", idempotency_key="k1", expected_digest="x" * 64)
        with pytest.raises(knowledge_pack_service.PackValidationError):
            svc.approve(import_id="i", approver_id="", expected_digest="x" * 64)
        with pytest.raises(knowledge_pack_service.PackValidationError):
            svc.publish(import_id="i", publisher_id="", expected_generation=0, expected_digest="x" * 64)

    with patch.object(knowledge_pack_service, "upload_pack_archive", return_value={"pack_id": "u"}):
        assert svc.upload_archive(b"zip", pack_name="u")["pack_id"] == "u"

    # query fallback when search_eligible_documents raises
    store.search_eligible_documents = MagicMock(side_effect=RuntimeError("no fts"))  # type: ignore[attr-defined]
    res = svc.query("hello", scope="organization", owner="default")
    assert res["eligible_doc_count"] == 0


def test_knowledge_pack_worker_default_helpers_and_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = SimpleNamespace(
        knowledge_embedding_provider="gemini",
        knowledge_embedding_model="text-embed",
        qdrant_enabled=True,
        milvus_enabled=True,
        qdrant_vector_size=64,
        milvus_vector_size=64,
    )
    doc = {
        "pack_key": "pk",
        "doc_version_id": "dv1",
        "logical_doc_id": "L1",
        "language": "python",
        "library": "lib",
        "normalized_sha256": "n" * 64,
        "full_text": "hello world",
        "title": "T",
    }

    with (
        patch("orchestrator.knowledge_embeddings.vector_for_content", return_value=[0.1, 0.2]),
        patch("orchestrator.qdrant_store.upsert_knowledge"),
        patch("orchestrator.qdrant_store.point_exists", return_value=True),
        patch("orchestrator.milvus_store.upsert_knowledge"),
        patch("orchestrator.milvus_store.point_exists", return_value=True),
        patch("orchestrator.neo4j_store.upsert_knowledge"),
        patch("orchestrator.knowledge_lake.broadcast_knowledge_ready", return_value=True),
    ):
        assert knowledge_pack_worker._default_embed_sync("hi", settings, doc=doc) == [0.1, 0.2]
        assert knowledge_pack_worker._default_qdrant_upsert(settings, doc, [0.1, 0.2]) is True
        assert knowledge_pack_worker._default_milvus_upsert(settings, doc, [0.1, 0.2]) is True
        assert knowledge_pack_worker._default_neo4j_upsert(settings, doc) is True
        assert knowledge_pack_worker._default_sigma_notify(settings, {"revision_id": "r1"}) is True

    assert knowledge_pack_worker._default_embed_sync("hi", None) is None
    assert knowledge_pack_worker._default_qdrant_upsert(None, doc, []) is False
    assert knowledge_pack_worker._default_milvus_upsert(None, doc, []) is False
    assert knowledge_pack_worker._default_neo4j_upsert(None, doc) is False
    assert knowledge_pack_worker._default_sigma_notify(None, {}) is False

    hits = knowledge_pack_worker._map_vector_hits(
        [
            "not-dict",
            {"content": {"kind": "other"}},
            {"content": {"kind": "knowledge_pack", "doc_version_id": "dv1", "logical_doc_id": "L1"}, "score": 0.9},
        ]
    )
    assert len(hits) == 1 and hits[0]["doc_version_id"] == "dv1"

    with (
        patch.object(knowledge_pack_worker, "_default_embed_sync", return_value=[0.1]),
        patch("orchestrator.qdrant_store.search_knowledge", return_value=[{"content": {"kind": "knowledge_pack", "doc_version_id": "dv1", "logical_doc_id": "L1"}, "score": 0.8}]),
        patch("orchestrator.milvus_store.search_knowledge", return_value=[]),
    ):
        qs = knowledge_pack_worker._build_default_qdrant_search(settings)
        ms = knowledge_pack_worker._build_default_milvus_search(settings)
        assert qs is not None and len(qs("q", "organization", "default", 5)) == 1
        assert ms is not None and ms("q", "organization", "default", 5) == []

    # process_pending_jobs covering sigma, missing doc_vid, revoked doc, neo4j, vector retry/dead_letter
    jobs = [
        {"job_id": "j-sig", "target_store": "sigma", "revision_id": "r1", "retry_count": 0},
        {"job_id": "j-miss", "target_store": "neo4j", "doc_version_id": None, "retry_count": 0},
        {"job_id": "j-rev", "target_store": "neo4j", "doc_version_id": "dv-rev", "retry_count": 0},
        {"job_id": "j-neo", "target_store": "neo4j", "doc_version_id": "dv1", "retry_count": 0},
        {"job_id": "j-vec-fail", "target_store": "qdrant", "doc_version_id": "dv1", "retry_count": 4},
        {"job_id": "j-unk", "target_store": "unknown", "doc_version_id": "dv1", "retry_count": 0},
    ]
    updates: list[tuple[str, str]] = []
    fake_store = SimpleNamespace(
        list_jobs=lambda revision_id=None, state=None: jobs if state == "queued" else [],
        get_document_version=lambda dvid: {"revoked": True} if dvid == "dv-rev" else {**doc, "scope": "organization", "owner": "default"},
        update_job_state=lambda jid, **kw: updates.append((jid, kw["state"])),
    )
    stats = knowledge_pack_worker.process_pending_jobs(
        fake_store,  # type: ignore[arg-type]
        embed_fn=lambda _t: [0.5],
        qdrant_upsert=lambda _d, _v: (_ for _ in ()).throw(RuntimeError("qdrant down")),
        neo4j_upsert=lambda _d: True,
        sigma_notify=lambda _j: True,
        max_retries=5,
    )
    assert stats["verified"] == 2
    assert stats["dead_letter"] == 1
    assert ("j-miss", "disabled") in updates and ("j-rev", "disabled") in updates

    # hybrid_query_packs denied, qdrant fail -> milvus fallback, cache hit
    fake_svc = SimpleNamespace(
        store=SimpleNamespace(
            list_eligible_documents=lambda **_kw: [doc],
            get_pack=lambda _k: {"auth_epoch": 1},
            get_scope_auth_epoch=lambda **_kw: 1,
        ),
        query=lambda *_a, **_kw: {"results": [{"id": "L1", "doc_version_id": "dv1", "pack_key": "pk", "score": 1.0}]},
    )
    denied = knowledge_pack_worker.hybrid_query_packs(fake_svc, query="hi", authorize_fn=lambda _s, _o: False)  # type: ignore[arg-type]
    assert denied["backend_used"] == "denied"
    cache = knowledge_pack_worker.ScopedResultCache()
    fb = knowledge_pack_worker.hybrid_query_packs(
        fake_svc,  # type: ignore[arg-type]
        query="hi",
        qdrant_search=lambda *_a: (_ for _ in ()).throw(RuntimeError("down")),
        milvus_search=lambda *_a: [{"doc_version_id": "dv1", "score": 0.7}],
        result_cache=cache,
    )
    assert fb["backend_used"] == "hybrid_milvus_fallback"
    hit = knowledge_pack_worker.hybrid_query_packs(fake_svc, query="hi", result_cache=cache)  # type: ignore[arg-type]
    assert hit["cache_hit"] is True


# ---------------------------------------------------------------------------
# mission_flow_v2: build_wave_gates
# ---------------------------------------------------------------------------


def test_build_wave_gates_all_outcomes() -> None:
    assert build_wave_gates._wave_ts_skip_reason("python", {}) == "non_typescript_target"
    assert build_wave_gates._wave_ts_skip_reason("typescript", {"a.ts": "x"}) == "insufficient_typescript_files"
    assert build_wave_gates._wave_ts_skip_reason(
        "typescript", {"a.js": "", "b.js": "", "c.js": "", "d.js": ""}
    ) == "no_typescript_or_tsconfig"
    files = {"a.ts": "export const a = 1;", "b.ts": "export const b = 2;", "c.ts": "export const c = 3;", "d.ts": "export const d = 4;"}

    # skipped
    res_skip = asyncio.run(
        build_wave_gates._run_wave_ts_gate(
            mission_id="m1", target_lang="python", settings=None, all_slice_files=files,
            generate_slice_files_fn=AsyncMock(), wave_index=0, total_waves=1,
            wave_slice_ids=["s1"], wave_files=["a.ts"], ws=None, metadata={},
        )
    )
    assert res_skip["status"] == "NOT_EXECUTED"

    # PASS / BLOCKED / NOT_EXECUTED initial states
    for init_status in ("PASS", "BLOCKED", "NOT_EXECUTED"):
        with patch("orchestrator.rqca_agent.run_typescript_compile_check", AsyncMock(return_value={"status": init_status})):
            r = asyncio.run(
                build_wave_gates._run_wave_ts_gate(
                    mission_id="m1", target_lang="typescript", settings=None, all_slice_files=dict(files),
                    generate_slice_files_fn=AsyncMock(), wave_index=0, total_waves=1,
                    wave_slice_ids=["s1"], wave_files=["a.ts"], ws=None, metadata={},
                )
            )
        assert r["status"] == init_status

    # FAIL outside wave files
    fail_res = {
        "status": "FAIL",
        "diagnostic_error_count": 2,
        "diagnostic_errors_by_file": {"other.ts": 2},
        "stderr_preview": "other.ts(1,1): error TS2304: Cannot find name 'x'",
        "stdout_preview": "",
    }
    with (
        patch("orchestrator.rqca_agent.run_typescript_compile_check", AsyncMock(return_value=fail_res)),
        patch("orchestrator.rqca_repair.extract_failing_files", return_value=["other.ts"]),
    ):
        r_out = asyncio.run(
            build_wave_gates._run_wave_ts_gate(
                mission_id="m1", target_lang="typescript", settings=None, all_slice_files=dict(files),
                generate_slice_files_fn=AsyncMock(return_value=({}, {})), wave_index=0, total_waves=1,
                wave_slice_ids=["s1"], wave_files=["a.ts"], ws=None, metadata={},
            )
        )
    assert r_out["reason"] == "errors_outside_wave_files"

    # FAIL -> repair reduces errors -> PASS
    fail_in = {**fail_res, "diagnostic_errors_by_file": {"a.ts": 2}}
    ws = SimpleNamespace(write_files=MagicMock())
    slice_map = dict(files)
    with patch(
        "orchestrator.rqca_agent.run_typescript_compile_check",
        AsyncMock(side_effect=[fail_in, {"status": "PASS", "external_deps_stubbed": ["lodash"]}]),
    ):
        r_fix = asyncio.run(
            build_wave_gates._run_wave_ts_gate(
                mission_id="m1", target_lang="typescript", settings=None, all_slice_files=slice_map,
                generate_slice_files_fn=AsyncMock(return_value=({"a.ts": "export const a: number = 1;"}, {})),
                wave_index=0, total_waves=1, wave_slice_ids=["s1"], wave_files=["a.ts"], ws=ws, metadata={},
            )
        )
    assert r_fix["status"] == "PASS" and r_fix["repaired_files"] == ["a.ts"]
    ws.write_files.assert_called_once()

    # FAIL -> empty repair & post-repair BLOCKED
    with patch("orchestrator.rqca_agent.run_typescript_compile_check", AsyncMock(return_value=fail_in)):
        r_empty = asyncio.run(
            build_wave_gates._run_wave_ts_gate(
                mission_id="m1", target_lang="typescript", settings=None, all_slice_files=dict(files),
                generate_slice_files_fn=AsyncMock(return_value=({}, {})),
                wave_index=0, total_waves=1, wave_slice_ids=["s1"], wave_files=["a.ts"], ws=None, metadata={},
            )
        )
    assert r_empty["reason"] == "repair_returned_empty"

    with patch(
        "orchestrator.rqca_agent.run_typescript_compile_check",
        AsyncMock(side_effect=[fail_in, {"status": "BLOCKED", "reason": "no_tsc"}]),
    ):
        r_blk = asyncio.run(
            build_wave_gates._run_wave_ts_gate(
                mission_id="m1", target_lang="typescript", settings=None, all_slice_files=dict(files),
                generate_slice_files_fn=AsyncMock(return_value=({"a.ts": "fixed"}, {})),
                wave_index=0, total_waves=1, wave_slice_ids=["s1"], wave_files=["a.ts"], ws=None, metadata={},
            )
        )
    assert r_blk["status"] == "BLOCKED"


# ---------------------------------------------------------------------------
# mission_flow_v2: delivery_artifacts, delivery_docs_and_exports, runtime_qc_helpers, build_merge_helpers
# ---------------------------------------------------------------------------


def test_delivery_artifacts_and_docs_exports() -> None:
    mission = SimpleNamespace(mission_id="m1", requested_target_language="python", metadata={})
    app = SimpleNamespace(state=SimpleNamespace(redis=None))
    meta: dict[str, Any] = {"pm_clarification": "Use FastAPI", "max_spend_usd": 5.0, "sow_estimate": {"estimated_cost_usd": 2.0}}
    gen_out = {"generated_code": "### main.py\nprint(1)\n", "language": "python", "files": [{"path": "main.py", "content": "print(1)"}]}

    with (
        patch("orchestrator.audit_events.record_support_agent_action", AsyncMock()),
        patch("orchestrator.compliance_scanner.scan_license_compliance", return_value={"passed": False, "has_conflicts": True, "conflict_count": 1}),
        patch("orchestrator.testdata_agent.generate_boundary_test_vectors", return_value={"vector_count": 2}),
    ):
        lic, vec = asyncio.run(
            delivery_artifacts._run_pre_analysis_gates(
                app=app, mission=mission, metadata=meta, mission_context={"prompt": "hi"},
                generated_output=gen_out, build_tier="enterprise_grade", output_mode="FULL_BUILD", language="python",
            )
        )
    assert lic is not None and vec is not None

    fake_deliv = SimpleNamespace(
        generate_security_analysis=AsyncMock(return_value={"risk_level": "low", "passed": True}),
        generate_vc_commit_strategy=AsyncMock(return_value={"conventional_type": "feat"}),
        generate_integration_tests=AsyncMock(return_value={"test_filename": "t.py", "test_cases": []}),
        generate_compliance_assessment=AsyncMock(return_value={"compliance_status": "pass", "passed": True, "regulatory_notes": []}),
    )
    with (
        patch.object(delivery_artifacts, "_deliv", return_value=fake_deliv),
        patch("orchestrator.audit_events.record_support_agent_action", AsyncMock()),
    ):
        asyncio.run(
            delivery_artifacts._run_concurrent_delivery_analyses(
                app=app, mission=mission, metadata=meta, mission_context={}, generated_output=gen_out,
                mission_contract={}, delivery_summary={}, build_tier="enterprise_grade",
                license_scan=lic, boundary_vectors=vec,
            )
        )
    assert meta["compliance_assessment"]["passed"] is False

    with (
        patch("orchestrator.audit_events.record_support_agent_action", AsyncMock()),
        patch("orchestrator.llm_cost_ledger.get_mission_token_usage", AsyncMock(return_value={"total_cost_usd": 4.9, "total_tokens": 100})),
        patch("orchestrator.llm_cost_ledger.build_cost_efficiency_report", return_value={"total_cost_usd": 4.9, "budget_status": {"warning": True, "status": "warning"}}),
    ):
        asyncio.run(delivery_artifacts._record_delivery_cost_and_clarification(app=app, settings=SimpleNamespace(), mission=mission, metadata=meta))
    assert "cost_efficiency_report" in meta

    # behavioural & contract equivalence
    assert asyncio.run(delivery_artifacts._run_behavioural_equivalence(mission, {}, None)) is None
    assert asyncio.run(delivery_artifacts._run_behavioural_equivalence(mission, {"generated_output": {"generated_code": "x"}}, None))["status"] == "skipped"
    with patch("orchestrator.equivalence_execution.run_behavioural_equivalence", AsyncMock(return_value={"status": "passed"})):
        assert asyncio.run(delivery_artifacts._run_behavioural_equivalence(mission, {"generated_output": gen_out, "refined_ir_module": {}}, None))["status"] == "passed"

    fake_pkg = SimpleNamespace(generate_contract_vectors=AsyncMock(return_value={"source": "llm", "vectors": []}))
    with (
        patch.object(delivery_artifacts, "_deliv", return_value=SimpleNamespace(_pkg=lambda: fake_pkg)),
        patch("orchestrator.equivalence_execution.run_contract_equivalence", AsyncMock(return_value={"status": "passed"})),
    ):
        assert asyncio.run(delivery_artifacts._run_contract_equivalence(mission, {"generated_output": gen_out}, None))["status"] == "passed"

    # delivery_docs_and_exports
    ws = SimpleNamespace(write_files=MagicMock())
    meta2: dict[str, Any] = {"github_pr_export": {"enabled": True}}
    gen_out2: dict[str, Any] = {"generated_code": "### a.py\nx=1\n", "files": [{"path": "a.py", "content": "x=1"}]}
    with (
        patch("orchestrator.workspace.workspace_from_mission_metadata", return_value=ws),
        patch("orchestrator.sliced_execution.generate_migration_notes", return_value="# Notes"),
        patch("orchestrator.documentation_pack.generate_documentation_pack", return_value={"files": {"README.md": "# Hi"}, "generated_paths": ["README.md"]}),
        patch("orchestrator.deploy_exporter.generate_deploy_scaffold", return_value={"files": {"Dockerfile": "FROM py"}, "generated_paths": ["Dockerfile"]}),
        patch("orchestrator.dependency_absorption.run_dependency_hygiene_check", return_value={"passed": True, "findings_count": 0}),
        patch("orchestrator.github_pr_exporter.generate_vc_changelog", return_value={"changelog_md": "# CL", "file_count": 1, "stray_files": []}),
        patch("orchestrator.github_pr_exporter.export_mission_as_github_pr", AsyncMock()),
        patch("orchestrator.audit_events.record_support_agent_action", AsyncMock()),
    ):
        asyncio.run(
            delivery_docs_and_exports._generate_delivery_docs_and_exports(
                app=app, settings=SimpleNamespace(documentation_pack_enabled=True), mission=mission,
                metadata=meta2, generated_output=gen_out2, build_tier="full_v1", output_mode="FULL_BUILD", language="python",
            )
        )
    assert meta2["documentation_pack"]["generated_paths"] == ["README.md"]
    assert meta2["deploy_scaffold"]["generated_paths"] == ["Dockerfile"]
    assert "vc_changelog" in meta2

    with (
        patch("orchestrator.neo4j_store.upsert_audit_report") as u_aud,
        patch("orchestrator.neo4j_store.upsert_knowledge") as u_kn,
    ):
        asyncio.run(
            delivery_docs_and_exports._sync_delivered_mission_to_neo4j(
                settings=SimpleNamespace(neo4j_enabled=True), mission=mission, metadata=meta2,
                generated_output=gen_out2, delivery_summary={"delivery_title": "Done", "summary": "Ok"},
                build_tier="full_v1", is_degraded=False,
            )
        )
    u_aud.assert_called_once()
    u_kn.assert_called_once()


def test_runtime_qc_helpers_and_build_merge_helpers(tmp_path: Path) -> None:
    assert runtime_qc_helpers._report_harness_version({"harness_version": "bad"}) == 1
    assert runtime_qc_helpers._tests_were_flattened({"test_code": "a" * 100}) is True
    assert runtime_qc_helpers._cached_runtime_qc_is_stale({"harness_version": 0}) is True
    assert runtime_qc_helpers._cached_runtime_qc_is_stale(
        {"harness_version": 999, "verified_scope_detail": "started_only"}
    ) is True
    assert runtime_qc_helpers._has_unconsumed_operator_decision({"qc_operator_decisions": [{"consumed": False}]}) is True
    meta_dec: dict[str, Any] = {"qc_operator_decisions": [{"consumed": False}]}
    runtime_qc_helpers._mark_operator_decisions_consumed(meta_dec)
    assert runtime_qc_helpers._has_unconsumed_operator_decision(meta_dec) is False

    ready, qc_blk, sp_pause = runtime_qc_helpers._evaluate_runtime_qc_gate(
        enforcement_enabled=True, qc_verdict="FAIL", preservation_report=None, spend_state="ok"
    )
    assert not ready and qc_blk and not sp_pause

    assert runtime_qc_helpers._resolve_effective_spend_cap_usd({"spend_cap_usd": "3.5"}, {}, {}, None) == 3.5
    assert runtime_qc_helpers._resolve_effective_spend_cap_usd({}, {}, {"cap_usd": 4.0}, None) == 4.0
    assert runtime_qc_helpers._resolve_spend_policy({"on_spend_cap": "pause"}, {}) == "pause"

    # persist_runtime_qc_skip
    mission = SimpleNamespace(mission_id="m1", state=MissionState.verified, metadata={})
    fake_pkg = SimpleNamespace(storage=SimpleNamespace(update_mission_metadata=lambda *_a: mission, insert_mission_event=lambda *_a: None))
    with patch.object(runtime_qc_helpers, "_rt", return_value=SimpleNamespace(_pkg=lambda: fake_pkg)):
        _, rdy, rep = asyncio.run(
            runtime_qc_helpers._persist_runtime_qc_skip(
                settings=SimpleNamespace(rqca_enforcement_enabled=True),
                mission=mission, metadata={}, reason="RQCA disabled",
            )
        )
    assert rdy is False and rep["verdict"] == "SKIPPED"

    # refresh spend cap state (ok + strict ledger error)
    meta_sc: dict[str, Any] = {"spend_cap_usd": 2.0, "on_spend_cap": "pause"}
    with patch("orchestrator.llm_cost_ledger.get_mission_token_usage", AsyncMock(return_value={"estimated_cost_usd": 3.0})):
        st, changed = asyncio.run(runtime_qc_helpers._refresh_spend_cap_state(settings=None, mission_id="m1", metadata=meta_sc))
    assert st == "pause" and changed is True
    with patch("orchestrator.llm_cost_ledger.get_mission_token_usage", AsyncMock(side_effect=RuntimeError("db down"))):
        st_err, _ = asyncio.run(runtime_qc_helpers._refresh_spend_cap_state(settings=None, mission_id="m1", metadata=meta_sc))
    assert st_err == "pause"

    # gap analysis + chromium error sweep
    vis = {"capture_mode": "chromium_live", "metrics": {"errorSweepVerdict": "FAIL", "pageErrors": ["e1"]}}
    runtime_qc_helpers._record_chromium_error_sweep(meta_sc, vis)
    assert meta_sc["error_sweep_report"]["verdict"] == "FAIL"

    # build_merge_helpers: quarantine & write artifacts
    assert build_merge_helpers._is_blocked_delivery_metadata({"spend_cap_hit": True}) is True
    assert build_merge_helpers._is_blocked_delivery_metadata({"runtime_qc_report": {"verdict": "FAIL"}}) is True
    assert build_merge_helpers._is_blocked_delivery_metadata(
        {"chain_of_custody": [{"event_type": "MISSION_COMPLETION_BLOCKED"}]}
    ) is True
    assert build_merge_helpers._is_blocked_delivery_metadata(
        {"chain_of_custody": [{"event_type": "MISSION_COMPLETION_BLOCKED"}, {"event_type": "MISSION_COMPLETED"}]}
    ) is False

    settings_d = SimpleNamespace(delivery_dir=tmp_path / "delivery")
    live_dir = tmp_path / "delivery" / "m1"
    live_dir.mkdir(parents=True)
    (live_dir / "main.py").write_text("x=1", encoding="utf-8")
    blocked = build_merge_helpers.quarantine_blocked_delivery(settings_d, "m1")
    assert blocked is not None and (blocked / "main.py").is_file()

    with patch("orchestrator.workspace.workspace_from_mission_metadata", return_value=None):
        build_merge_helpers._write_artifact_to_disk(
            settings_d,
            "m2",
            {"artifact_type": "generated_code", "artifact_text": "print(1)\n", "manifest": {"filename": "app.py"}},
        )
        build_merge_helpers._write_artifact_to_disk(
            settings_d,
            "m3",
            {"artifact_type": "source_bundle_package", "artifact_text": "## FILE src/a.py\nprint(1)\n", "manifest": {}},
        )
    assert (tmp_path / "delivery" / "m2" / "app.py").is_file()
    assert (tmp_path / "delivery" / "m3" / "src" / "a.py").is_file()


# ---------------------------------------------------------------------------
# lifecycle_interface, compliance_scanner, system_maintenance, project_bus, build_tiers, expanded_roles
# ---------------------------------------------------------------------------


def test_lifecycle_interface_engines() -> None:
    app = SimpleNamespace(state=SimpleNamespace(settings=SimpleNamespace(mission_flow_v2_enabled=True, langgraph_enabled=False, transition_step_seconds=0), envelope_validator=object(), redis_ready=True, redis=object()))
    assert lifecycle_interface.get_lifecycle_engine_name(app.state.settings) == "mission_flow_v2"
    assert isinstance(lifecycle_interface.get_lifecycle_engine(app.state.settings), lifecycle_interface.MissionFlowV2Engine)

    lg_settings = SimpleNamespace(mission_flow_v2_enabled=False, langgraph_enabled=True, transition_step_seconds=0)
    assert lifecycle_interface.get_lifecycle_engine_name(lg_settings) == "langgraph"
    assert isinstance(lifecycle_interface.get_lifecycle_engine(lg_settings), lifecycle_interface.LangGraphEngine)

    v1_settings = SimpleNamespace(mission_flow_v2_enabled=False, langgraph_enabled=False, transition_step_seconds=0)
    assert lifecycle_interface.get_lifecycle_engine_name(v1_settings) == "legacy_v1"
    v1 = lifecycle_interface.get_lifecycle_engine(v1_settings)
    assert isinstance(v1, lifecycle_interface.LegacyV1Engine)

    app.state.settings = v1_settings
    mission = SimpleNamespace(mission_id="m1", state=MissionState.verified, requested_target_language="python", metadata={})
    with (
        patch("orchestrator.storage.fetch_mission", return_value=mission),
        patch("orchestrator.storage.update_mission_metadata", return_value=mission),
        patch("orchestrator.storage.insert_mission_event"),
        patch("orchestrator.storage.transition_mission_state", side_effect=[mission, mission, mission]),
        patch("orchestrator.runtime._prepare_mission_chain_for_running", AsyncMock(return_value=True)),
        patch("orchestrator.runtime._completion_artifacts_ready", AsyncMock(return_value=(True, {}))),
        patch("orchestrator.runtime._ensure_verified_build_artifact", AsyncMock(return_value=mission)),
        patch("orchestrator.runtime.emit_state_event", AsyncMock()),
        patch("orchestrator.runtime._emit_running_phase_checkpoints", AsyncMock()),
    ):
        asyncio.run(v1.advance(app, "m1"))  # type: ignore[arg-type]

    # blocked completion path
    with (
        patch("orchestrator.storage.fetch_mission", return_value=mission),
        patch("orchestrator.storage.update_mission_metadata", return_value=mission),
        patch("orchestrator.storage.insert_mission_event"),
        patch("orchestrator.runtime._completion_artifacts_ready", AsyncMock(return_value=(False, {"reason": "missing"}))),
        patch("orchestrator.runtime.emit_state_event", AsyncMock()),
    ):
        assert asyncio.run(v1._check_completion_ready(app, v1_settings, object(), "m1", "MISSION_COMPLETION_BLOCKED")) is False  # type: ignore[arg-type]

    # LangGraph fallback
    app.state.settings = lg_settings
    with (
        patch("orchestrator.langgraph_lifecycle.maybe_advance_mission_lifecycle", AsyncMock(return_value=False)),
        patch.object(lifecycle_interface.LegacyV1Engine, "advance", AsyncMock()) as fb,
    ):
        asyncio.run(lifecycle_interface.LangGraphEngine().advance(app, "m1"))  # type: ignore[arg-type]
    fb.assert_awaited_once()


def test_compliance_scanner_all_manifests() -> None:
    report = compliance_scanner.scan_license_compliance(
        {
            "files": [
                {"path": "package.json", "content": json.dumps({"dependencies": {"gpl-lib": "1.0.0"}})},
                {"path": "pyproject.toml", "content": '[project]\nlicense = "AGPL-3.0-only"\n'},
                {"path": "Cargo.toml", "content": '[package]\nname = "x"\n'},
                {"path": "pom.xml", "content": "<project><licenses><license><name>GPL-2.0</name></license></licenses></project>"},
                {"path": "requirements.txt", "content": "# comment\nfoo-agpl==1.0\n"},
                {"path": "go.mod", "content": "module example.com/app // BUSL-1.1\n"},
                {"path": "LICENSE", "content": "GNU General Public License SSPL"},
            ]
        },
        build_tier="enterprise_grade",
    )
    assert report["has_conflicts"] is True
    assert report["conflict_count"] >= 6
    assert compliance_scanner.scan_license_compliance(None)["passed"] is True


def test_system_maintenance_manager(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FACTORY_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("POSTGRES_URL", "postgresql://user:supersecret@localhost/db")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-hidden")
    app = SimpleNamespace(state=SimpleNamespace(settings=SimpleNamespace()))
    mgr = system_maintenance.get_maintenance_manager(app)
    assert system_maintenance.get_maintenance_manager(app) is mgr

    bundle = asyncio.run(mgr.create_diagnostic_bundle(mission_id="m1"))
    assert Path(bundle).is_file()
    assert mgr.run_full_backup is not None
    assert asyncio.run(mgr.run_full_backup()).startswith("ERROR:")

    (mgr.base_dir / "stores").mkdir(parents=True, exist_ok=True)
    (mgr.base_dir / "stores" / "db.dump").write_text("dump", encoding="utf-8")
    bak = asyncio.run(mgr.run_full_backup())
    assert Path(bak).is_file()


def test_project_bus_decisions_dag_and_lifecycle() -> None:
    settings = SimpleNamespace(neo4j_enabled=True)
    with patch("orchestrator.neo4j_store.list_mission_graph", return_value=[{"relation_type": "REL", "target_labels": ["File"]}]):
        g = project_bus.load_project_graph_summary(settings, ["m1"])  # type: ignore[arg-type]
    assert g["node_labels"] == {"File": 1}

    conflicts = project_bus.check_decision_conflicts(
        {"target_versions": {"python": "3.11"}, "scope": "upgrade react 18"},
        [
            {"decision_id": "d1", "decision_key": "python", "value": "3.12", "status": "pinned"},
            {"decision_id": "d2", "decision_key": "react", "value": "19", "status": "approved"},
        ],
    )
    assert len(conflicts) == 2

    ordered = project_bus.validate_component_dag(
        [
            {"component_id": "api", "depends_on": [{"component_id": "core", "expected_output_revision": "v1"}], "estimated_usd": 2.0},
            {"component_id": "core", "output_revision": "v1", "estimated_usd": 1.0},
        ]
    )
    assert [c["component_id"] for c in ordered] == ["core", "api"]

    with pytest.raises(project_bus.ComponentCycleError):
        project_bus.validate_component_dag([{"component_id": "a", "depends_on": ["b"]}, {"component_id": "b", "depends_on": ["a"]}])
    with pytest.raises(project_bus.UnresolvedContractChangeError):
        project_bus.validate_component_dag([{"component_id": "a", "depends_on": ["missing"]}])

    plan = project_bus.build_integrated_component_plan(
        [{"component_id": "a", "estimated_usd": 2.0}, {"component_id": "b", "estimated_usd": 2.0}],
        budget_cap_usd=5.0,
    )
    assert plan["total_reserved_usd"] <= 5.0
    with pytest.raises(ValueError):
        project_bus.build_integrated_component_plan([{"component_id": "a", "estimated_usd": 10.0}], budget_cap_usd=5.0)

    # ensure / finalize project bus
    with (
        patch("orchestrator.storage_projects.fetch_project", return_value=None),
        patch("orchestrator.storage_projects.upsert_project"),
        patch("orchestrator.storage_projects.upsert_project_handoff"),
        patch("orchestrator.storage_projects.upsert_work_item"),
        patch("orchestrator.storage_projects.load_project_bus", return_value={"handoff": {"plan_revision": 0, "last_mission_id": "m0"}, "open_work_items": []}),
        patch("orchestrator.storage_projects.list_project_decisions", return_value=[]),
        patch("orchestrator.storage_projects.list_accepted_versions", return_value=[]),
        patch("orchestrator.neo4j_store.list_mission_graph", return_value=[]),
    ):
        ensured = project_bus.ensure_project_bus_for_mission(
            settings, mission_id="m1", metadata={"project_name": "Demo"}, feature_contract={"acceptance_criteria": ["AC1"]}  # type: ignore[arg-type]
        )
    assert "project_bus" in ensured

    with (
        patch("orchestrator.storage_projects.mark_work_items_done_for_mission"),
        patch("orchestrator.storage_projects.upsert_project_handoff"),
        patch("orchestrator.storage_projects.upsert_project"),
        patch("orchestrator.storage_projects.load_project_bus", return_value={"handoff": {}, "open_work_items": []}),
    ):
        fin_ok = project_bus.finalize_project_bus_for_mission(settings, mission_id="m1", metadata={}, outcome="complete")  # type: ignore[arg-type]
        fin_blk = project_bus.finalize_project_bus_for_mission(settings, mission_id="m1", metadata={}, outcome="failed")  # type: ignore[arg-type]
    assert fin_ok["project_bus"]["finalized_outcome"] == "complete"
    assert fin_blk["project_bus"]["finalized_outcome"] == "failed"


def test_build_tiers_and_expanded_roles() -> None:
    assert build_tiers.normalize_build_tier("mvp") == "prototype_mvp"
    assert build_tiers.normalize_build_tier("regulated") == "enterprise_grade"
    assert build_tiers.normalize_build_tier("full working v1") == "full_v1"
    assert build_tiers.normalize_build_tier("unknown-xyz") is None
    assert build_tiers.detect_explicit_build_tier("hello", depth_mode="SPRINT") == "prototype_mvp"
    assert build_tiers.detect_explicit_build_tier("SOC 2 audit app") == "enterprise_grade"
    assert build_tiers.resolve_build_tier("quick app", explicit_build_tier="full_v1") == "full_v1"

    contract: dict[str, Any] = {"intake_status": "needs_clarification", "clarifying_questions": []}
    updated = build_tiers.attach_build_tier_to_feature_contract(contract, prompt="Build a dashboard")
    assert updated["build_tier"] == "full_v1"
    assert updated["clarifying_questions_structured"][0]["id"] == "build_tier"

    # expanded_roles
    disabled = expanded_roles.plan_expanded_role_activations(prompt="app", expanded_roster_enabled=False)
    assert disabled["enabled"] is False and disabled["selected_roles"] == []
    analyze = expanded_roles.plan_expanded_role_activations(
        prompt="Analyze legacy COBOL", mission_type="ANALYZE_ONLY", source_code="IDENTIFICATION DIVISION."
    )
    assert "AGENT-61-PODE-MGR" in analyze["selected_roles"]
    simple = expanded_roles.plan_expanded_role_activations(
        prompt="simple calculator", build_tier="prototype_mvp", complexity="low"
    )
    assert simple["is_simple_control"] is True
    ent = expanded_roles.plan_expanded_role_activations(
        prompt="Enterprise distributed game with database, privacy, mobile, webhook API, WCAG, localization, and performance budget",
        build_tier="enterprise_grade",
        complexity="high",
    )
    assert "AGENT-44-ARCHITECT" in ent["selected_roles"]
    assert "AGENT-60-VALIDATOR" in ent["selected_roles"]


# ---------------------------------------------------------------------------
# llm_delegation: providers_clients & prompts
# ---------------------------------------------------------------------------


def test_providers_clients_openai_ollama_anthropic() -> None:
    msgs = providers_clients._build_openai_input_messages(
        "Look at data:image/png;base64,AAAA and data:application/pdf;base64,BBBB end",
        "sys",
    )
    assert msgs[0]["role"] == "system"
    assert isinstance(msgs[1]["content"], list)

    def _resp(status: int, payload: dict[str, Any]) -> Any:
        return SimpleNamespace(status_code=status, json=lambda: payload)

    fake_pkg = SimpleNamespace(
        OPENAI_API_KEY="ok",
        ANTHROPIC_API_KEY="ak",
        _post_with_retry=AsyncMock(
            return_value=_resp(
                200,
                {
                    "output_text": '{"ok": true}',
                    "usage": {"input_tokens": 10, "output_tokens": 5, "input_tokens_details": {"cached_tokens": 2}},
                },
            )
        ),
    )
    fake_prov = SimpleNamespace(_pkg=lambda: fake_pkg, OPENAI_BASE_URL="https://api.openai.test/v1", OPENAI_TIMEOUT_SECONDS=10.0, OLLAMA_BASE_URL="http://localhost:11434", OLLAMA_TIMEOUT_SECONDS=10.0, ANTHROPIC_BASE_URL="https://api.anthropic.test/v1", ANTHROPIC_VERSION="2023-06-01", ANTHROPIC_TIMEOUT_SECONDS=10.0)
    with patch.object(providers_clients, "_providers_mod", return_value=fake_prov):
        oa = asyncio.run(providers_clients._call_openai("gpt", "hi", call_context="t", system_prompt="s"))
        assert oa is not None and oa["__cached_input_tokens__"] == 2

        fake_pkg._post_with_retry = AsyncMock(
            return_value=_resp(200, {"message": {"content": '{"local": 1}'}, "prompt_eval_count": 3, "eval_count": 4})
        )
        ol = asyncio.run(providers_clients._call_ollama("llama", "hi", call_context="t", system_prompt="s"))
        assert ol is not None and ol["local"] == 1

        # ollama v1 fallback
        fake_pkg._post_with_retry = AsyncMock(
            side_effect=[
                _resp(404, {}),
                _resp(200, {"choices": [{"message": {"content": "plain text"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 2}}),
            ]
        )
        ol_v1 = asyncio.run(providers_clients._call_ollama("llama", "hi", call_context="t"))
        assert ol_v1 is not None and ol_v1["raw_response"] == "plain text"

        # anthropic with cacheable prompt > 1024 chars
        fake_pkg._post_with_retry = AsyncMock(
            return_value=_resp(
                200,
                {
                    "content": [{"type": "text", "text": '{"ant": true}'}],
                    "usage": {"input_tokens": 7, "output_tokens": 3, "cache_read_input_tokens": 5, "cache_creation_input_tokens": 2},
                },
            )
        )
        an = asyncio.run(providers_clients._call_anthropic("claude", "x" * 1200, call_context="t", system_prompt="sys"))
        assert an is not None and an["__cached_input_tokens__"] == 5

        # error branches
        fake_pkg._post_with_retry = AsyncMock(return_value=_resp(500, {}))
        assert asyncio.run(providers_clients._call_openai("gpt", "hi", call_context="t")) is None
        assert asyncio.run(providers_clients._call_anthropic("claude", "hi", call_context="t")) is None


def test_prompts_builders_cover_branches() -> None:
    p_ceo = prompts._build_prompt(
        mission_context={
            "mission_type": "PORT",
            "requested_target_language": "go",
            "feature_contract": {"estimated_complexity": "high"},
            "risk_assessment": {"risk_score": 0.9},
            "global_style_directives": ["strict typing"],
            "knowledge_pack_block": "PLAYBOOK-1",
        },
        recommended_provider="gemini",
        recommended_model="gemini-4-carbon",
    )
    assert "PLAYBOOK-1" in p_ceo and "strict typing" in p_ceo and "0.9" in p_ceo

    p_mgr = prompts._build_pod_manager_prompt(
        mission_context={"mission_type": "BUILD_NEW"},
        pod_manager_agent_id="AGENT-12-PODA-MGR",
        default_specialist_agent_id="AGENT-14-PYTHON",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    assert "Pod A owns dynamic language execution" in p_mgr

    p_pm = prompts._build_pm_feature_contract_prompt(
        prompt="a" * 65_000,
        mission_type="BUILD_NEW",
        depth_mode="STANDARD",
        output_mode="FULL_BUILD",
        requested_target_language="python",
        recommended_provider="gemini",
        recommended_model="gemini-4-carbon",
        attachments=[{"filename": "spec.md", "content_type": "text/markdown", "purpose": "PRD", "content": "b" * 33_000}],
        global_style_directives=["modular"],
        source_code="print(1)",
        conversation_context={"answers": {"q1": "yes"}},
        workspace_aim={"workspace_id": "ws1", "primary_language": "python"},
        workspace_chunks=[{"path": "a.py", "symbol_name": "main", "start_line": 1, "end_line": 5, "text": "def main(): pass"}],
        language_maturity_summary="Tier 1",
        knowledge_pack_block="PACK",
    )
    assert "truncated from" in p_pm and "PACK" in p_pm and "spec.md" in p_pm


# ---------------------------------------------------------------------------
# Deep coverage tests for build_tiers, knowledge_pack_service, system_maintenance,
# project_bus, delivery_docs_and_exports, build_merge_helpers, runtime_qc_helpers
# ---------------------------------------------------------------------------


def test_build_tiers_remaining_branches() -> None:
    assert build_tiers.normalize_build_tier("production") == "full_v1"
    assert build_tiers.normalize_build_tier("this is a bank-grade platform") == "enterprise_grade"
    assert build_tiers.normalize_build_tier("quick hackathon spike") == "prototype_mvp"
    assert build_tiers.normalize_build_tier("release-ready service") == "full_v1"
    assert build_tiers.detect_explicit_build_tier("x", depth_mode="PRODUCTION") == "full_v1"
    assert build_tiers.detect_explicit_build_tier("x", depth_mode="REGULATED") == "enterprise_grade"
    assert build_tiers.detect_explicit_build_tier("x", conversation_context={"answers": ["build an MVP"]}) == "prototype_mvp"
    assert build_tiers.detect_explicit_build_tier("build a full working app") == "full_v1"
    assert build_tiers.detect_explicit_build_tier(
        "x", conversation_context={"notes": object(), "messages": ["hi"]}
    ) is None
    assert build_tiers.resolve_build_tier("x", feature_contract={"build_tier": "enterprise_grade"}) == "enterprise_grade"
    assert build_tiers.resolve_build_tier("shippable web app") == "full_v1"

    already_structured = {
        "clarifying_questions_structured": [{"id": "build_tier", "question": "Which tier?"}]
    }
    assert build_tiers._contract_already_asks_tier(already_structured) is True
    already_plain = {"clarifying_questions": ["Is this a prototype or full app?"]}
    assert build_tiers._contract_already_asks_tier(already_plain) is True
    assert build_tiers._contract_already_asks_tier({"clarifying_questions": ["Which database?"]}) is False


def test_knowledge_pack_service_full_lifecycle(tmp_path: Path) -> None:
    pack_dir = tmp_path / "catalog" / "demo"
    pack_dir.mkdir(parents=True)
    (pack_dir / "manifest.json").write_text("{}", encoding="utf-8")

    store = knowledge_pack_service.InMemoryKnowledgePackStore()
    svc = knowledge_pack_service.KnowledgePackService(store, catalog_dir=tmp_path / "catalog")
    report = {
        "pack_id": "demo",
        "version": "1.0.0",
        "release_status": "active",
        "eligible_count": 1,
        "total_raw_bytes": 12,
        "candidate_digest": "c" * 64,
        "valid": True,
        "validation_errors": [],
        "excluded_unlisted_files": [],
        "documents": [
            {
                "id": "D1",
                "file": "doc.md",
                "library": "lib",
                "language": "python",
                "title": "Doc 1",
                "summary": "Summary",
                "deliverable": "guide",
                "source": "src",
                "url": "https://example.test",
                "agents": ["AGENT-01-PM"],
                "raw_bytes": 12,
                "raw_sha256": "r" * 64,
                "normalized_sha256": "n" * 64,
                "text": "Hello playbook world",
            }
        ],
    }

    with patch.object(knowledge_pack_service, "preview_pack", return_value={**report, "valid": False, "validation_errors": [{"error": "bad"}]}):
        with pytest.raises(knowledge_pack_service.PackValidationError):
            svc.stage("demo", operator_id="op", idempotency_key="bad-k")

    with patch.object(knowledge_pack_service, "preview_pack", return_value=report):
        staged = svc.stage("demo", operator_id="op", idempotency_key="k1")
        approved = svc.approve(import_id=staged["import_id"], approver_id="ap", expected_digest="c" * 64)
        pub = svc.publish(import_id=approved["import_id"], publisher_id="pb", expected_generation=0, expected_digest="c" * 64)
        snap = svc.create_snapshot(mission_id="m1", project_id="p1")
        assert snap["snapshot_id"]
        rb = svc.rollback(pack_key=pub["pack_key"], target_revision_id=pub["revision_id"], expected_generation=1, operator_id="op", reason="check")
        assert rb["generation"] == 2
        rev = svc.revoke(pack_key=pub["pack_key"], revision_id=pub["revision_id"], operator_id="op", reason="stale")
        assert rev["auth_epoch"] == 2

    store.search_eligible_documents = lambda **_kw: [{"logical_doc_id": "D1", "doc_version_id": "dv1", "pack_key": "pk", "language": "python", "title": "Doc 1", "summary": "Summary", "deliverable": "guide", "source": "src", "url": "https://example.test", "agents": ["AGENT-01-PM"], "full_text": "hello"}]  # type: ignore[attr-defined]
    q_res = svc.query("hello", top_k=1)
    assert len(q_res["results"]) == 1

    real_mkdir = Path.mkdir

    def _fail_mkdir(self: Path, *a: Any, **kw: Any) -> None:
        if "thefactory-knowledge-packs" in str(self):
            raise OSError("read-only")
        real_mkdir(self, *a, **kw)

    with (
        patch.object(Path, "mkdir", _fail_mkdir),
        patch.object(knowledge_pack_service, "upload_pack_archive", return_value={"pack_id": "u"}),
    ):
        assert svc.upload_archive(b"zip")["pack_id"] == "u"


def test_system_maintenance_fallback_branches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FACTORY_DATA_ROOT", str(tmp_path / "ro"))
    with patch("orchestrator.system_maintenance.os.access", return_value=False):
        root = system_maintenance._resolve_writable_root(str(tmp_path / "ro"))
    assert "thefactory-maintenance" in str(root)

    with patch.object(Path, "mkdir", side_effect=OSError("denied")):
        with patch.object(system_maintenance, "_fallback_maintenance_root", return_value=tmp_path / "fb"):
            assert system_maintenance._resolve_writable_root(str(tmp_path / "bad")) == tmp_path / "fb"

    calls = 0
    real_mkdir = Path.mkdir

    def _fail_subdirs(self: Path, *a: Any, **kw: Any) -> None:
        nonlocal calls
        if self.name in {"backups", "diagnostics"} and calls < 1:
            calls += 1
            raise OSError("no perms")
        real_mkdir(self, *a, **kw)

    with (
        patch.object(Path, "mkdir", _fail_subdirs),
        patch.object(system_maintenance, "_fallback_maintenance_root", return_value=tmp_path / "fb2"),
    ):
        mgr = system_maintenance.MaintenanceManager(SimpleNamespace())
    assert mgr.base_dir == tmp_path / "fb2"


def test_project_bus_existing_project_and_errors() -> None:
    settings = SimpleNamespace(neo4j_enabled=False)
    assert project_bus.load_project_graph_summary(settings, ["m1"])["enabled"] is False  # type: ignore[arg-type]

    neo_settings = SimpleNamespace(neo4j_enabled=True)
    with patch("orchestrator.neo4j_store.list_mission_graph", side_effect=RuntimeError("neo down")):
        assert project_bus.load_project_graph_summary(neo_settings, ["m1"])["error"] == "RuntimeError"  # type: ignore[arg-type]

    # existing project path with handoff + open unclaimed work item + feature contract
    with (
        patch("orchestrator.storage_projects.fetch_project", return_value={"project_id": "p1", "source": "repo"}),
        patch("orchestrator.storage_projects.upsert_project") as up_proj,
        patch("orchestrator.storage_projects.fetch_project_handoff", return_value={"plan_revision": 1, "blockers": [], "evidence_refs": []}),
        patch("orchestrator.storage_projects.upsert_project_handoff") as up_ho,
        patch("orchestrator.storage_projects.list_work_items", side_effect=[[{"work_item_id": "w1", "title": "Do X", "mission_id": None, "sort_order": 0}], []]),
        patch("orchestrator.storage_projects.upsert_work_item") as up_wi,
        patch("orchestrator.storage_projects.load_project_bus", return_value={"handoff": {"plan_revision": 2, "last_mission_id": "m1"}, "open_work_items": [{"work_item_id": "w1", "title": "Do X", "status": "in_progress"}]}),
        patch("orchestrator.storage_projects.list_project_decisions", side_effect=[[{"status": "approved"}], [{"status": "suggested"}]]),
        patch("orchestrator.storage_projects.list_accepted_versions", return_value=[{"version_id": "v1", "is_current": True}]),
    ):
        meta = project_bus.ensure_project_bus_for_mission(
            settings,  # type: ignore[arg-type]
            mission_id="m2",
            metadata={"project_id": "p1"},
            feature_contract={"title": "Add Auth", "acceptance_criteria": [{"text": "AC-1"}, ""]},
        )
    assert up_proj.call_count >= 2
    up_ho.assert_called()
    assert up_wi.call_count >= 2
    assert meta["project_bus"]["current_accepted_version"]["version_id"] == "v1"

    # error branches in ensure, finalize, build_project_decisions_context
    with patch("orchestrator.storage_projects.fetch_project", side_effect=RuntimeError("db down")):
        err_meta = project_bus.ensure_project_bus_for_mission(settings, mission_id="m3", metadata={})  # type: ignore[arg-type]
    assert err_meta["project_bus_error"] == "RuntimeError"

    with patch("orchestrator.storage_projects.upsert_project_handoff", side_effect=RuntimeError("db down")):
        fin_err = project_bus.finalize_project_bus_for_mission(settings, mission_id="m3", metadata={}, outcome="in_progress")  # type: ignore[arg-type]
    assert fin_err["project_bus_finalize_error"] == "RuntimeError"

    with (
        patch("orchestrator.storage_projects.upsert_project_handoff"),
        patch("orchestrator.storage_projects.load_project_bus", return_value={"handoff": {}, "open_work_items": []}),
    ):
        other = project_bus.finalize_project_bus_for_mission(settings, mission_id="m3", metadata={}, outcome="running")  # type: ignore[arg-type]
    assert other["project_bus"]["finalized_outcome"] == "running"

    with patch("orchestrator.storage_projects.list_project_decisions", side_effect=RuntimeError("pool is not initialized")):
        empty_ctx = project_bus.build_project_decisions_context(settings, "p1")  # type: ignore[arg-type]
    assert empty_ctx["active_decisions"] == []
    with patch("orchestrator.storage_projects.list_project_decisions", side_effect=RuntimeError("boom")):
        empty_ctx2 = project_bus.build_project_decisions_context(settings, "p1")  # type: ignore[arg-type]
    assert empty_ctx2["active_decisions"] == []
    with patch("orchestrator.storage_projects.list_project_decisions", side_effect=ValueError("bad")):
        empty_ctx3 = project_bus.build_project_decisions_context(settings, "p1")  # type: ignore[arg-type]
    assert empty_ctx3["active_decisions"] == []

    # seed work items fallback to title & conflict text-only
    project_bus._seed_work_items_from_contract(settings, project_id="p1", mission_id="m1", feature_contract=None)  # type: ignore[arg-type]
    assert project_bus.check_decision_conflicts("use python 3.12", []) == []
    assert project_bus.check_decision_conflicts("use python 3.12", [{"status": "suggested", "decision_key": "python", "value": "3.11"}]) == []
    with pytest.raises(ValueError):
        project_bus.validate_component_dag([{"component_id": ""}])
    with pytest.raises(ValueError):
        project_bus.validate_component_dag([{"component_id": "a"}, {"component_id": "a"}])
    with pytest.raises(project_bus.ComponentCycleError):
        project_bus.validate_component_dag([{"component_id": "a", "depends_on": ["a"]}])
    with pytest.raises(project_bus.UnresolvedContractChangeError):
        project_bus.validate_component_dag([
            {"component_id": "a", "output_revision": "v2"},
            {"component_id": "b", "depends_on": [{"component_id": "a", "expected_output_revision": "v1"}]},
        ])


def test_delivery_docs_and_exports_tree_and_error_branches() -> None:
    ws = SimpleNamespace(write_files=MagicMock())
    meta: dict[str, Any] = {}
    gen_out: dict[str, Any] = {
        "generated_code": "### app.py\nprint(1)\n",
        "files": [{"path": "app.py", "content": "print(1)"}],
    }
    with patch("orchestrator.file_tree.parse_file_tree", return_value=[{"path": "app.py", "content": "print(1)"}]):
        asyncio.run(
            delivery_docs_and_exports._append_files_to_generated_output(
                ws=ws, metadata=meta, generated_output=gen_out,
                new_files={"README.md": "# Hi"}, commit_message="docs", dedupe_tree=False,
            )
        )
        asyncio.run(
            delivery_docs_and_exports._append_files_to_generated_output(
                ws=ws, metadata=meta, generated_output=gen_out,
                new_files={"app.py": "dup", "CHANGELOG.md": "# CL"}, commit_message="cl", dedupe_tree=True,
            )
        )
        asyncio.run(
            delivery_docs_and_exports._append_files_to_generated_output(
                ws=None, metadata=meta, generated_output=gen_out,
                new_files={}, commit_message="noop",
            )
        )
    assert any(f["path"] == "CHANGELOG.md" for f in gen_out["files"])

    app = SimpleNamespace(state=SimpleNamespace(redis=None))
    mission = SimpleNamespace(mission_id="m1", requested_target_language="python")
    # exception branches stay fail-open
    with (
        patch("orchestrator.documentation_pack.generate_documentation_pack", side_effect=RuntimeError("boom")),
        patch("orchestrator.deploy_exporter.generate_deploy_scaffold", side_effect=RuntimeError("boom")),
        patch("orchestrator.dependency_absorption.run_dependency_hygiene_check", side_effect=RuntimeError("boom")),
        patch("orchestrator.github_pr_exporter.generate_vc_changelog", side_effect=RuntimeError("boom")),
        patch("orchestrator.github_pr_exporter.export_mission_as_github_pr", AsyncMock(side_effect=RuntimeError("boom"))),
        patch("orchestrator.sliced_execution.generate_migration_notes", return_value="# Notes"),
        patch("orchestrator.workspace.workspace_from_mission_metadata", return_value=SimpleNamespace(write_files=MagicMock(side_effect=RuntimeError("ws")))),
        patch("orchestrator.audit_events.record_support_agent_action", AsyncMock()),
    ):
        asyncio.run(
            delivery_docs_and_exports._generate_delivery_docs_and_exports(
                app=app, settings=SimpleNamespace(documentation_pack_enabled=True), mission=mission,
                metadata={"github_pr_export": {"enabled": True}}, generated_output=gen_out,
                build_tier="full_v1", output_mode="FULL_BUILD", language="python",
            )
        )
    # disabled neo4j & exception neo4j
    asyncio.run(
        delivery_docs_and_exports._sync_delivered_mission_to_neo4j(
            settings=SimpleNamespace(neo4j_enabled=False), mission=mission, metadata={},
            generated_output=gen_out, delivery_summary={}, build_tier="full_v1", is_degraded=False,
        )
    )
    with patch("orchestrator.neo4j_store.upsert_audit_report", side_effect=RuntimeError("neo")):
        asyncio.run(
            delivery_docs_and_exports._sync_delivered_mission_to_neo4j(
                settings=SimpleNamespace(neo4j_enabled=True), mission=mission, metadata={},
                generated_output=gen_out, delivery_summary={}, build_tier="full_v1", is_degraded=False,
            )
        )


def test_build_merge_helpers_full_paths(tmp_path: Path) -> None:
    mission = SimpleNamespace(
        mission_id="m1",
        prompt="build an app",
        state=MissionState.gating,
        requested_target_language="python",
        metadata={"source_code": "def add(a, b): return a + b", "generated_output": {"generated_code": "### app.py\nprint(1)\n", "language": "python"}},
    )
    fake_pkg = SimpleNamespace(
        storage=SimpleNamespace(
            update_mission_metadata=lambda _s, _mid, meta: SimpleNamespace(**{**mission.__dict__, "metadata": meta}),
            list_logicnodes=lambda *_a: [{"node_id": "n1"}],
        ),
        generate_pod_group_standard=AsyncMock(
            return_value={
                "canonical_logicnodes": [{"node_id": "n1"}],
                "eliminated_duplicates": 0,
                "source": "llm",
                "coverage_verdict": {"coverage_thin": True, "raw_logicnode_count": 1, "canonical_logicnode_count": 1, "expected_minimum_canonical_logicnodes": 2, "findings": ["thin"]},
            }
        ),
        record_audit_event=AsyncMock(),
    )
    fake_pb = SimpleNamespace(
        _pkg=lambda: fake_pkg,
        generate_pod_audit_verdict=AsyncMock(return_value={"agent_id": "AGENT-12-PODA-MGR", "verdict": "PASS", "passed": True, "quality_score": 90, "findings": [], "source": "llm"}),
        _send_delta_audit_verdict=AsyncMock(),
        _write_artifact_to_disk=MagicMock(),
    )
    with (
        patch.object(build_merge_helpers, "_pb", return_value=fake_pb),
        patch.object(build_merge_helpers, "_persist_metadata", AsyncMock(return_value=mission)),
        patch("orchestrator.cross_file_check.check_browser_bundle", return_value=[]),
        patch("orchestrator.security_engineering.static_security_crypto_audit", return_value={"high_critical_count": 0, "findings": []}),
    ):
        asyncio.run(build_merge_helpers._persist_runtime_phase_artifact(settings=None, mission=mission, event_type="MISSION_GATING"))
        asyncio.run(build_merge_helpers._produce_pod_group_standard(app=SimpleNamespace(), settings=None, validator=None, emit_state_event_fn=AsyncMock(), mission=mission))

    # static audit exception branches
    with (
        patch("orchestrator.cross_file_check.check_browser_bundle", side_effect=RuntimeError("cf")),
        patch("orchestrator.security_engineering.static_security_crypto_audit", side_effect=RuntimeError("sec")),
    ):
        summary = build_merge_helpers._collect_pod_static_audit_summary(
            generated_output={"generated_code": "code"}, mission_id="m1", pod_name="pod_a", requested_target_language="python"
        )
    assert "cross_file_audit_error" in summary and "security_audit_error" in summary

    # _ensure_verified_build_artifact: generated_output, source_code, missing
    art_rec = {
        "artifact_id": "art-1", "artifact_type": "generated_code", "stage": "verified",
        "status": "verified", "storage_backend": "postgres", "storage_ref": None,
        "digest_sha256": "d" * 64, "size_bytes": 5, "manifest": {}, "verification": {},
        "build_log": "ok", "artifact_text": "x", "created_at": datetime.now(UTC).isoformat(),
    }
    fake_pkg.storage.upsert_build_artifact = MagicMock()
    with (
        patch.object(build_merge_helpers, "_pb", return_value=fake_pb),
        patch("orchestrator.workspace.sync_generated_output_to_workspace"),
        patch.object(build_merge_helpers.build_artifact_support, "mission_requires_build_artifact", return_value=True),
        patch.object(build_merge_helpers.build_artifact_support, "mission_has_generated_output", return_value=True),
        patch.object(build_merge_helpers.build_artifact_support, "build_generated_output_artifact", return_value=art_rec),
        patch.object(build_merge_helpers.build_artifact_support, "record_build_artifact_metadata"),
    ):
        asyncio.run(build_merge_helpers._ensure_verified_build_artifact(app=SimpleNamespace(), settings=None, mission=mission))
    fake_pkg.storage.upsert_build_artifact.assert_called_once()

    with (
        patch.object(build_merge_helpers, "_pb", return_value=fake_pb),
        patch.object(build_merge_helpers.build_artifact_support, "mission_requires_build_artifact", return_value=True),
        patch.object(build_merge_helpers.build_artifact_support, "mission_has_generated_output", return_value=False),
        patch.object(build_merge_helpers.build_artifact_support, "build_source_bundle_artifact", return_value=art_rec),
        patch.object(build_merge_helpers.build_artifact_support, "record_build_artifact_metadata"),
    ):
        asyncio.run(build_merge_helpers._ensure_verified_build_artifact(app=SimpleNamespace(), settings=None, mission=mission))

    m_empty = SimpleNamespace(**{**mission.__dict__, "metadata": {}})
    with (
        patch.object(build_merge_helpers, "_pb", return_value=fake_pb),
        patch.object(build_merge_helpers.build_artifact_support, "mission_requires_build_artifact", return_value=True),
        patch.object(build_merge_helpers.build_artifact_support, "mission_has_generated_output", return_value=False),
        patch.object(build_merge_helpers.build_artifact_support, "build_missing_source_artifact_failure", return_value=art_rec),
        patch.object(build_merge_helpers.build_artifact_support, "record_build_artifact_metadata"),
    ):
        asyncio.run(build_merge_helpers._ensure_verified_build_artifact(app=SimpleNamespace(), settings=None, mission=m_empty))

    # _export_workspace_to_disk & contained path traversal guard
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()
    (ws_dir / "real.py").write_text("x=1", encoding="utf-8")
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    ws_obj = SimpleNamespace(
        workspace_id="ws1", workspace_dir=ws_dir,
        list_files=lambda: [{"path": "real.py"}],
        diff=lambda _ref: "diff",
    )
    build_merge_helpers._export_workspace_to_disk(ws_obj, out_dir, "m1")
    assert (out_dir / "real.py").is_file() and (out_dir / "m1.patch").is_file()
    assert build_merge_helpers._contained_delivery_path(out_dir, "../../escape.py").parent == out_dir.resolve()

    # multi-file tree write with __pycache__ filtering, inline source fallback, blocked artifact quarantine, and preservation block
    assert build_merge_helpers._has_blocked_qc_report({"runtime_qc_report": {"verdict": "PASS", "preservation_report": {"verdict": "REGRESSED"}}}) is True
    assert build_merge_helpers._is_blocked_delivery_metadata({}, {"status": "rejected"}) is True
    with patch("orchestrator.file_tree.parse_file_tree", return_value=[{"path": "pkg/mod.py", "content": "x=1"}, {"path": "pkg/__pycache__/mod.pyc", "content": "bin"}]):
        build_merge_helpers._write_generated_code_to_disk(out_dir, "tree", {})
    assert (out_dir / "pkg" / "mod.py").is_file() and not (out_dir / "pkg" / "__pycache__").exists()
    build_merge_helpers._write_source_bundle_to_disk(out_dir, "inline code", {"filename": "raw.txt"})
    assert (out_dir / "raw.txt").is_file()
    with patch("orchestrator.workspace.workspace_from_mission_metadata", return_value=ws_obj):
        build_merge_helpers._write_artifact_to_disk(
            SimpleNamespace(delivery_dir=tmp_path / "d2"), "m_blk",
            {"status": "blocked", "artifact_type": "generated_code", "artifact_text": "x"},
            metadata={"spend_cap_hit": True},
        )
    assert (tmp_path / "d2" / ".blocked" / "m_blk" / "real.py").is_file()


def test_runtime_qc_helpers_full_paths() -> None:
    meta: dict[str, Any] = {
        "runtime_qc_report": {"verdict": "FAIL", "harness_version": 1},
        "testdata_manifest": {"x": 1},
        "integration_tests": {"test_code": "x" * 100},
    }
    runtime_qc_helpers._requalify_runtime_qc(meta, meta["runtime_qc_report"])
    assert "runtime_qc_report" not in meta and "integration_tests" not in meta

    # _evaluate_workspace_preservation
    fake_ws = SimpleNamespace(workspace_dir=Path("."), workspace_id="ws1")
    meta_pres: dict[str, Any] = {"feature_contract": {"baseline_policy": "characterise_then_preserve"}}
    with (
        patch("orchestrator.workspace.workspace_from_mission_metadata", return_value=fake_ws),
        patch("orchestrator.baseline_verification.load_workspace_baseline", return_value=None),
        patch("orchestrator.baseline_verification.capture_workspace_baseline", AsyncMock(return_value={"language": "python"})),
        patch("orchestrator.baseline_verification.generate_characterisation_tests", AsyncMock(return_value={"language": "python", "characterisation_status": "committed"})),
        patch("orchestrator.baseline_verification.evaluate_preservation_gate", AsyncMock(return_value={"verdict": "PRESERVED"})),
    ):
        rep = asyncio.run(
            runtime_qc_helpers._evaluate_workspace_preservation(
                metadata=meta_pres, settings=SimpleNamespace(docker_bin="docker"), enforcement_enabled=True
            )
        )
    assert rep is not None and rep["verdict"] == "PRESERVED"

    # _ensure_workspace_dependencies_provisioned
    meta_dep: dict[str, Any] = {}
    with (
        patch("orchestrator.workspace.workspace_from_mission_metadata", return_value=fake_ws),
        patch("orchestrator.dependency_provisioner.request_workspace_provisioning", AsyncMock(return_value={"dep_cache_dir": "/deps"})),
    ):
        prov = asyncio.run(
            runtime_qc_helpers._ensure_workspace_dependencies_provisioned(
                metadata=meta_dep, generated_output={"dependencies": ["requests"]}, manifest={},
                mission_id="m1", target_language="python", settings=SimpleNamespace(),
            )
        )
    assert prov == {"dep_cache_dir": "/deps"}

    # _maybe_run_gap_sweep_repair (success + rollback)
    mission = SimpleNamespace(mission_id="m1", requested_target_language="python", metadata={})
    fake_pkg = SimpleNamespace(
        generate_code_from_contract=AsyncMock(return_value={"generated_code": "### app.py\nprint(2)\n"})
    )
    fake_rt = SimpleNamespace(
        _pkg=lambda: fake_pkg,
        _mission_context=lambda _m, _md: {},
        run_runtime_qc=AsyncMock(return_value={"verdict": "PASS"}),
    )
    gen_out = {"generated_code": "### app.py\nprint(1)\n", "files": [{"path": "app.py", "content": "print(1)"}]}
    gap_rep = {"passed": False, "verdict": "FAIL", "repair_target_files": ["app.py"], "blocking_gaps": [{"id": "g1"}], "counts": {"blocking": 1}}
    meta_gap: dict[str, Any] = {}
    with (
        patch("orchestrator.gap_analysis.run_post_build_gap_analysis", return_value={"passed": True, "verdict": "PASS", "counts": {"blocking": 0}}),
        patch("orchestrator.rqca_repair.merge_repaired_files", return_value="### app.py\nprint(2)\n"),
    ):
        cand, recheck, _ = asyncio.run(
            runtime_qc_helpers._maybe_run_gap_sweep_repair(
                rt=fake_rt, settings=None, mission=mission, metadata=meta_gap,
                generated_output=gen_out, manifest={}, execution={"verdict": "PASS"},
                gap_report=gap_rep, vis_qc_report=None, target_language="python",
            )
        )
    assert recheck["verdict"] == "PASS" and meta_gap["gap_sweep_repair_rolled_back"] is False and "print(2)" in cand["generated_code"]

    # _run_post_qc_sweeps_and_gap_analysis (non-UI sweep + gap repair + error fallback)
    with (
        patch.object(runtime_qc_helpers, "_rt", return_value=fake_rt),
        patch("orchestrator.visual_qc._find_browser_page_in_output", return_value=None),
        patch("orchestrator.entrypoint_sweep.run_non_ui_entrypoint_sweep", AsyncMock(return_value={"verdict": "PASS"})),
        patch("orchestrator.gap_analysis.run_post_build_gap_analysis", return_value=gap_rep),
        patch.object(runtime_qc_helpers, "_maybe_run_gap_sweep_repair", AsyncMock(return_value=(gen_out, {"verdict": "PASS"}, gap_rep))),
    ):
        asyncio.run(
            runtime_qc_helpers._run_post_qc_sweeps_and_gap_analysis(
                settings=SimpleNamespace(entrypoint_sweep_enabled=True), mission=mission,
                metadata={}, generated_output=gen_out, manifest={},
                execution={"verdict": "PASS"}, target_language="python",
            )
        )

    meta_err: dict[str, Any] = {}
    with (
        patch.object(runtime_qc_helpers, "_rt", return_value=fake_rt),
        patch("orchestrator.visual_qc._find_browser_page_in_output", return_value="index.html"),
        patch("orchestrator.gap_analysis.run_post_build_gap_analysis", side_effect=RuntimeError("gap boom")),
    ):
        asyncio.run(
            runtime_qc_helpers._run_post_qc_sweeps_and_gap_analysis(
                settings=SimpleNamespace(entrypoint_sweep_enabled=True), mission=mission,
                metadata=meta_err, generated_output=gen_out, manifest={},
                execution={"verdict": "PASS"}, target_language="python",
            )
        )
    assert meta_err["gap_analysis_report"]["verdict"] == "ERROR"

    # additional runtime_qc_helpers branches: rollback, no-cap override, non-strict ledger error, raise_on_error signature
    meta_rb: dict[str, Any] = {}
    fake_rt_fail = SimpleNamespace(
        _pkg=lambda: SimpleNamespace(generate_code_from_contract=AsyncMock(return_value={"generated_code": "### app.py\nbad\n"})),
        _mission_context=lambda _m, _md: {},
        run_runtime_qc=AsyncMock(return_value={"verdict": "FAIL"}),
    )
    with patch("orchestrator.rqca_repair.merge_repaired_files", return_value="### app.py\nbad\n"):
        orig, exec_r, _ = asyncio.run(
            runtime_qc_helpers._maybe_run_gap_sweep_repair(
                rt=fake_rt_fail, settings=None, mission=mission, metadata=meta_rb,
                generated_output=gen_out, manifest={}, execution={"verdict": "PASS"},
                gap_report=gap_rep, vis_qc_report=None, target_language="python",
            )
        )
    assert meta_rb["gap_sweep_repair_rolled_back"] is True and exec_r["verdict"] == "PASS" and orig == gen_out

    assert asyncio.run(
        runtime_qc_helpers._refresh_spend_cap_state(
            settings=None, mission_id="m1", metadata={"spend_cap": {"operator_override": True}}
        )
    ) == ("over_cap_continue", False)
    assert asyncio.run(
        runtime_qc_helpers._refresh_spend_cap_state(
            settings=None, mission_id="m1", metadata={"spend_cap_hit": True}
        )
    ) == ("pause", False)
    assert asyncio.run(
        runtime_qc_helpers._refresh_spend_cap_state(
            settings=None, mission_id="m1", metadata={"spend_cap": {"state": "ok"}}
        )
    ) == ("ok", False)

    async def _usage_with_flag(*, settings: Any, mission_id: str, raise_on_error: bool = False) -> dict[str, Any]:
        return {"estimated_cost_usd": 0.5}

    with patch("orchestrator.llm_cost_ledger.get_mission_token_usage", _usage_with_flag):
        st_ok, _ = asyncio.run(
            runtime_qc_helpers._refresh_spend_cap_state(
                settings=None, mission_id="m1", metadata={"spend_cap_usd": 5.0, "on_spend_cap": "continue"}
            )
        )
    assert st_ok == "ok"

    with patch("orchestrator.llm_cost_ledger.get_mission_token_usage", AsyncMock(side_effect=RuntimeError("offline"))):
        st_cont, _ = asyncio.run(
            runtime_qc_helpers._refresh_spend_cap_state(
                settings=None, mission_id="m1", metadata={"spend_cap_usd": 5.0, "on_spend_cap": "continue"}
            )
        )
    assert st_cont == "over_cap_continue"

    # skip reason / policy / baseline branches
    assert runtime_qc_helpers._baseline_policy({"feature_contract": {"baseline_policy": "Greenfield"}}) == "greenfield"
    assert runtime_qc_helpers._preservation_blocks({"verdict": "REGRESSED"}) is True
    assert runtime_qc_helpers._preservation_blocks({"verdict": "PASS"}) is False
    assert asyncio.run(
        runtime_qc_helpers._evaluate_workspace_preservation(
            metadata={"feature_contract": {"baseline_policy": "greenfield"}}, settings=None, enforcement_enabled=True
        )
    ) is None
    with patch("orchestrator.workspace.workspace_from_mission_metadata", return_value=None):
        assert asyncio.run(
            runtime_qc_helpers._evaluate_workspace_preservation(metadata={}, settings=None, enforcement_enabled=True)
        ) is None
        assert asyncio.run(
            runtime_qc_helpers._ensure_workspace_dependencies_provisioned(
                metadata={}, generated_output={}, manifest={}, mission_id="m1", target_language="python", settings=None
            )
        ) is None

