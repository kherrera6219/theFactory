"""Tests for Knowledge Lake Build Steps 3 & 4 (KL-09, KL-14, KL-17..KL-20)."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from unittest.mock import patch

from orchestrator.knowledge_pack_planning import assemble_planning_knowledge_context
from orchestrator.knowledge_pack_service import (
    InMemoryKnowledgePackStore,
    KnowledgePackService,
)
from orchestrator.knowledge_pack_worker import (
    EmbeddingReuseCache,
    ScopedResultCache,
    hybrid_query_packs,
    process_pending_jobs,
)
from orchestrator.llm_delegation.generators import (
    generate_ceo_delegation,
    generate_pm_feature_contract,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKS_ROOT = REPO_ROOT / "knowledge" / "packs"


def _copy_phase1(tmp_path: Path) -> Path:
    catalog = tmp_path / "packs"
    catalog.mkdir(parents=True, exist_ok=True)
    shutil.copytree(PACKS_ROOT / "phase-01", catalog / "phase-01")
    return catalog


def _published_service(tmp_path: Path) -> tuple[KnowledgePackService, dict]:
    svc = KnowledgePackService(
        InMemoryKnowledgePackStore(),
        catalog_dir=_copy_phase1(tmp_path),
    )
    prev = svc.preview("phase-01", scope="organization", owner="org-a")
    staged = svc.stage(
        "phase-01",
        scope="organization",
        owner="org-a",
        operator_id="op",
        idempotency_key="step34-init",
        expected_digest=prev["candidate_digest"],
    )
    svc.approve(
        import_id=staged["import_id"],
        approver_id="approver",
        expected_digest=staged["candidate_digest"],
    )
    pub = svc.publish(
        import_id=staged["import_id"],
        publisher_id="publisher",
        expected_generation=0,
        expected_digest=staged["candidate_digest"],
    )
    return svc, pub


def test_kl17_constrained_budget_omits_without_clipping(tmp_path: Path) -> None:
    svc, _ = _published_service(tmp_path)
    tight = assemble_planning_knowledge_context(
        query="Write a user story with observable acceptance criteria",
        provider="gemini",
        model="gemini-4-neon",
        operator_cap_tokens=180,
        agent_id="01",
        scope="organization",
        owner="org-a",
        service=svc,
        top_k=6,
    )
    assert tight["total_tokens"] <= tight["budget_tokens"]
    assert tight["omitted_ids"]
    # No half-cut entries: every selected entry is either full or intact summary.
    for entry in tight["selected"]:
        assert entry["mode"] in {"full", "summary"}


def test_kl18_full_playbook_survives_planning_assembly(tmp_path: Path) -> None:
    svc, _ = _published_service(tmp_path)
    ctx = assemble_planning_knowledge_context(
        query="Write a user story with observable acceptance criteria",
        provider="gemini",
        model="gemini-4-neon",
        tier="planning",
        agent_id="01",
        scope="organization",
        owner="org-a",
        service=svc,
        top_k=3,
    )
    assert ctx["selected"][0]["id"] == "P1-02"
    assert ctx["selected"][0]["mode"] == "full"
    assert "## Worked example" in ctx["prompt_block"]
    assert "## Acceptance check" in ctx["prompt_block"]


def test_kl19_pm_and_ceo_prompts_carry_pinned_playbooks_before_fetch(tmp_path: Path) -> None:
    svc, pub = _published_service(tmp_path)
    captured: list[tuple[str, str]] = []

    async def _fake_call_with_agent_system(*, prompt, call_context, **_kwargs):
        captured.append((call_context, prompt))
        if "pm feature contract" in call_context:
            return (
                {
                    "title": "Ledger Preview",
                    "summary": "Build ledger preview",
                    "intake_status": "ready",
                    "deliverables": ["app.py"],
                    "acceptance_criteria": ["AC-01"],
                },
                "gemini",
                "gemini-4-neon",
                "test",
            )
        return (
            {
                "pod_manager_agent_id": "AGENT-12-PODA-MGR",
                "specialist_agent_id": "AGENT-14-PYTHON",
                "rationale": "Python fits.",
            },
            "gemini",
            "gemini-4-neon",
            "test",
        )

    with patch(
        "orchestrator.llm_delegation.generators._call_with_agent_system",
        side_effect=_fake_call_with_agent_system,
    ):
        contract = asyncio.run(
            generate_pm_feature_contract(
                prompt="Write a user story with observable acceptance criteria for a ledger preview",
                mission_type="BUILD_NEW",
                depth_mode="STANDARD",
                output_mode="FULL_BUILD",
                requested_target_language="python",
                knowledge_pack_service=svc,
                knowledge_scope="organization",
                knowledge_owner="org-a",
                mission_id="m-kl19",
            )
        )
        assert "knowledge_snapshot" in contract
        snap_id = contract["knowledge_snapshot"]["snapshot_id"]
        assert snap_id
        assert "P1-02" in contract["knowledge_snapshot"]["selected_ids"]

        asyncio.run(
            generate_ceo_delegation(
                mission_context={
                    "prompt": "Write a user story with observable acceptance criteria",
                    "mission_type": "BUILD_NEW",
                    "requested_target_language": "python",
                    "feature_contract": contract,
                    "knowledge_pack_service": svc,
                    "knowledge_scope": "organization",
                    "knowledge_owner": "org-a",
                },
                requested_target_language="python",
            )
        )

    assert len(captured) == 2
    pm_prompt = captured[0][1]
    ceo_prompt = captured[1][1]
    assert pub["revision_id"] in pm_prompt
    assert pub["revision_id"] in ceo_prompt
    assert snap_id in pm_prompt
    assert snap_id in ceo_prompt
    assert "P1-02" in pm_prompt
    assert "P1-02" in ceo_prompt


def test_kl09_qdrant_down_falls_back_to_milvus_with_scope(tmp_path: Path) -> None:
    svc, _ = _published_service(tmp_path)
    snap = svc.create_snapshot(mission_id="m-kl09", scope="organization", owner="org-a")

    def _milvus_search(query: str, scope: str, owner: str, top_k: int) -> list[dict]:
        assert scope == "organization"
        assert owner == "org-a"
        return [
            {"id": "P1-02", "score": 0.95},
            {"id": "PRIVATE-OTHER-PROJECT", "score": 0.99},
        ]

    res = hybrid_query_packs(
        svc,
        query="user story acceptance",
        scope="organization",
        owner="org-a",
        snapshot_id=snap["snapshot_id"],
        qdrant_available=False,
        milvus_available=True,
        qdrant_search=lambda *_: (_ for _ in ()).throw(RuntimeError("qdrant down")),
        milvus_search=_milvus_search,
    )
    assert res["backend_used"] == "hybrid_milvus_fallback"
    returned_ids = [r["id"] for r in res["results"]]
    assert "P1-02" in returned_ids
    assert "PRIVATE-OTHER-PROJECT" not in returned_ids


def test_kl14_permission_and_auth_epoch_invalidate_cached_hit(tmp_path: Path) -> None:
    svc, pub = _published_service(tmp_path)
    cache = ScopedResultCache()

    first = hybrid_query_packs(
        svc,
        query="user story acceptance criteria",
        scope="organization",
        owner="org-a",
        result_cache=cache,
        authorize_fn=lambda s, o: True,
    )
    assert first["cache_hit"] is False
    assert first["results"][0]["id"] == "P1-02"

    second = hybrid_query_packs(
        svc,
        query="user story acceptance criteria",
        scope="organization",
        owner="org-a",
        result_cache=cache,
        authorize_fn=lambda s, o: True,
    )
    assert second["cache_hit"] is True

    # Membership revoked -> denied even though cached entry exists.
    denied = hybrid_query_packs(
        svc,
        query="user story acceptance criteria",
        scope="organization",
        owner="org-a",
        result_cache=cache,
        authorize_fn=lambda s, o: False,
    )
    assert denied["backend_used"] == "denied"
    assert denied["results"] == []

    # Revoking a doc bumps auth_epoch and invalidates cached hit.
    target_vid = first["results"][0]["doc_version_id"]
    svc.revoke(
        pack_key=pub["pack_key"],
        doc_version_id=target_vid,
        operator_id="sec",
        reason="test revoke",
    )
    after = hybrid_query_packs(
        svc,
        query="user story acceptance criteria",
        scope="organization",
        owner="org-a",
        result_cache=cache,
        authorize_fn=lambda s, o: True,
    )
    assert after["cache_hit"] is False
    assert all(r["id"] != "P1-02" for r in after["results"])


def test_kl20_milvus_retry_reuses_embedding_without_extra_charge(tmp_path: Path) -> None:
    svc, pub = _published_service(tmp_path)
    # Trim to 1 document version's jobs to make assertion crystal clear.
    target_doc_vid = svc.store.list_jobs(revision_id=pub["revision_id"])[0]["doc_version_id"]
    svc.store.jobs = {
        k: v
        for k, v in svc.store.jobs.items()
        if v.get("doc_version_id") == target_doc_vid and v["target_store"] in {"qdrant", "milvus"}
    }
    embed_calls = 0

    def _embed(text: str) -> list[float]:
        nonlocal embed_calls
        embed_calls += 1
        return [0.1, 0.2, 0.3]

    milvus_attempts = 0

    def _flaky_milvus(doc: dict, vec: list[float]) -> bool:
        nonlocal milvus_attempts
        milvus_attempts += 1
        if milvus_attempts == 1:
            raise ConnectionError("transient milvus outage")
        return True

    cache = EmbeddingReuseCache()
    run1 = process_pending_jobs(
        svc.store,
        embed_fn=_embed,
        qdrant_upsert=lambda doc, vec: True,
        milvus_upsert=_flaky_milvus,
        embedding_cache=cache,
        revision_id=pub["revision_id"],
    )
    assert run1["verified"] == 1
    assert run1["failed"] == 1
    assert run1["embedding_calls"] == 1
    assert run1["embedding_cache_hits"] == 1

    # Retry failed Milvus write: MUST reuse cached vector -> 0 extra embedding calls!
    run2 = process_pending_jobs(
        svc.store,
        embed_fn=_embed,
        qdrant_upsert=lambda doc, vec: True,
        milvus_upsert=_flaky_milvus,
        embedding_cache=cache,
        revision_id=pub["revision_id"],
    )
    assert run2["verified"] == 1
    assert run2["failed"] == 0
    assert run2["embedding_calls"] == 0
    assert run2["embedding_cache_hits"] == 1
    assert embed_calls == 1


def test_gap_kl01_qdrant_and_milvus_accept_precomputed_vectors() -> None:
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from orchestrator import milvus_store, qdrant_store

    q_settings = SimpleNamespace(
        qdrant_enabled=True,
        qdrant_url="http://qdrant:6333",
        qdrant_collection="test_col",
        qdrant_vector_size=8,
        qdrant_api_key="",
        qdrant_timeout_seconds=2.0,
        knowledge_embedding_provider="deterministic",
        knowledge_embedding_model="",
    )
    captured_q: dict = {}

    def _fake_q_req(_s, method, path, payload=None):
        captured_q["method"] = method
        captured_q["path"] = path
        captured_q["payload"] = payload
        return {"result": {"id": "pt-1"}}

    with (
        patch.object(qdrant_store, "ensure_collection"),
        patch.object(qdrant_store, "_request_json", side_effect=_fake_q_req),
        patch.object(qdrant_store, "_vector_for_content", side_effect=AssertionError("should reuse vector")),
    ):
        qdrant_store.upsert_knowledge(
            q_settings,
            "pack:p1",
            "doc-v1",
            {"combined_text": "hello"},
            "2026-12-21T00:00:00Z",
            vector=[1.0, 2.0, 3.0],
        )
        assert len(captured_q["payload"]["points"][0]["vector"]) == 8
        assert captured_q["payload"]["points"][0]["vector"][:3] == [1.0, 2.0, 3.0]
        assert qdrant_store.point_exists(q_settings, "pack:p1", "doc-v1") is True

    m_settings = SimpleNamespace(
        milvus_enabled=True,
        milvus_uri="http://milvus:19530",
        milvus_collection="test_col",
        milvus_vector_size=4,
        milvus_token="",
        milvus_timeout_seconds=2.0,
        knowledge_embedding_provider="deterministic",
        knowledge_embedding_model="",
    )
    fake_client = MagicMock()
    fake_client.query.return_value = [{"knowledge_id": "doc-v1"}]
    with (
        patch.object(milvus_store, "ensure_collection"),
        patch.object(milvus_store, "_client", return_value=fake_client),
        patch.object(milvus_store, "_vector_for_content", side_effect=AssertionError("should reuse vector")),
    ):
        milvus_store.upsert_knowledge(
            m_settings,
            "pack:p1",
            "doc-v1",
            {"combined_text": "hello"},
            "2026-12-21T00:00:00Z",
            vector=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6],
        )
        upserted = fake_client.upsert.call_args.kwargs["data"][0]["vector"]
        import math
        assert len(upserted) == 4
        assert math.isclose(math.sqrt(sum(v * v for v in upserted)), 1.0, rel_tol=1e-6)
        assert milvus_store.point_exists(m_settings, "pack:p1", "doc-v1") is True


def test_gap_kl01_readback_failure_does_not_mark_verified(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from orchestrator import qdrant_store
    from orchestrator.knowledge_pack_worker import _default_qdrant_upsert

    settings = SimpleNamespace(
        qdrant_enabled=True,
        qdrant_url="http://qdrant:6333",
        qdrant_collection="test_col",
        qdrant_vector_size=4,
    )
    doc = {
        "pack_key": "organization:org-a:phase-01",
        "doc_version_id": "dv-1",
        "logical_doc_id": "P1-01",
        "normalized_sha256": "a" * 64,
        "full_text": "hello",
    }
    with (
        patch.object(qdrant_store, "upsert_knowledge"),
        patch.object(qdrant_store, "point_exists", return_value=False),
    ):
        assert _default_qdrant_upsert(settings, doc, [0.1, 0.2, 0.3, 0.4]) is False


def test_gap_kl04_job_leases_and_expired_reclaim(tmp_path: Path) -> None:
    svc, pub = _published_service(tmp_path)
    rev_id = pub["revision_id"]
    first_job_id = svc.store.list_jobs(revision_id=rev_id)[0]["job_id"]
    svc.store.jobs = {first_job_id: svc.store.jobs[first_job_id]}

    claimed = svc.store.claim_pending_jobs(worker_id="w1", revision_id=rev_id, limit=5, lease_seconds=60)
    assert len(claimed) == 1
    assert claimed[0]["state"] == "leased"
    assert claimed[0]["lease_owner"] == "w1"

    # Second worker must not double-claim while lease is active.
    assert svc.store.claim_pending_jobs(worker_id="w2", revision_id=rev_id, limit=5, lease_seconds=60) == []

    # Simulate expired lease -> w2 reclaims cleanly.
    svc.store.jobs[first_job_id]["lease_expires_at"] = "2020-01-01T00:00:00+00:00"
    reclaimed = svc.store.claim_pending_jobs(worker_id="w2", revision_id=rev_id, limit=5, lease_seconds=60)
    assert len(reclaimed) == 1
    assert reclaimed[0]["lease_owner"] == "w2"


def test_gap_kl02_sigma_pack_rev_avoids_legacy_is_stocked() -> None:
    from orchestrator import knowledge_lake
    from orchestrator import main as orch_main

    with (
        patch.object(knowledge_lake, "is_stocked", side_effect=AssertionError("must not query legacy mission_knowledge")),
        patch("orchestrator.storage_core.get_connection") as fake_conn,
    ):
        fake_cur = fake_conn.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        fake_cur.fetchone.return_value = (1,)
        asyncio.run(
            orch_main._handle_sigma_knowledge_ready(
                {
                    "payload": {
                        "content": {
                            "mission_id": "pack-rev:krev_1234567890",
                            "languages": ["general"],
                        }
                    }
                }
            )
        )
        fake_cur.execute.assert_called_once()
        assert "knowledge_revisions" in fake_cur.execute.call_args[0][0]


def test_codegen_prompt_parts_places_playbooks_in_stable_prefix() -> None:
    from orchestrator.llm_delegation.prompts import _build_codegen_prompt_parts

    sentinel_block = (
        "Reference Knowledge Lake Playbooks:\n"
        "### [P2-03] Protect public TypeScript contracts\n"
        "## Worked example\nexport interface SafeContract { id: string; }\n"
    )
    stable, dynamic = _build_codegen_prompt_parts(
        mission_context={
            "mission_id": "m-prefix",
            "knowledge_pack_block": sentinel_block,
        },
        mission_contract={"contract_summary": "Build API"},
        logicnodes=[],
        target_language="typescript",
        specialist_agent_id="AGENT-15-JAVASCRIPT",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    assert "P2-03" in stable
    assert "## Worked example" in stable
    assert "SafeContract" in stable
    assert "P2-03" not in dynamic


def test_heading_chunking_preserves_exact_coverage() -> None:
    from orchestrator.knowledge_pack_service import chunk_document_text

    doc = (
        "# Playbook Title\n\n"
        + ("Intro context describing why this practice matters. " * 6)
        + "\n\n## Guidance\n\n"
        + ("Keep contracts strict and validate inputs at boundaries. " * 6)
        + "\n\n## Worked example\n\n```python\ndef add(a: int, b: int) -> int:\n    return a + b\n```\n"
        + ("Verify positive, zero, and negative cases thoroughly. " * 4)
        + "\n\n## Acceptance check\n\n"
        + ("All unit tests pass cleanly with zero skipped assertions. " * 5)
    )
    chunks = chunk_document_text(doc, target_chars=4000, max_chars=5000)
    assert len(chunks) >= 2
    assert "".join(c["chunk_text"] for c in chunks) == doc
    assert chunks[0]["char_start"] == 0
    assert chunks[-1]["char_end"] == len(doc)
    for prev, cur in zip(chunks, chunks[1:], strict=False):
        assert prev["char_end"] == cur["char_start"]


def test_upload_pack_archive_accepts_valid_and_rejects_zip_slip(tmp_path: Path) -> None:
    import io
    import zipfile

    import pytest
    from orchestrator.knowledge_pack_service import (
        PackValidationError,
        list_registered_packs,
        upload_pack_archive,
    )

    builtin = tmp_path / "builtin"
    extra = tmp_path / "extra"
    builtin.mkdir()
    extra.mkdir()

    # Build a valid ZIP from phase-01
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in (PACKS_ROOT / "phase-01").rglob("*"):
            if p.is_file():
                zf.write(p, arcname=f"custom-p1/{p.relative_to(PACKS_ROOT / 'phase-01').as_posix()}")
    uploaded = upload_pack_archive(buf.getvalue(), extra, pack_name="custom-p1")
    assert uploaded["pack_id"] == "custom-p1"
    assert uploaded["source"] == "custom"
    assert uploaded["eligible_count"] == 12
    listed = list_registered_packs(builtin, extra_catalog_dirs=[extra])
    assert any(p["pack_id"] == "custom-p1" and p["source"] == "custom" for p in listed)

    # Zip-slip archive MUST be rejected with zero files written outside/inside.
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../escape.txt", "boom")
    with pytest.raises(PackValidationError, match="Unsafe path"):
        upload_pack_archive(evil.getvalue(), extra)
    assert not (tmp_path / "escape.txt").exists()

    # Invalid/missing manifest MUST be rejected cleanly with zero leftovers.
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("notes.md", "# Not a pack\n")
    before = set(extra.iterdir())
    with pytest.raises(PackValidationError, match="manifest.json"):
        upload_pack_archive(bad.getvalue(), extra)
    assert set(extra.iterdir()) == before
