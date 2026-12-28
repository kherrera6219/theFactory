"""Comprehensive unit tests for Support Ring, Protocol Bus (6 lanes), Knowledge Lake
(PostgreSQL + Qdrant + Milvus), Neo4j, SeaweedFS, and Phase 4 builder/gate upgrades.
"""
from __future__ import annotations

import asyncio
import base64
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "orchestrator"))

agent_personas = importlib.import_module("orchestrator.agent_personas")
agent_registry = importlib.import_module("orchestrator.agent_registry")
audit_events = importlib.import_module("orchestrator.audit_events")
broker_throttle = importlib.import_module("orchestrator.broker_throttle")
compliance_scanner = importlib.import_module("orchestrator.compliance_scanner")
dependency_absorption = importlib.import_module("orchestrator.dependency_absorption")
deploy_exporter = importlib.import_module("orchestrator.deploy_exporter")
github_pr_exporter = importlib.import_module("orchestrator.github_pr_exporter")
hw_agent = importlib.import_module("orchestrator.hw_agent")
knowledge_lake = importlib.import_module("orchestrator.knowledge_lake")
llm_cost_ledger = importlib.import_module("orchestrator.llm_cost_ledger")
main_mod = importlib.import_module("orchestrator.main")
milvus_store = importlib.import_module("orchestrator.milvus_store")
models = importlib.import_module("orchestrator.models")
project_bus = importlib.import_module("orchestrator.project_bus")
testdata_agent = importlib.import_module("orchestrator.testdata_agent")
visual_qc = importlib.import_module("orchestrator.visual_qc")


# ---------------------------------------------------------------------------
# Phase 1: Personas, portable HW profiles, Accountant & support audit ledger
# ---------------------------------------------------------------------------

def test_phase1_personas_cover_designer_audio_hw_security_is() -> None:
    by_code = {a.short_code: a for a in agent_registry.AGENT_REGISTRY}
    for code, expected in (
        ("DESIGNER", "user stories"),
        ("AUDIO", "Web Audio API"),
        ("HW", "portable"),
        ("SECURITY", "cryptography"),
        ("IS", "Knowledge Lake"),
    ):
        persona = agent_personas.build_agent_persona(by_code[code])
        assert expected.lower() in persona.master_instruction.lower(), code


def test_phase1_hw_target_profiles_portable_and_explicit_aw1(monkeypatch) -> None:
    monkeypatch.delenv("HW_TARGET_PROFILE", raising=False)
    assert (
        hw_agent.resolve_hw_target_profile(language="javascript", prompt="Build a canvas game")[
            "profile_id"
        ]
        == "browser_60fps"
    )
    assert (
        hw_agent.resolve_hw_target_profile(language="rust", prompt="CLI parser")["profile_id"]
        == "systems_native"
    )
    assert (
        hw_agent.resolve_hw_target_profile(language="python", prompt="IoT edge sensor daemon")[
            "profile_id"
        ]
        == "mobile_constrained"
    )
    assert (
        hw_agent.resolve_hw_target_profile(language="python", prompt="FastAPI REST service")[
            "profile_id"
        ]
        == "container_standard"
    )
    monkeypatch.setenv("HW_TARGET_PROFILE", "aw1")
    assert (
        hw_agent.resolve_hw_target_profile(language="rust", prompt="CLI parser")["profile_id"]
        == "aw1"
    )


def test_phase1_accountant_budget_warning_and_efficiency_report() -> None:
    usage = {
        "estimated_cost_usd": 0.80,
        "total_tokens": 10000,
        "call_count": 6,
        "unknown_pricing_count": 0,
        "by_agent": [
            {
                "agent_id": "AGENT-14-PYTHON",
                "provider": "gemini",
                "model": "gemini-4-neon",
                "input_tokens": 6000,
                "output_tokens": 4000,
                "cost_usd": 0.80,
            }
        ],
    }
    status = llm_cost_ledger.evaluate_mission_budget_status(usage, cap_usd=1.00)
    assert status["warning"] is True
    assert status["exceeded"] is False
    assert status["pct_used"] == 80.0
    assert status["status"] == "warning"

    report = llm_cost_ledger.build_cost_efficiency_report(
        mission_id="mission-finops",
        usage_summary=usage,
        cap_usd=1.00,
        estimated_cost_usd=0.50,
    )
    assert report["agent_id"] == "AGENT-04-ACCOUNTANT"
    assert report["variance_usd"] == 0.3
    assert report["top_spenders"][0]["agent_id"] == "AGENT-14-PYTHON"


def test_phase1_new_event_types_validate_on_mission_event() -> None:
    for et in (
        "MISSION_BUDGET_WARNING",
        "MISSION_COST_EFFICIENCY_REPORTED",
        "MISSION_HW_PROFILE_APPLIED",
        "MISSION_DEPLOY_ARTIFACTS_GENERATED",
        "MISSION_LICENSE_COMPLIANCE_CHECKED",
        "MISSION_CHANGELOG_GENERATED",
        "MISSION_DEP_HYGIENE_CHECKED",
        "MISSION_TESTDATA_VECTORS_READY",
    ):
        ev = models.MissionEvent(
            mission_id="m-1",
            new_state=models.MissionState.running,
            event_type=et,
            ts="2026-12-18T00:00:00+00:00",
        )
        assert ev.event_type == et


def test_phase1_record_support_agent_action_safe_without_app(monkeypatch) -> None:
    assert (
        asyncio.run(
            audit_events.record_support_agent_action(
                None,
                mission_id="m-1",
                agent_id="AGENT-09-HW",
                event_type="MISSION_HW_PROFILE_APPLIED",
            )
        )
        is None
    )

    recorded: list[dict[str, Any]] = []

    async def _fake_record(app: Any, **kwargs: Any) -> dict[str, Any]:
        recorded.append(kwargs)
        return {"event_id": "evt-1"}

    monkeypatch.setattr(audit_events, "record_audit_event", _fake_record)
    monkeypatch.setattr(
        audit_events.storage,
        "fetch_mission",
        lambda _s, mid: SimpleNamespace(mission_id=mid, metadata={}),
    )
    fake_app = SimpleNamespace(state=SimpleNamespace(settings=SimpleNamespace()))
    res = asyncio.run(
        audit_events.record_support_agent_action(
            fake_app,
            mission_id="m-1",
            agent_id="AGENT-09-HW",
            event_type="MISSION_HW_PROFILE_APPLIED",
            payload_summary={"profile_id": "systems_native"},
        )
    )
    assert res == {"event_id": "evt-1"}
    assert recorded[0]["agent_id"] == "AGENT-09-HW"


# ---------------------------------------------------------------------------
# Phase 2: Rho throttling & Delta Support Ring verdict isolation
# ---------------------------------------------------------------------------

def test_phase2_broker_throttle_scales_workers_and_expires() -> None:
    broker_throttle.reset_throttle_state()
    assert broker_throttle.effective_parallel_workers(4, now=10.0) == 4

    broker_throttle.record_rho_throttle(
        rate_limit_action="throttle",
        agent_target="AGENT-14-PYTHON",
        cooldown_seconds=20.0,
        now=10.0,
    )
    assert (
        broker_throttle.effective_parallel_workers(4, agent_target="AGENT-14-PYTHON", now=15.0)
        == 1
    )
    assert (
        broker_throttle.effective_parallel_workers(4, agent_target="AGENT-22-RUST", now=15.0) == 4
    )
    assert (
        broker_throttle.effective_parallel_workers(4, agent_target="AGENT-14-PYTHON", now=35.0)
        == 4
    )
    broker_throttle.reset_throttle_state()


def test_phase2_rho_handler_updates_throttle_state() -> None:
    broker_throttle.reset_throttle_state()
    asyncio.run(
        main_mod._handle_rho_traffic_control(
            {
                "payload": {
                    "rate_limit_action": "degrade",
                    "agent_target": "global",
                    "metadata": {"retry_after_seconds": 15},
                }
            }
        )
    )
    snap = broker_throttle.get_throttle_snapshot()
    assert snap["throttled"] is True
    assert snap["entries"][0]["max_workers"] == 2
    broker_throttle.reset_throttle_state()


def test_phase2_delta_handler_isolates_support_verdicts(monkeypatch) -> None:
    saved_meta: dict[str, Any] = {}
    fake_mission = SimpleNamespace(
        mission_id="mission-abc",
        metadata={"delta_audit_gate": {"audit_result": "pass", "passed": True, "pod": "pod_a"}},
    )
    monkeypatch.setattr(
        main_mod.app.state,
        "settings",
        SimpleNamespace(event_driven_control_plane_enabled=True),
        raising=False,
    )
    import orchestrator.storage as storage_mod

    monkeypatch.setattr(storage_mod, "fetch_mission", lambda _s, _mid: fake_mission)

    def _merge(_s: Any, _mid: str, updates: dict[str, Any]) -> Any:
        merged = {**fake_mission.metadata, **updates}
        fake_mission.metadata = merged
        saved_meta.clear()
        saved_meta.update(merged)
        return fake_mission

    monkeypatch.setattr(storage_mod, "merge_mission_metadata_fields", _merge)
    asyncio.run(
        main_mod._handle_delta_audit_verdict(
            {
                "correlation_id": "delta-mission-abc-security-qc",
                "payload": {
                    "content": {
                        "audit_result": "fail",
                        "verification_method": "security_qc",
                        "tolerance_score": 0.0,
                        "findings": {"mission_id": "mission-abc"},
                    }
                },
            }
        )
    )
    # Pod-audit EDCP gate must NOT be clobbered by security-qc.
    assert saved_meta[main_mod.DELTA_AUDIT_GATE_KEY]["passed"] is True
    assert saved_meta["support_delta_verdicts"]["security_qc"]["passed"] is False


# ---------------------------------------------------------------------------
# Phase 3: Milvus search, Knowledge Lake dual-mirror/fallback, S3, Neo4j
# ---------------------------------------------------------------------------

def test_phase3_milvus_search_knowledge(monkeypatch) -> None:
    class _FakeSearchResult:
        """Mimic pymilvus SearchResult/ExtraList which is iterable/indexable but not a dict list subclass."""

        def __init__(self, rows: list[list[dict[str, Any]]]) -> None:
            self._rows = rows

        def __bool__(self) -> bool:
            return bool(self._rows)

        def __getitem__(self, idx: int) -> list[dict[str, Any]]:
            return self._rows[idx]

    class _FakeClient:
        def search(self, **kwargs: Any) -> _FakeSearchResult:
            assert kwargs["collection_name"] == "knowledge"
            return _FakeSearchResult(
                [
                    [
                        {
                            "distance": 0.91,
                            "entity": {
                                "mission_id": "__knowledge_lake__",
                                "knowledge_id": "docs.python.fastapi",
                                "content": '{"language":"python","combined_text":"FastAPI docs"}',
                                "created_at": "2026-12-18T00:00:00+00:00",
                            },
                        }
                    ]
                ]
            )

    settings = SimpleNamespace(
        milvus_enabled=True,
        milvus_collection="knowledge",
        milvus_timeout_seconds=5.0,
    )
    monkeypatch.setattr(milvus_store, "ensure_collection", lambda _s: None)
    monkeypatch.setattr(milvus_store, "_client", lambda _s: _FakeClient())
    rows = milvus_store.search_knowledge(settings, [0.1, 0.2], mission_id="__knowledge_lake__")
    assert len(rows) == 1
    assert rows[0]["backend"] == "milvus"
    assert rows[0]["score"] == 0.91


def test_phase3_knowledge_lake_dual_mirror_and_milvus_fallback(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    qdrant_calls: list[str] = []
    milvus_calls: list[str] = []
    pg_calls: list[str] = []

    monkeypatch.setattr(
        knowledge_lake, "upsert_knowledge", lambda _s, _m, kid, _p, _c: pg_calls.append(kid)
    )
    import orchestrator.qdrant_store as qs

    monkeypatch.setattr(qs, "upsert_knowledge", lambda _s, _m, kid, _p, _c: qdrant_calls.append(kid))
    monkeypatch.setattr(
        milvus_store, "upsert_knowledge", lambda _s, _m, kid, _p, _c: milvus_calls.append(kid)
    )

    settings = SimpleNamespace(
        qdrant_enabled=True,
        qdrant_collection="knowledge",
        qdrant_vector_size=4,
        milvus_enabled=True,
        milvus_vector_size=4,
        knowledge_embedding_provider="gemini",
        knowledge_embedding_api_key="test-key",
    )
    ok = knowledge_lake.index_mission_lesson(
        settings=settings,
        mission_id="mission-kl-1",
        category="standards",
        topic="owasp",
        language="python",
        summary="Always parameterize SQL queries.",
    )
    assert ok is True
    assert len(pg_calls) == 1
    assert len(qdrant_calls) == 1
    assert len(milvus_calls) == 1

    # Qdrant failure must transparently fall back to Milvus.
    def _boom(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("qdrant down")

    monkeypatch.setattr(qs, "ensure_collection", _boom)
    import orchestrator.knowledge_embeddings as ke

    monkeypatch.setattr(ke, "vector_for_content", lambda *_a, **_k: [0.1, 0.2, 0.3, 0.4])
    monkeypatch.setattr(
        milvus_store,
        "search_knowledge",
        lambda *_a, **_k: [
            {
                "knowledge_id": "lesson.standards.python.m1.owasp",
                "content": {"language": "python", "combined_text": "Parameterize SQL."},
                "score": 0.88,
            }
        ],
    )
    hits = knowledge_lake._vector_search(
        settings=settings,
        language_key="python",
        concept_key="sql",
        top_k=3,
    )
    assert len(hits) == 1
    assert hits[0]["backend"] == "milvus"


def test_phase3_visual_qc_mirrors_screenshots_to_seaweedfs(monkeypatch, tmp_path: Path) -> None:
    uploaded: list[tuple[str, bytes]] = []
    import orchestrator.object_store as obj_store

    monkeypatch.setattr(
        obj_store,
        "put_object",
        lambda _s, key, body, content_type="", metadata=None: (
            uploaded.append((key, body)) or {"bucket": "hgr", "key": key, "etag": "abc", "url": f"s3://hgr/{key}"}
        ),
    )
    png_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode("ascii")
    settings = SimpleNamespace(object_storage_enabled=True)
    paths, inline, refs = visual_qc._save_screenshots(
        [{"label": "initial", "mime_type": "image/png", "base64": png_b64}],
        output_dir=tmp_path,
        mission_id="mission-vis-1",
        settings=settings,
    )
    assert len(paths) == 1
    assert len(inline) == 1
    assert len(refs) == 1
    assert uploaded[0][0] == "visual-qc/mission-vis-1/initial.png"


def test_phase3_project_bus_loads_neo4j_graph_summary(monkeypatch) -> None:
    import orchestrator.neo4j_store as n4j

    monkeypatch.setattr(
        n4j,
        "list_mission_graph",
        lambda _s, mid, _lim: [
            {"relation_type": "HAS_LOGICNODE", "target_labels": ["LogicNode"], "target_properties": {}}
        ],
    )
    settings = SimpleNamespace(neo4j_enabled=True)
    summary = project_bus.load_project_graph_summary(settings, ["mission-prev"], limit=10)
    assert summary["enabled"] is True
    assert summary["node_labels"] == {"LogicNode": 1}
    assert summary["edges"][0]["relation_type"] == "HAS_LOGICNODE"


# ---------------------------------------------------------------------------
# Phase 4: Deploy scaffold, license scan, VC changelog, boundary vectors, dep hygiene
# ---------------------------------------------------------------------------

def test_phase4_deploy_scaffold_respects_existing_files() -> None:
    res = deploy_exporter.generate_deploy_scaffold(
        mission_id="m-deploy",
        language="python",
        generated_output={
            "filename": "app.py",
            "files": [
                {"path": "app.py", "content": "print('hi')"},
                {"path": "Dockerfile", "content": "FROM custom:1\n"},
            ],
        },
        hw_target_profile={"profile_id": "container_standard"},
        build_tier="full_v1",
    )
    assert res["agent_id"] == "AGENT-11-DEPLOY"
    assert "Dockerfile" in res["skipped_existing_paths"]
    assert "Dockerfile" not in res["files"]
    assert ".dockerignore" in res["files"]
    assert ".env.example" in res["files"]


def test_phase4_license_compliance_scanner_flags_copyleft_and_missing() -> None:
    bad = compliance_scanner.scan_license_compliance(
        {
            "files": [
                {"path": "package.json", "content": '{"name":"x","license":"AGPL-3.0-only"}'},
            ]
        },
        build_tier="enterprise_grade",
    )
    assert bad["passed"] is False
    assert bad["has_conflicts"] is True
    assert bad["conflicts"][0]["license"] == "AGPL"

    missing = compliance_scanner.scan_license_compliance(
        {"files": [{"path": "package.json", "content": '{"name":"x"}'}]},
        build_tier="enterprise_grade",
    )
    assert missing["has_conflicts"] is True
    assert missing["conflicts"][0]["license"] == "MISSING"

    clean = compliance_scanner.scan_license_compliance(
        {"files": [{"path": "package.json", "content": '{"name":"x","license":"MIT"}'}]},
        build_tier="enterprise_grade",
    )
    assert clean["passed"] is True


def test_phase4_vc_changelog_flags_stray_files() -> None:
    res = github_pr_exporter.generate_vc_changelog(
        "m-vc",
        {
            "mission_contract": {"title": "Orders API"},
            "vc_commit_strategy": {"conventional_type": "feat"},
            "generated_output": {
                "files": [
                    {"path": "app.py", "content": ""},
                    {"path": "__pycache__/app.cpython-312.pyc", "content": ""},
                    {"path": ".env", "content": "SECRET=1"},
                ]
            },
            "security_qc_report": {"verdict": "PASS"},
        },
    )
    assert res["agent_id"] == "AGENT-07-VC"
    assert "Orders API" in res["changelog_md"]
    assert "__pycache__/app.cpython-312.pyc" in res["stray_files"]
    assert ".env" in res["stray_files"]


def test_phase4_testdata_boundary_vectors_and_dep_hygiene() -> None:
    vecs = testdata_agent.generate_boundary_test_vectors(
        language="python",
        prompt="Build payment calculator",
        feature_contract={"title": "Payment Calc"},
    )
    assert vecs["agent_id"] == "AGENT-40-TESTDATA"
    assert vecs["vector_count"] >= 5

    hygiene = dependency_absorption.run_dependency_hygiene_check(
        {
            "files": [
                {"path": "requirements.txt", "content": "flask\nrequests==2.32.3\n"},
                {"path": "package.json", "content": '{"dependencies":{"lodash":"latest"}}'},
            ],
            "dependencies": ["flask", "lodash"],
        },
        language="python",
    )
    assert hygiene["agent_id"] == "AGENT-39-DEPABS"
    assert hygiene["passed"] is False
    assert len(hygiene["unpinned_dependencies"]) == 2


def test_build_mission_charter_normalizes_very_high_and_unknown_risk_levels() -> None:
    mf_base = importlib.import_module("orchestrator.mission_flow_v2.base")

    def _charter(complexity: str, *, build_tier: str = "full_v1", summary: str = "Build a complex platform") -> dict[str, Any]:
        return mf_base.build_mission_charter(
            mission_id="mission-risk-1",
            prompt="Build a complex platform",
            requested_target_language="typescript",
            feature_contract={
                "summary": summary,
                "build_tier": build_tier,
                "risk_assessment": {"complexity": complexity},
            },
            mission_type="BUILD_NEW",
            depth_mode="STANDARD",
            output_mode="FULL_BUILD",
        )

    assert _charter("very_high")["risk_level"] == "high"
    assert _charter("very_high", build_tier="enterprise_grade")["risk_level"] == "enterprise"
    assert _charter("critical")["risk_level"] == "high"
    assert _charter("unexpected_llm_label")["risk_level"] == "medium"
    short = _charter("very_high", summary="x")
    assert len(short["target_outcome"]) >= 3
    assert short["risk_level"] == "high"


def test_pm_followup_clears_clarification_loop_and_populates_out_of_scope() -> None:
    text_mod = importlib.import_module("orchestrator.llm_delegation.text")
    norm_mod = importlib.import_module("orchestrator.llm_delegation.normalizers")

    contract = {
        "intake_status": "needs_clarification",
        "clarifying_questions": ["Which framework?"],
        "clarifying_questions_structured": [{"id": "q1", "question": "Which framework?", "options": ["A", "B"]}],
        "ambiguity_score": 0.9,
        "summary": "Build app",
    }
    resolved = text_mod._apply_pm_product_clarification_policy(
        contract=contract,
        prompt="Build app",
        conversation_context={"answered_questions": [{"question": "Q", "answer": "A"}], "turn_count": 2},
    )
    assert resolved["intake_status"] == "ready"
    assert resolved["clarifying_questions"] == []
    assert resolved["clarifying_questions_structured"] == []
    assert resolved["ambiguity_score"] <= 0.35

    normalized = norm_mod._normalize_pm_feature_contract(
        raw={
            "title": "Test App",
            "summary": "Build a clean CLI",
            "intake_status": "ready",
            "out_of_scope": [],
            "functional_requirements": ["Run CLI"],
            "acceptance_criteria": ["Exits 0"],
        },
        provider="gemini",
        model="gemini-4-neon",
        route="primary",
        prompt="Build a clean CLI",
        requested_target_language="python",
    )
    assert len(normalized["out_of_scope"]) >= 1
