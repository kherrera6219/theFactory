"""v2.4.0 verification tests for the 43 -> 70 expanded agent roster (Phases 0-6)."""

from __future__ import annotations

import asyncio

import pytest
from orchestrator.agent_base import LegacyAnalystAgent, make_agent
from orchestrator.agent_integrations import build_agent_integrations_snapshot
from orchestrator.agent_personas import build_agent_persona_profile
from orchestrator.agent_registry import AGENT_REGISTRY
from orchestrator.expanded_roles import (
    EXPANDED_ROLE_IDS,
    POD_E_ANALYST_BY_DIALECT,
    compute_artifact_digest,
    detect_legacy_source_dialects,
    format_expanded_briefs_for_prompt,
    generate_prebuild_specialty_briefs,
    plan_expanded_role_activations,
    run_independent_requirement_validation,
    run_pod_e_legacy_analysis,
    run_postbuild_verification_roles,
)
from orchestrator.heartbeat_service import _build_non_pod_heartbeat_payloads
from orchestrator.llm_delegation.prompts import _build_codegen_prompt


def test_registry_has_70_unique_agents_personas_heartbeats_and_integrations() -> None:
    assert len(AGENT_REGISTRY) == 70
    assert len({a.agent_id for a in AGENT_REGISTRY}) == 70
    assert len({a.index for a in AGENT_REGISTRY}) == 70
    assert len(EXPANDED_ROLE_IDS) == 27

    instructions: set[str] = set()
    for agent in AGENT_REGISTRY:
        profile = build_agent_persona_profile(
            agent=agent,
            protocols=["alpha"],
            data_systems=[{"name": "postgresql"}],
            llm_recommendation={"provider": "gemini", "model": "gemini-4-neon"},
        )
        assert profile["master_instruction"]
        instructions.add(profile["master_instruction"])
        inst = make_agent(agent.agent_id)
        if agent.category == "legacy_analyst":
            assert isinstance(inst, LegacyAnalystAgent)
        if agent.index >= 44:
            assert agent.role_contract is not None
    assert len(instructions) == 70

    hbs = _build_non_pod_heartbeat_payloads(
        runtime={
            "redis_ready": True,
            "db_ready": True,
            "protocol_ready": True,
            "consumer_running": True,
            "qdrant_ready": True,
            "milvus_ready": True,
            "neo4j_ready": True,
            "object_storage_ready": True,
        },
        missions=[],
    )
    hb_ids = {item.agent_id for item in hbs}
    assert "AGENT-44-ARCHITECT" in hb_ids
    assert "AGENT-61-PODE-MGR" in hb_ids
    assert "AGENT-70-MAINFRAME" in hb_ids

    snap = build_agent_integrations_snapshot()
    assert snap["total_agents"] == 70
    assert snap["llm_model_counts"] == {
        "gemini-4-carbon": 13,
        "gemini-4-helium": 7,
        "gemini-4-hydrogen": 12,
        "gemini-4-neon": 38,
    }


def test_zero_idle_activation_for_simple_single_file_calculator() -> None:
    plan = plan_expanded_role_activations(
        prompt="Build a single-file Python calculator CLI that adds two numbers.",
        mission_type="BUILD_NEW",
        build_tier="prototype_mvp",
        complexity="low",
        feature_contract={"deliverables": ["calc.py"], "slices": [{"id": "s1"}]},
    )
    assert plan["is_simple_control"] is True
    assert plan["selected_roles"] == []
    briefs = asyncio.run(
        generate_prebuild_specialty_briefs(
            mission_id="m-calc",
            role_plan=plan,
            prompt="calculator",
            target_language="python",
            build_tier="prototype_mvp",
            use_llm=False,
        )
    )
    assert briefs == {}


def test_phase1_architect_and_independent_validator_stale_digest() -> None:
    plan = plan_expanded_role_activations(
        prompt="Build a multi-component TypeScript dashboard with plugin architecture.",
        mission_type="BUILD_NEW",
        build_tier="full_v1",
        complexity="high",
        feature_contract={
            "deliverables": ["a.ts", "b.ts", "c.ts"],
            "acceptance_criteria": [
                "Supports offline export of reports",
                "Security encryption protects stored tokens",
                "Includes billing invoice PDF generation",
            ],
        },
    )
    assert "AGENT-44-ARCHITECT" in plan["selected_roles"]
    assert "AGENT-60-VALIDATOR" in plan["selected_roles"]

    output_v1 = {
        "files": [
            {"path": "src/report.ts", "content": "export function exportOfflineReport() { return 'ok'; }"},
        ]
    }
    report_v1 = run_independent_requirement_validation(
        mission_id="m-val",
        generated_output=output_v1,
        feature_contract={
            "acceptance_criteria": [
                "Supports offline export of reports",
                "Includes billing invoice PDF generation",
            ]
        },
        runtime_qc_report={"passed": True},
    )
    assert report_v1["verdict"] == "WARN"
    assert any("billing invoice" in r.lower() for r in report_v1["unverified_mandatory"])

    output_v2 = {
        "files": [
            {
                "path": "src/report.ts",
                "content": "export function exportOfflineReport() { return 'ok'; }",
            },
            {
                "path": "src/billing.ts",
                "content": "export function generateBillingInvoicePdf() { return 'pdf'; }",
            },
        ]
    }
    assert compute_artifact_digest(output_v2) != report_v1["artifact_digest"]
    report_v2 = run_independent_requirement_validation(
        mission_id="m-val",
        generated_output=output_v2,
        feature_contract={
            "acceptance_criteria": [
                "Supports offline export of reports",
                "Includes billing invoice PDF generation",
            ]
        },
        runtime_qc_report={"passed": True},
        previous_validation=report_v1,
    )
    assert report_v2["stale_evidence_invalidated"] is True
    # Keyword matches and a global pass cannot attest to either feature.
    assert report_v2["verdict"] == "WARN"
    assert report_v2["verified_count"] == 0


def test_phase2_database_migration_and_platform_routing() -> None:
    plan = plan_expanded_role_activations(
        prompt=(
            "Port our legacy desktop app to cross-platform Windows, macOS, and Linux "
            "using PostgreSQL schema transactions."
        ),
        mission_type="PORT",
        build_tier="full_v1",
        complexity="high",
    )
    assert "AGENT-45-DATABASE" in plan["selected_roles"]
    assert "AGENT-46-MIGRATION" in plan["selected_roles"]
    assert "AGENT-48-PLATFORM" in plan["selected_roles"]


def test_phase3_postbuild_roles_and_reviewer_deduplication() -> None:
    plan = plan_expanded_role_activations(
        prompt=(
            "Enterprise ETL data migration with reconciliation, 60 fps latency budget, "
            "operator runbook, and SLO health probes."
        ),
        mission_type="BUILD_NEW",
        build_tier="enterprise_grade",
        complexity="high",
    )
    for role_id in (
        "AGENT-47-DATA-MIGRATION",
        "AGENT-49-PERFORMANCE",
        "AGENT-50-REVIEWER",
        "AGENT-51-DOCUMENTATION",
        "AGENT-55-SRE",
    ):
        assert role_id in plan["selected_roles"]

    reports = run_postbuild_verification_roles(
        mission_id="m-p3",
        role_plan=plan,
        generated_output={"files": [{"path": "app.py", "content": "print('ok')"}]},
        metadata={
            "pod_audit_verdicts": {
                "pod_a": {"findings": [{"description": "Missing docstring"}]}
            },
            "documentation_pack": {"generated_paths": ["docs/RUNBOOK.md"]},
        },
    )
    assert reports["AGENT-50-REVIEWER"]["deduplicated_against_pod_audit_count"] == 1
    assert reports["AGENT-51-DOCUMENTATION"]["status"] == "PASS"
    assert "AGENT-47-DATA-MIGRATION" in reports
    assert "AGENT-49-PERFORMANCE" in reports
    assert "AGENT-55-SRE" in reports


@pytest.mark.parametrize(
    ("dialect", "filename", "snippet"),
    [
        ("cobol", "PAYROLL.COB", "IDENTIFICATION DIVISION.\n01 AMT PIC 9(5) COMP-3."),
        ("fortran", "SOLVER.F90", "IMPLICIT NONE\nCOMMON /BLK/ X\nEQUIVALENCE (A, B)"),
        ("vb", "Module1.vb", "Attribute VB_Name = \"M1\"\nSub Main()\nCreateObject(\"ADODB.Connection\")\nEnd Sub"),
        ("pascal", "UNIT1.PAS", "unit Unit1; interface uses Vcl.Forms; TForm1 = class(TForm) end;"),
        ("rpg", "ORDPROC.RPGLE", "DCL-S total PACKED(9:2);\n*INLR = *ON;"),
        ("assembly", "BOOT.ASM", "LDA #$01\nADC #$02\nSTA $0200"),
        ("ada", "CTRL.ADB", "with Ada.Text_IO;\nprocedure Ctrl is task type Worker;"),
        ("mainframe", "NIGHT.JCL", "//JOB1 JOB ACCT\n//STEP1 EXEC PGM=IEFBR14\n//DD1 DD DSN=A.B,DISP=SHR\nEXEC CICS RETURN"),
    ],
)
def test_phase4_pod_e_detects_all_8_legacy_dialects_read_only(
    dialect: str, filename: str, snippet: str
) -> None:
    detected = detect_legacy_source_dialects(source_code=snippet, file_paths=[filename])
    assert dialect in detected
    report = run_pod_e_legacy_analysis(
        mission_id="m-legacy",
        dialects=detected,
        source_code=snippet,
        file_paths=[filename],
    )
    assert report["read_only"] is True
    assert report["original_executed"] is False
    assert POD_E_ANALYST_BY_DIALECT[dialect] in report["analysts_used"]
    assert report["traceability_audit"]["unexecuted_original_disclosed"] is True


def test_phase4_pod_e_strictly_bypasses_modern_c_to_rust() -> None:
    detected = detect_legacy_source_dialects(
        source_code="int gcd(int a, int b) { while (b) { int t = b; b = a % b; a = t; } return a; }",
        file_paths=["gcd.c"],
        prompt="Port gcd.c from C to Rust.",
    )
    assert detected == []
    plan = plan_expanded_role_activations(
        prompt="Port gcd.c from C to Rust.",
        mission_type="PORT",
        build_tier="prototype_mvp",
        source_code="int gcd(int a, int b) { return b ? gcd(b, a % b) : a; }",
        file_paths=["gcd.c"],
    )
    assert plan["pod_e_dialects"] == []
    assert "AGENT-61-PODE-MGR" not in plan["selected_roles"]
    assert "AGENT-68-ASSEMBLY" not in plan["selected_roles"]


@pytest.mark.parametrize(
    ("role_id", "pos_prompt", "neg_prompt"),
    [
        ("AGENT-52-ACCESSIBILITY", "Ensure WCAG AA keyboard navigation and ARIA labels.", "Build a CLI sorting script."),
        ("AGENT-53-LOCALIZATION", "Add i18n multi-locale translation bundles and RTL layout.", "Build a CLI sorting script."),
        ("AGENT-54-NETWORK", "Deploy air-gapped offline-first service with egress allowlist.", "Build a local calculator."),
        ("AGENT-56-PRIVACY", "Store GDPR PII user profiles with data retention and redaction.", "Compute prime numbers."),
        ("AGENT-57-GAME", "Build a turn-based tactical hex grid strategy game in Phaser.", "Build a REST tax API."),
        ("AGENT-58-MOBILE", "Build a React Native iOS and Android mobile app with touch targets.", "Build a bash log parser."),
        ("AGENT-59-INTEGRATION", "Integrate Stripe webhooks and RabbitMQ with idempotency keys.", "Build a static markdown blog."),
    ],
)
def test_phase5_specialty_positive_and_negative_routing(
    role_id: str, pos_prompt: str, neg_prompt: str
) -> None:
    pos_plan = plan_expanded_role_activations(prompt=pos_prompt, build_tier="full_v1")
    neg_plan = plan_expanded_role_activations(prompt=neg_prompt, build_tier="full_v1")
    assert role_id in pos_plan["selected_roles"]
    assert role_id not in neg_plan["selected_roles"]


def test_expanded_briefs_injected_into_stable_codegen_prompt_prefix() -> None:
    ctx = {
        "specialty_briefs": {
            "AGENT-44-ARCHITECT": {
                "directives": ["Define shared types in Wave 0 with disjoint file ownership."]
            }
        },
        "pod_e_analysis": {
            "dialects": ["cobol"],
            "unsupported_constructs": ["[cobol] COMP-3 packed decimal"],
        },
    }
    block = format_expanded_briefs_for_prompt(ctx)
    assert "AGENT-44-ARCHITECT" in block
    assert "Pod E Legacy Discovery (cobol" in block

    prompt = _build_codegen_prompt(
        mission_context=ctx,
        mission_contract={"contract_summary": "Port payroll"},
        logicnodes=[],
        target_language="rust",
        specialist_agent_id="AGENT-22-RUST",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    assert "Expanded Specialist Guidance" in prompt
    assert prompt.index("Expanded Specialist Guidance") < prompt.index("Required JSON keys")


def test_all_70_agents_have_full_8_part_persona_and_topic_parity() -> None:
    snap = build_agent_integrations_snapshot()
    assert snap["total_agents"] == 70
    instructions: set[str] = set()
    for rec in snap["agents"]:
        aid = rec["agent_id"]
        profile = rec["persona_profile"]
        assert profile["education_certifications"], f"{aid} missing education_certifications"
        assert profile["traits_skills"], f"{aid} missing traits_skills"
        assert profile["methods_procedures"], f"{aid} missing methods_procedures"
        assert profile["tools"], f"{aid} missing tools"
        assert profile["api_configuration"]["cached_content"], f"{aid} missing cached_content"
        assert profile["standards_alignment"], f"{aid} missing standards_alignment"
        assert profile["evidence_sources"], f"{aid} missing evidence_sources"
        mi = profile["master_instruction"]
        assert mi and "responsibilities with deterministic quality controls" not in mi, f"{aid} used generic fallback instruction"
        instructions.add(mi)

        bus = rec["protocol_bus"]
        assert bus["publish_topics"], f"{aid} missing publish_topics"
        assert bus["consume_topics"], f"{aid} missing consume_topics"
        primary = profile["protocol"]["primary_code"].lower()
        assert primary in rec["protocols"], f"{aid} primary protocol {primary} not in {rec['protocols']}"

        if rec["index"] >= 44:
            store_names = {s["name"] for s in rec["data_systems"]}
            assert {"redis", "postgresql", "qdrant", "milvus"}.issubset(store_names), f"{aid} missing Knowledge Lake stores"

    assert len(instructions) == 70


def test_4_tier_model_routing_across_gemini_openai_and_claude() -> None:
    from orchestrator.agent_integrations import (
        claude_tiered_model_for_agent,
        gemini_tiered_model_for_agent,
        openai_tiered_model_for_agent,
    )
    from orchestrator.llm_delegation import config as cfg

    # Verify T1/T2/T3/T4 spot assignments including Assembly upgrade & Helium roles.
    assert gemini_tiered_model_for_agent("AGENT-68-ASSEMBLY") == "gemini-4-carbon"
    assert gemini_tiered_model_for_agent("AGENT-48-PLATFORM") == "gemini-4-helium"
    assert gemini_tiered_model_for_agent("AGENT-52-ACCESSIBILITY") == "gemini-4-helium"
    assert gemini_tiered_model_for_agent("AGENT-53-LOCALIZATION") == "gemini-4-helium"
    assert gemini_tiered_model_for_agent("AGENT-58-MOBILE") == "gemini-4-helium"
    assert gemini_tiered_model_for_agent("AGENT-59-INTEGRATION") == "gemini-4-helium"
    assert gemini_tiered_model_for_agent("AGENT-65-VB") == "gemini-4-helium"
    assert gemini_tiered_model_for_agent("AGENT-66-PASCAL") == "gemini-4-helium"
    assert gemini_tiered_model_for_agent("AGENT-45-DATABASE") == "gemini-4-neon"
    assert gemini_tiered_model_for_agent("AGENT-51-DOCUMENTATION") == "gemini-4-hydrogen"

    assert openai_tiered_model_for_agent("AGENT-68-ASSEMBLY") == "gpt-6.3-astra"
    assert openai_tiered_model_for_agent("AGENT-48-PLATFORM") == "gpt-6.1-terra"
    assert openai_tiered_model_for_agent("AGENT-45-DATABASE") == "gpt-6.2-sol"
    assert openai_tiered_model_for_agent("AGENT-51-DOCUMENTATION") == "gpt-6-luna"

    assert claude_tiered_model_for_agent("AGENT-68-ASSEMBLY") == "claude-fable-5-2"
    assert claude_tiered_model_for_agent("AGENT-48-PLATFORM") == "claude-sonnet-5-5"
    assert claude_tiered_model_for_agent("AGENT-45-DATABASE") == "claude-opus-5-5"
    assert claude_tiered_model_for_agent("AGENT-51-DOCUMENTATION") == "claude-haiku-5-5"

    tok_oa = cfg.current_vault_secrets.set({"llm_provider": "openai", "llm_model": "openai-tiered"})
    try:
        oa_snap = build_agent_integrations_snapshot()
    finally:
        cfg.current_vault_secrets.reset(tok_oa)
    assert oa_snap["llm_model_counts"] == {
        "gpt-6-luna": 12,
        "gpt-6.1-terra": 7,
        "gpt-6.2-sol": 38,
        "gpt-6.3-astra": 13,
    }

    tok_cl = cfg.current_vault_secrets.set({"llm_provider": "anthropic", "llm_model": "claude-tiered"})
    try:
        cl_snap = build_agent_integrations_snapshot()
    finally:
        cfg.current_vault_secrets.reset(tok_cl)
    assert cl_snap["llm_model_counts"] == {
        "claude-fable-5-2": 13,
        "claude-haiku-5-5": 12,
        "claude-opus-5-5": 38,
        "claude-sonnet-5-5": 7,
    }


@pytest.mark.parametrize(
    ("sender", "method", "corr_suffix", "expected_kind"),
    [
        ("AGENT-60-VALIDATOR", "requirement_validation", "-requirement-validation", "requirement_validation"),
        ("AGENT-50-REVIEWER", "code_review", "-code-review", "code_review"),
        ("AGENT-62-PODE-AUDIT", "pod_e_traceability", "-pod-e-traceability", "pod_e_traceability"),
    ],
)
def test_support_delta_verdicts_isolated_from_edcp_pod_audit_gate(
    monkeypatch,
    sender: str,
    method: str,
    corr_suffix: str,
    expected_kind: str,
) -> None:
    from types import SimpleNamespace

    from orchestrator import main as main_mod
    from orchestrator import storage as storage_mod

    fake_settings = SimpleNamespace(event_driven_control_plane_enabled=True)
    monkeypatch.setattr(main_mod.app, "state", SimpleNamespace(settings=fake_settings))
    saved_meta: dict[str, object] = {
        main_mod.DELTA_AUDIT_GATE_KEY: {"audit_result": "pass", "passed": True}
    }
    fake_mission = SimpleNamespace(mission_id="mission-iso", metadata=saved_meta)

    monkeypatch.setattr(storage_mod, "fetch_mission", lambda _s, _mid: fake_mission)

    def _update(_s: object, _mid: str, meta: dict[str, object]) -> object:
        saved_meta.clear()
        saved_meta.update(meta)
        return fake_mission

    def _merge(_s: object, _mid: str, updates: dict[str, object]) -> object:
        saved_meta.update(updates)
        return fake_mission

    monkeypatch.setattr(storage_mod, "update_mission_metadata", _update)
    monkeypatch.setattr(storage_mod, "merge_mission_metadata_fields", _merge)
    asyncio.run(
        main_mod._handle_delta_audit_verdict(
            {
                "sender": sender,
                "correlation_id": f"delta-mission-iso{corr_suffix}",
                "payload": {
                    "content": {
                        "audit_result": "fail",
                        "verification_method": method,
                        "tolerance_score": 0.2,
                        "findings": {"mission_id": "mission-iso"},
                    }
                },
            }
        )
    )
    assert saved_meta[main_mod.DELTA_AUDIT_GATE_KEY]["passed"] is True  # type: ignore[index]
    assert saved_meta["support_delta_verdicts"][expected_kind]["passed"] is False  # type: ignore[index]


@pytest.mark.parametrize(
    ("dialect", "fixture_name"),
    [
        ("cobol", "payroll.cob"),
        ("fortran", "solver.f90"),
        ("vb", "billing.vb"),
        ("pascal", "ledger.pas"),
        ("rpg", "orders.rpgle"),
        ("assembly", "checksum.asm"),
        ("ada", "controller.adb"),
        ("mainframe", "nightly.jcl"),
    ],
)
def test_pod_e_real_legacy_fixture_corpus(dialect: str, fixture_name: str) -> None:
    from pathlib import Path

    fixture_path = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "pod_e_legacy" / fixture_name
    assert fixture_path.exists(), f"Missing fixture {fixture_path}"
    content = fixture_path.read_text(encoding="utf-8")
    detected = detect_legacy_source_dialects(source_code=content, file_paths=[fixture_name])
    assert dialect in detected
    report = run_pod_e_legacy_analysis(
        mission_id=f"m-fix-{dialect}",
        dialects=detected,
        source_code=content,
        file_paths=[fixture_name],
    )
    assert report["read_only"] is True
    assert report["original_executed"] is False
    assert report["unsupported_constructs"], f"Expected flagged unsupported constructs for {fixture_name}"


def test_postbuild_static_analyzers_detect_concrete_defects() -> None:
    role_plan = {
        "selected_roles": [
            "AGENT-47-DATA-MIGRATION",
            "AGENT-49-PERFORMANCE",
            "AGENT-50-REVIEWER",
            "AGENT-52-ACCESSIBILITY",
            "AGENT-55-SRE",
            "AGENT-56-PRIVACY",
        ]
    }
    output = {
        "files": [
            {"path": "src/service.py", "content": "def handle(password):\n    # TODO fix\n    print(password)\n"},
            {"path": "src/view.html", "content": "<img src='hero.png'><div onClick='go()'>Go</div>"},
        ]
    }
    reports = run_postbuild_verification_roles(
        mission_id="m-static",
        role_plan=role_plan,
        generated_output=output,
        metadata={},
    )
    assert reports["AGENT-50-REVIEWER"]["status"] == "WARN"
    assert any("TODO" in f["description"] for f in reports["AGENT-50-REVIEWER"]["findings"])
    assert reports["AGENT-52-ACCESSIBILITY"]["status"] == "WARN"
    assert any("alt" in f["description"] for f in reports["AGENT-52-ACCESSIBILITY"]["findings"])
    assert reports["AGENT-56-PRIVACY"]["status"] == "WARN"
    assert reports["AGENT-55-SRE"]["status"] == "ADVISORY"
    assert "health_probes" in reports["AGENT-55-SRE"]["missing_signals"]
    assert reports["AGENT-47-DATA-MIGRATION"]["status"] == "ADVISORY"
    assert reports["AGENT-49-PERFORMANCE"]["status"] == "ADVISORY"


def test_pod_worker_condensed_heartbeat_ids_cover_all_27_pod_agents() -> None:
    import importlib.util
    from pathlib import Path

    pod_main_path = Path(__file__).resolve().parents[3] / "services" / "pod-worker" / "pod_worker" / "main.py"
    text = pod_main_path.read_text(encoding="utf-8")
    assert "CONDENSED_POD_AGENT_IDS" in text
    assert "_condensed_pod_agent_ids" in text
    assert importlib.util.find_spec("orchestrator.agent_registry") is not None
    expected_pod_agents = {
        a.agent_id for a in AGENT_REGISTRY if a.category in {"pod_manager", "pod_audit", "specialist"}
    }
    assert len(expected_pod_agents) == 27
    for aid in expected_pod_agents:
        assert f'"{aid}"' in text


def test_postbuild_roles_report_not_executed_on_empty_input() -> None:
    role_plan = {
        "selected_roles": [
            "AGENT-50-REVIEWER",
            "AGENT-52-ACCESSIBILITY",
            "AGENT-56-PRIVACY",
            "AGENT-60-VALIDATOR",
        ]
    }
    reports = run_postbuild_verification_roles(
        mission_id="m-empty",
        role_plan=role_plan,
        generated_output={},
        metadata={},
    )
    for role_id in (
        "AGENT-50-REVIEWER",
        "AGENT-52-ACCESSIBILITY",
        "AGENT-56-PRIVACY",
    ):
        assert reports[role_id]["status"] == "NOT_EXECUTED"
    assert reports["AGENT-60-VALIDATOR"]["verdict"] == "NOT_EXECUTED"


def test_legacy_analyst_helpers_and_agent_routes_edge_cases() -> None:
    from orchestrator import agent_integrations, agent_personas
    from orchestrator.agent_registry import AgentDefinition

    synthetic_legacy = AgentDefinition(
        index=99,
        agent_id="AGENT-99-TEST",
        short_code="CUSTOM_LEGACY",
        name="Custom Legacy",
        tier="T2",
        pod="pod-e",
        role="Analyze legacy code",
        category="legacy_analyst",
        specialties=("legacy",),
    )
    assert agent_personas._default_primary_protocol(synthetic_legacy) == "beta"
    assert "READ-ONLY legacy source discovery" in agent_personas._master_instruction(
        synthetic_legacy,
        protocols=["beta"],
        llm_recommendation={"provider": "gemini", "model": "gemini-4-neon"},
    )
    assert agent_integrations._protocols_for_agent(synthetic_legacy) == [
        "beta",
        "delta",
        "sigma",
        "rho",
    ]

    from orchestrator.llm_delegation.config import current_vault_secrets

    pm_agent = next(a for a in AGENT_REGISTRY if a.agent_id == "AGENT-01-PM")
    token = current_vault_secrets.set(
        {"agent_routes": {"agent-01-pm": {"provider": "gemini", "model": "gemini-4-carbon"}}}
    )
    try:
        dict_route = agent_integrations._llm_recommendation_for_agent(pm_agent)
    finally:
        current_vault_secrets.reset(token)
    assert dict_route["provider"] == "gemini"
    assert dict_route["model"] == "gemini-4-carbon"

    token = current_vault_secrets.set({"agent_routes_json": "{not-valid-json"})
    try:
        bad_json_route = agent_integrations._llm_recommendation_for_agent(pm_agent)
    finally:
        current_vault_secrets.reset(token)
    assert bad_json_route["provider"]


