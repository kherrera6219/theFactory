"""Tests for Build Step 2 durable Knowledge Lake pack publication (KL-02..KL-16)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from orchestrator.knowledge_pack_service import (
    DigestMismatchError,
    GenerationConflictError,
    IdempotencyConflictError,
    InMemoryKnowledgePackStore,
    InvalidStateError,
    KnowledgePackService,
    LabelConflictError,
    PackValidationError,
    chunk_document_text,
    resolve_registered_pack_dir,
)
from orchestrator.workspace_indexer import _sync_new_chunks_to_knowledge_lake

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKS_ROOT = REPO_ROOT / "knowledge" / "packs"
V015_PATH = (
    REPO_ROOT
    / "services"
    / "orchestrator"
    / "orchestrator"
    / "migrations"
    / "V015_knowledge_packs.sql"
)


def _copy_phase1(tmp_path: Path, name: str = "phase-01") -> Path:
    catalog = tmp_path / "packs"
    catalog.mkdir(parents=True, exist_ok=True)
    dest = catalog / name
    shutil.copytree(PACKS_ROOT / "phase-01", dest)
    return catalog


def _make_service(
    catalog: Path,
    *,
    vector_stores_enabled: dict[str, bool] | None = None,
) -> KnowledgePackService:
    return KnowledgePackService(
        InMemoryKnowledgePackStore(),
        catalog_dir=catalog,
        vector_stores_enabled=vector_stores_enabled,
    )


def _stage_approve_publish(
    svc: KnowledgePackService,
    pack_name: str = "phase-01",
    *,
    scope: str = "organization",
    owner: str = "org-a",
    key: str = "idem-1",
    expected_generation: int = 0,
) -> tuple[dict, dict, dict]:
    prev = svc.preview(pack_name, scope=scope, owner=owner)
    staged = svc.stage(
        pack_name,
        scope=scope,
        owner=owner,
        operator_id="op-1",
        idempotency_key=key,
        expected_digest=prev["candidate_digest"],
        expected_generation=expected_generation,
    )
    approved = svc.approve(
        import_id=staged["import_id"],
        approver_id="approver-1",
        expected_digest=staged["candidate_digest"],
    )
    published = svc.publish(
        import_id=staged["import_id"],
        publisher_id="publisher-1",
        expected_generation=expected_generation,
        expected_digest=staged["candidate_digest"],
    )
    return staged, approved, published


def test_kl02_unpublished_draft_hidden_until_published(tmp_path: Path) -> None:
    svc = _make_service(_copy_phase1(tmp_path))
    prev = svc.preview("phase-01", scope="organization", owner="org-a")
    staged = svc.stage(
        "phase-01",
        scope="organization",
        owner="org-a",
        operator_id="op-1",
        idempotency_key="draft-1",
        expected_digest=prev["candidate_digest"],
    )
    # Ordinary query sees 0 draft hits.
    public_hits = svc.query(
        "Write a user story with observable acceptance criteria",
        scope="organization",
        owner="org-a",
    )
    assert public_hits["eligible_doc_count"] == 0
    assert public_hits["results"] == []

    # Authorized review mode sees the staged pack and ranks P1-02 first with full text.
    review_hits = svc.query(
        "Write a user story with observable acceptance criteria",
        scope="organization",
        owner="org-a",
        agent_id="01",
        review_import_id=staged["import_id"],
    )
    assert review_hits["eligible_doc_count"] == 12
    assert review_hits["results"][0]["id"] == "P1-02"
    assert "## Worked example" in review_hits["results"][0]["full_text"]
    assert "## Acceptance check" in review_hits["results"][0]["full_text"]


def test_kl03_idempotent_stage_and_conflict(tmp_path: Path) -> None:
    catalog = _copy_phase1(tmp_path)
    svc = _make_service(catalog)
    first = svc.stage(
        "phase-01", scope="organization", owner="org-a", operator_id="op", idempotency_key="k-1"
    )
    replay = svc.stage(
        "phase-01", scope="organization", owner="org-a", operator_id="op", idempotency_key="k-1"
    )
    assert first["import_id"] == replay["import_id"]
    assert replay["idempotent_replay"] is True

    # Mutate one file; reusing same idempotency key must conflict.
    p = catalog / "phase-01" / "P1-01-discovery.md"
    p.write_text(p.read_text(encoding="utf-8") + "\nExtra note.\n", encoding="utf-8")
    with pytest.raises(IdempotencyConflictError):
        svc.stage(
            "phase-01", scope="organization", owner="org-a", operator_id="op", idempotency_key="k-1"
        )


def test_kl04_changed_bytes_cannot_reuse_published_label(tmp_path: Path) -> None:
    catalog = _copy_phase1(tmp_path)
    svc = _make_service(catalog)
    _, _, pub = _stage_approve_publish(svc, key="v1-first")
    assert pub["generation"] == 1

    p = catalog / "phase-01" / "P1-02-stories.md"
    p.write_text(p.read_text(encoding="utf-8") + "\nChanged line.\n", encoding="utf-8")
    staged2 = svc.stage(
        "phase-01",
        scope="organization",
        owner="org-a",
        operator_id="op",
        idempotency_key="v1-changed",
        expected_generation=1,
    )
    svc.approve(
        import_id=staged2["import_id"],
        approver_id="approver-1",
        expected_digest=staged2["candidate_digest"],
    )
    with pytest.raises(LabelConflictError):
        svc.publish(
            import_id=staged2["import_id"],
            publisher_id="publisher-1",
            expected_generation=1,
            expected_digest=staged2["candidate_digest"],
        )
    assert svc.store.get_pack(pub["pack_key"])["active_revision_id"] == pub["revision_id"]


def test_kl05_and_kl06_reject_bad_pack_and_require_explicit_approval(tmp_path: Path) -> None:
    catalog = _copy_phase1(tmp_path)
    (catalog / "phase-01" / "P1-01-discovery.md").unlink()
    svc = _make_service(catalog)
    with pytest.raises(PackValidationError):
        svc.stage(
            "phase-01", scope="organization", owner="org-a", operator_id="op", idempotency_key="bad-1"
        )
    assert svc.store.get_pack("organization/org-a/phase-01") is None

    with pytest.raises(PackValidationError):
        resolve_registered_pack_dir(catalog, "../phase-01")

    # Cannot publish without explicit approval or with wrong digest.
    catalog2 = _copy_phase1(tmp_path / "good")
    svc2 = _make_service(catalog2)
    staged = svc2.stage(
        "phase-01", scope="organization", owner="org-a", operator_id="op", idempotency_key="ok-1"
    )
    with pytest.raises(InvalidStateError):
        svc2.publish(
            import_id=staged["import_id"],
            publisher_id="pub",
            expected_generation=0,
            expected_digest=staged["candidate_digest"],
        )
    with pytest.raises(DigestMismatchError):
        svc2.approve(
            import_id=staged["import_id"],
            approver_id="app",
            expected_digest="0" * 64,
        )


def test_kl07_stale_generation_publish_race_rejected(tmp_path: Path) -> None:
    catalog = _copy_phase1(tmp_path)
    svc = _make_service(catalog)
    staged1 = svc.stage(
        "phase-01", scope="organization", owner="org-a", operator_id="op", idempotency_key="race-1"
    )
    svc.approve(
        import_id=staged1["import_id"],
        approver_id="app-1",
        expected_digest=staged1["candidate_digest"],
    )
    manifest_path = catalog / "phase-01" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["version"] = "1.1.0"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    staged2 = svc.stage(
        "phase-01", scope="organization", owner="org-a", operator_id="op", idempotency_key="race-2"
    )
    svc.approve(
        import_id=staged2["import_id"],
        approver_id="app-2",
        expected_digest=staged2["candidate_digest"],
    )

    pub1 = svc.publish(
        import_id=staged1["import_id"],
        publisher_id="pub-1",
        expected_generation=0,
        expected_digest=staged1["candidate_digest"],
    )
    assert pub1["generation"] == 1
    with pytest.raises(GenerationConflictError):
        svc.publish(
            import_id=staged2["import_id"],
            publisher_id="pub-2",
            expected_generation=0,
            expected_digest=staged2["candidate_digest"],
        )


def test_kl08_and_kl10_durable_jobs_and_honest_store_status(tmp_path: Path) -> None:
    svc = _make_service(
        _copy_phase1(tmp_path),
        vector_stores_enabled={"qdrant": False, "milvus": False, "neo4j": False},
    )
    _, _, pub = _stage_approve_publish(svc, key="offline-pub")
    assert pub["store_status"]["postgres"] == "ready"
    assert pub["store_status"]["qdrant"] == "disabled"
    assert pub["store_status"]["milvus"] == "disabled"
    assert pub["store_status"]["neo4j"] == "disabled"
    assert pub["store_status"]["sigma"] == "pending"

    # Durable sigma notification job survives before Redis publish and can be resumed.
    resumed = svc.store.resume_pending_jobs(revision_id=pub["revision_id"])
    assert len(resumed) == 1
    assert resumed[0]["target_store"] == "sigma"

    # Local search still works with both vector stores disabled.
    hits = svc.query("ASVS verification evidence", scope="organization", owner="org-a")
    assert hits["results"][0]["id"] == "P1-11"


def test_kl11_and_kl12_unrelated_records_and_language_neutral_eligibility(tmp_path: Path) -> None:
    catalog = _copy_phase1(tmp_path)
    svc = _make_service(catalog)
    _stage_approve_publish(svc, key="p1-base")

    # Insert 300 unrelated newer records in the same scope (via store documents/revisions).
    pack_key = "organization/org-a/noise-pack"
    noise_docs = [
        {
            "id": f"N-{i:03d}",
            "file": f"n{i}.md",
            "library": "noise",
            "agents": [],
            "url": "https://example.org/n",
            "source": "Noise",
            "summary": f"Unrelated widget calibration record {i}",
            "deliverable": "Noise note",
            "title": f"Noise {i}",
            "raw_bytes": 32,
            "raw_sha256": f"{i:064x}",
            "normalized_sha256": f"{i:064x}",
            "text": f"Unrelated widget calibration record {i}",
            "language": "rust",
        }
        for i in range(300)
    ]
    report = {
        "version": "1.0.0",
        "editorial": {},
        "candidate_digest": "f" * 64,
        "eligible_count": 300,
        "total_raw_bytes": 9600,
        "excluded_unlisted_files": [],
        "diff": {},
        "documents": noise_docs,
    }
    staged = svc.store.stage_pack(
        pack_key=pack_key,
        scope="organization",
        owner="org-a",
        pack_id="noise-pack",
        operator_id="op",
        idempotency_key="noise-1",
        expected_generation=0,
        report=report,
    )
    svc.approve(import_id=staged["import_id"], approver_id="a", expected_digest="f" * 64)
    svc.publish(
        import_id=staged["import_id"],
        publisher_id="p",
        expected_generation=0,
        expected_digest="f" * 64,
    )

    # Go mission requesting general planning guidance still finds P1-02 (language-neutral).
    hits = svc.query(
        "Write a user story with observable acceptance criteria",
        scope="organization",
        owner="org-a",
        language="go",
        agent_id="01",
    )
    assert hits["results"][0]["id"] == "P1-02"


def test_kl13_cross_project_isolation(tmp_path: Path) -> None:
    svc = _make_service(_copy_phase1(tmp_path))
    _stage_approve_publish(svc, scope="project", owner="proj-alpha", key="alpha-1")
    other = svc.query("user story acceptance criteria", scope="project", owner="proj-beta")
    assert other["eligible_doc_count"] == 0
    assert other["results"] == []


def test_kl15_and_kl16_rollback_pins_existing_and_revocation_excludes_all(tmp_path: Path) -> None:
    catalog = _copy_phase1(tmp_path)
    svc = _make_service(catalog)
    _, _, pub1 = _stage_approve_publish(svc, scope="organization", owner="org-a", key="rel-1")
    snap_old = svc.create_snapshot(mission_id="m-old", scope="organization", owner="org-a")

    # Publish v1.1.0 with an updated P1-02 title.
    manifest_path = catalog / "phase-01" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["version"] = "1.1.0"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    p2_path = catalog / "phase-01" / "P1-02-stories.md"
    p2_path.write_text(
        p2_path.read_text(encoding="utf-8") + "\nUNIQUE_V11_MARKER\n",
        encoding="utf-8",
    )
    _, _, pub2 = _stage_approve_publish(
        svc, scope="organization", owner="org-a", key="rel-2", expected_generation=1
    )
    assert pub2["generation"] == 2

    # Roll back to v1.0.0: new snapshot sees v1.0.0; mission pinned to v1.1.0 or v1.0.0 keeps its pin.
    snap_v11 = svc.create_snapshot(mission_id="m-v11", scope="organization", owner="org-a")
    rb = svc.rollback(
        pack_key=pub1["pack_key"],
        target_revision_id=pub1["revision_id"],
        expected_generation=2,
        operator_id="op-rb",
        reason="revert bad edit",
    )
    assert rb["generation"] == 3
    assert rb["active_revision_id"] == pub1["revision_id"]

    new_hits = svc.query(
        "UNIQUE_V11_MARKER", scope="organization", owner="org-a"
    )
    assert new_hits["results"] == []
    pinned_v11_hits = svc.query(
        "UNIQUE_V11_MARKER",
        scope="organization",
        owner="org-a",
        snapshot_id=snap_v11["snapshot_id"],
    )
    assert len(pinned_v11_hits["results"]) == 1

    # KL-16: revoking P1-02 v1.1.0 immediately excludes it even from pinned snapshot and flags mission.
    rev_dvid = pinned_v11_hits["results"][0]["doc_version_id"]
    rev_res = svc.revoke(
        pack_key=pub1["pack_key"],
        doc_version_id=rev_dvid,
        operator_id="sec-op",
        reason="policy withdrawal",
    )
    assert rev_res["affected_snapshot_count"] == 1
    assert svc.store.get_snapshot(snap_v11["snapshot_id"])["flagged_for_review"] is True
    assert svc.store.get_snapshot(snap_old["snapshot_id"])["flagged_for_review"] is False
    after_revoke = svc.query(
        "UNIQUE_V11_MARKER",
        scope="organization",
        owner="org-a",
        snapshot_id=snap_v11["snapshot_id"],
    )
    assert after_revoke["results"] == []


def test_chunk_document_text_covers_entire_source_and_preserves_fences() -> None:
    short = "# Short\n\nComplete playbook text.\n"
    short_chunks = chunk_document_text(short)
    assert len(short_chunks) == 1
    assert short_chunks[0]["char_start"] == 0
    assert short_chunks[0]["char_end"] == len(short)

    long_doc = "# Title\n\n" + "\n\n".join(
        f"## Section {i}\n\nParagraph {i} " + ("word " * 120) + "\n```python\n# not a heading\nx = 1\n```"
        for i in range(6)
    )
    chunks = chunk_document_text(long_doc, target_chars=1200, max_chars=2200)
    assert len(chunks) >= 3
    reconstructed = "".join(c["chunk_text"] for c in chunks)
    assert reconstructed == long_doc
    assert chunks[0]["char_start"] == 0
    assert chunks[-1]["char_end"] == len(long_doc)
    for prev_c, next_c in zip(chunks, chunks[1:], strict=False):
        assert prev_c["char_end"] == next_c["char_start"]


def test_workspace_indexer_sync_is_synchronous_and_scoped() -> None:
    calls: list[tuple] = []

    def _fake_upsert(settings, mission_id, knowledge_id, content, created_at):
        calls.append((mission_id, knowledge_id, content))
        return {}

    chunks = [
        {
            "chunk_id": "chk-1",
            "language": "python",
            "symbol_name": "compute_total",
            "path": "src/calc.py",
            "text": "def compute_total(): return 42",
        }
    ]
    with patch("orchestrator.storage.upsert_knowledge", side_effect=_fake_upsert):
        count = _sync_new_chunks_to_knowledge_lake(
            chunks,
            workspace_id="ws-abc",
            settings=SimpleNamespace(),
        )
    assert count == 1
    assert len(calls) == 1
    assert calls[0][0] == "workspace:ws-abc"
    assert calls[0][0] != "__knowledge_lake__"
    assert calls[0][1] == "ws.ws-abc.chk-1"


def test_v015_migration_declares_all_8_tables_idempotently() -> None:
    sql = V015_PATH.read_text(encoding="utf-8")
    for table in (
        "knowledge_packs",
        "knowledge_revisions",
        "knowledge_documents",
        "knowledge_memberships",
        "knowledge_chunks",
        "knowledge_imports",
        "knowledge_jobs",
        "knowledge_snapshots",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in sql
    assert "ALTER TABLE mission_knowledge" not in sql
    assert "DROP TABLE mission_knowledge" not in sql
