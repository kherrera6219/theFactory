"""Unit tests for build tiers, standards research, security engineering, docs pack, and wave parallelism."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services.orchestrator.orchestrator import (
    build_tiers,
    documentation_pack,
    security_engineering,
    sliced_execution,
    standards_research,
)
from services.orchestrator.orchestrator.llm_delegation import prompts as llm_prompts
from services.orchestrator.orchestrator.llm_delegation import providers as llm_providers
from services.orchestrator.orchestrator.mission_flow_v2 import phases_runtime


def test_build_tiers_detection_and_contract_attachment() -> None:
    assert build_tiers.detect_explicit_build_tier("Build a quick prototype demo") == "prototype_mvp"
    assert build_tiers.detect_explicit_build_tier("Build an enterprise-grade HIPAA billing portal") == "enterprise_grade"
    assert build_tiers.detect_explicit_build_tier("Build a full working v1 inventory app") == "full_v1"
    assert build_tiers.detect_explicit_build_tier("Build a task tracker", depth_mode="REGULATED") == "enterprise_grade"
    assert build_tiers.detect_explicit_build_tier("Build a task tracker", depth_mode="STANDARD") is None

    # Concrete ready contract without clarifying questions keeps intake_status="ready"
    ready_contract = {"title": "Todo App", "intake_status": "ready", "clarifying_questions_structured": []}
    out_ready = build_tiers.attach_build_tier_to_feature_contract(
        ready_contract,
        prompt="Build a todo app",
        depth_mode="STANDARD",
        mission_type="BUILD_NEW",
    )
    assert out_ready["build_tier"] == "full_v1"
    assert out_ready["recommended_depth_mode"] == "PRODUCTION"
    assert out_ready["intake_status"] == "ready"
    assert out_ready["clarifying_questions_structured"] == []

    # Clarifying contract without explicit tier gets structured build_tier question prepended
    clarifying = {
        "title": "Billing App",
        "intake_status": "needs_clarification",
        "clarifying_questions": ["Which DB?"],
        "clarifying_questions_structured": [{"id": "q1", "question": "Which DB?", "options": ["Postgres"]}],
    }
    out_clarify = build_tiers.attach_build_tier_to_feature_contract(
        clarifying,
        prompt="Build a billing app",
        depth_mode="STANDARD",
        mission_type="BUILD_NEW",
    )
    assert out_clarify["clarifying_questions_structured"][0]["id"] == "build_tier"
    assert len(out_clarify["clarifying_questions_structured"][0]["options"]) == 3

    # finalize_plan never prepends build_tier question
    fin = {"title": "Billing App", "intake_status": "needs_clarification", "clarifying_questions_structured": []}
    out_fin = build_tiers.attach_build_tier_to_feature_contract(
        fin,
        prompt="Build a billing app",
        depth_mode="STANDARD",
        mission_type="BUILD_NEW",
        user_intent="finalize_plan",
    )
    assert out_fin["clarifying_questions_structured"] == []


@pytest.mark.asyncio
async def test_standards_research_scope_catalog_llm_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scope = standards_research.detect_standards_scope(
        prompt="Build a healthcare patient portal REST API with login and Stripe payments",
        target_language="python",
        build_tier="enterprise_grade",
    )
    assert scope["needs_standards_research"] is True
    assert {"healthcare", "rest_api", "auth_identity", "payments_fintech", "enterprise_ops"} <= set(scope["domains"])

    # MVP pure CLI skips standards research
    mvp_cli = standards_research.detect_standards_scope(
        prompt="Build a quick prototype CLI formatter",
        target_language="python",
        build_tier="prototype_mvp",
    )
    assert mvp_cli["needs_standards_research"] is False

    # Fallback catalog works offline
    monkeypatch.setattr(
        llm_providers,
        "_call_with_agent_system",
        AsyncMock(side_effect=RuntimeError("offline")),
    )
    fb = await standards_research.generate_standards_dossier(
        mission_id="m-std-1",
        prompt="Build a healthcare patient portal REST API with login and Stripe payments",
        target_language="python",
        build_tier="enterprise_grade",
    )
    assert fb["source"] == "catalog"
    assert fb["agent_id"] == "AGENT-06-IS"
    std_ids = {s["id"] for s in fb["standards"]}
    assert {"HIPAA-TECH", "PCI-DSS-4", "NIST-800-63B", "OPENAPI-3.1", "TWELVE-FACTOR-OPS"} <= std_ids

    # Mocked AGENT-06-IS LLM enrichment
    monkeypatch.setattr(
        llm_providers,
        "_call_with_agent_system",
        AsyncMock(
            return_value=(
                {
                    "summary": "Tailored healthcare + payments controls.",
                    "standards": [{"id": "HIPAA-TECH", "name": "HIPAA", "domain": "healthcare", "controls": ["AES-256-GCM"]}],
                    "mandatory_controls": ["Encrypt ePHI with AES-256-GCM"],
                },
                "gemini",
                "gemini-4-hydrogen",
                "primary",
            )
        ),
    )
    enriched = await standards_research.generate_standards_dossier(
        mission_id="m-std-2",
        prompt="Healthcare portal",
        target_language="python",
        build_tier="enterprise_grade",
    )
    assert enriched["source"] == "llm"
    assert "AGENT-06-IS" in standards_research.format_standards_dossier_for_prompt(enriched)


def test_static_security_crypto_audit_detects_vulns_and_passes_clean_code() -> None:
    vuln_bundle = {
        "files": [
            {
                "path": "src/auth.py",
                "content": (
                    "import hashlib, subprocess, requests\n"
                    "JWT_SECRET = 'super-hardcoded-secret-123456'\n"
                    "def hash_password(p): return hashlib.md5(p.encode()).hexdigest()\n"
                    "def call_api(u): return requests.get(u, verify=False)\n"
                    "def find_user(cur, name): cur.execute(f'SELECT * FROM users WHERE name={name}')\n"
                    "def cipher(): return 'aes-256-ecb'\n"
                    "def run(cmd): subprocess.run(cmd, shell=True)\n"
                ),
            },
            {
                "path": "src/tokens.js",
                "content": (
                    "const token = String(Math.random());\n"
                    "el.innerHTML = userInput;\n"
                ),
            },
            {
                "path": "tests/test_fixture.py",
                "content": "KEY = '-----BEGIN RSA PRIVATE KEY-----'\n",
            },
        ]
    }
    res = security_engineering.static_security_crypto_audit(vuln_bundle)
    rules = {f["rule"] for f in res["findings"]}
    assert res["passed"] is False
    assert {
        "CRYPTO-PRIVATE-KEY",
        "SECRET-HARDCODED-LIVE",
        "TLS-VERIFY-DISABLED",
        "CRYPTO-ECB-MODE",
        "CRYPTO-WEAK-PASSWORD-HASH",
        "CRYPTO-INSECURE-RANDOM",
        "INJ-SQL-CONCAT",
        "INJ-SHELL-EXEC",
        "XSS-UNSAFE-HTML",
    } <= rules

    clean_bundle = {
        "files": [
            {
                "path": "src/auth.py",
                "content": (
                    "import os, secrets\n"
                    "from argon2 import PasswordHasher\n"
                    "ph = PasswordHasher()\n"
                    "def get_key():\n"
                    "    key = os.environ['APP_ENC_KEY']\n"
                    "    return key\n"
                    "def new_token():\n"
                    "    return secrets.token_urlsafe(32)\n"
                    "def find_user(cur, name):\n"
                    "    return cur.execute('SELECT * FROM users WHERE name = %s', (name,))\n"
                ),
            }
        ]
    }
    clean = security_engineering.static_security_crypto_audit(clean_bundle)
    assert clean["passed"] is True
    assert clean["high_critical_count"] == 0


def test_prompts_include_standards_security_and_repair_feedback() -> None:
    ctx = {
        "prompt": "Build an auth API",
        "standards_dossier": {
            "build_tier": "enterprise_grade",
            "standards": [{"id": "NIST-800-63B", "name": "NIST Auth"}],
            "mandatory_controls": ["Use Argon2id"],
        },
        "security_architecture_spec": {
            "cryptography_and_hashing": "Use AES-256-GCM and Argon2id.",
        },
        "security_qc_feedback": {
            "verdict": "FAIL",
            "high_critical_count": 1,
            "findings": [
                {
                    "severity": "HIGH",
                    "rule": "CRYPTO-WEAK-PASSWORD-HASH",
                    "file": "src/auth.py",
                    "message": "MD5 password hash",
                    "remediation": "Switch to Argon2id",
                }
            ],
        },
    }
    prompt = llm_prompts._build_codegen_prompt(
        mission_context=ctx,
        mission_contract={"contract_summary": "Auth API", "acceptance_criteria": ["Secure"]},
        logicnodes=[],
        target_language="python",
        specialist_agent_id="AGENT-14-PYTHON",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    assert "AGENT-06-IS" in prompt
    assert "NIST-800-63B" in prompt
    assert "AGENT-05-SECURITY" in prompt
    assert "AES-256-GCM" in prompt
    assert "Security & Cryptography Bug Repair Pass" in prompt
    assert "Switch to Argon2id" in prompt


@pytest.mark.asyncio
async def test_security_qc_repair_success_rollback_and_enterprise_blocking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def make_mission(mid: str) -> SimpleNamespace:
        return SimpleNamespace(
            mission_id=mid,
            prompt="Build auth API",
            requested_target_language="python",
            metadata={},
        )

    settings = SimpleNamespace(
        security_engineering_enabled=True,
        security_qc_enforcement_enabled=False,
    )
    monkeypatch.setattr(
        phases_runtime._pkg().storage,
        "update_mission_metadata",
        lambda _s, _mid, meta: SimpleNamespace(
            mission_id=_mid,
            requested_target_language="python",
            metadata=dict(meta),
        ),
    )
    monkeypatch.setattr(
        phases_runtime,
        "_ensure_verified_build_artifact",
        AsyncMock(side_effect=lambda **kw: kw["mission"]),
    )

    fail_report = {
        "verdict": "FAIL",
        "passed": False,
        "needs_security_repair": True,
        "high_critical_count": 1,
        "findings": [{"severity": "HIGH", "rule": "CRYPTO-WEAK-PASSWORD-HASH", "file": "auth.py"}],
        "remediation_actions": ["Use Argon2id"],
        "source": "static",
    }
    pass_report = {
        "verdict": "PASS",
        "passed": True,
        "needs_security_repair": False,
        "high_critical_count": 0,
        "findings": [],
        "remediation_actions": [],
        "source": "static",
    }

    # Case 1: Repair succeeds and passes functional QC
    monkeypatch.setattr(
        security_engineering,
        "run_security_qc_audit",
        AsyncMock(side_effect=[fail_report, pass_report]),
    )
    monkeypatch.setattr(
        phases_runtime._pkg(),
        "generate_code_from_contract",
        AsyncMock(return_value={"generated_code": "## FILE auth.py\n# Argon2id\n"}),
    )
    monkeypatch.setattr(
        phases_runtime,
        "run_runtime_qc",
        AsyncMock(return_value={"verdict": "PASS"}),
    )
    orig = {"generated_code": "## FILE auth.py\n# md5\n", "files": [{"path": "auth.py", "content": "# md5"}]}
    meta1 = {"build_tier": "full_v1", "generated_output": dict(orig)}
    upd1, blk1 = await phases_runtime._maybe_run_security_qc_and_repair(
        app=SimpleNamespace(),
        settings=settings,
        mission=make_mission("m-sec-ok"),
        metadata=meta1,
        generated_output=dict(orig),
        manifest={},
        target_language="python",
    )
    assert blk1 is False
    assert upd1.metadata["security_qc_repair_rolled_back"] is False
    assert upd1.metadata["security_qc_report"]["verdict"] == "PASS"

    # Case 2: Functional QC regresses -> rollback; enterprise_grade blocks on FAIL
    monkeypatch.setattr(
        security_engineering,
        "run_security_qc_audit",
        AsyncMock(return_value=fail_report),
    )
    monkeypatch.setattr(
        phases_runtime,
        "run_runtime_qc",
        AsyncMock(return_value={"verdict": "FAIL"}),
    )
    meta2 = {"build_tier": "enterprise_grade", "generated_output": dict(orig)}
    upd2, blk2 = await phases_runtime._maybe_run_security_qc_and_repair(
        app=SimpleNamespace(),
        settings=settings,
        mission=make_mission("m-sec-block"),
        metadata=meta2,
        generated_output=dict(orig),
        manifest={},
        target_language="python",
    )
    assert upd2.metadata["security_qc_repair_rolled_back"] is True
    assert upd2.metadata["generated_output"]["generated_code"] == orig["generated_code"]
    assert blk2 is True


def test_documentation_pack_tiers_and_non_overwrite() -> None:
    output = {
        "language": "python",
        "usage_example": "python main.py",
        "files": [
            {"path": "main.py", "content": "print('hi')"},
            {"path": "README.md", "content": "# Custom Specialist README\n"},
        ],
    }
    meta = {
        "feature_contract": {"title": "Ledger API", "summary": "REST API for ledger"},
        "standards_dossier": {"standards": [{"id": "OPENAPI-3.1", "name": "OpenAPI", "controls": ["Schema"]}]},
        "security_architecture_spec": {"threat_model_summary": "OWASP API Top 10"},
        "security_qc_report": {"verdict": "PASS", "high_critical_count": 0, "static_summary": "Clean"},
        "compliance_assessment": {"compliance_status": "compliant", "passed": True},
    }

    mvp = documentation_pack.generate_documentation_pack(
        mission_id="m-doc-1", metadata=meta, generated_output=output, build_tier="prototype_mvp"
    )
    assert "README.md" in mvp["skipped_existing_paths"]
    assert mvp["generated_paths"] == []

    v1 = documentation_pack.generate_documentation_pack(
        mission_id="m-doc-2", metadata=meta, generated_output=output, build_tier="full_v1"
    )
    assert {"docs/ARCHITECTURE.md", "docs/API.md", "docs/SECURITY.md"} <= set(v1["generated_paths"])
    assert "main.py" in v1["files"]["docs/ARCHITECTURE.md"]

    ent = documentation_pack.generate_documentation_pack(
        mission_id="m-doc-3", metadata=meta, generated_output=output, build_tier="enterprise_grade"
    )
    assert {
        "docs/ARCHITECTURE.md",
        "docs/API.md",
        "docs/SECURITY.md",
        "docs/STANDARDS_COMPLIANCE.md",
        "docs/RUNBOOK.md",
    } <= set(ent["generated_paths"])
    assert "OPENAPI-3.1" in ent["files"]["docs/STANDARDS_COMPLIANCE.md"]


@pytest.mark.asyncio
async def test_group_slices_into_waves_and_parallel_execution(tmp_path) -> None:
    ordered = [
        {"id": "s0", "files": ["src/types.ts"], "depends_on": []},
        {"id": "s1", "files": ["src/engine.ts"], "depends_on": ["s0"]},
        {"id": "s2", "files": ["src/renderer.ts"], "depends_on": ["s0"]},
        {"id": "s3", "files": ["src/renderer.ts", "src/hud.ts"], "depends_on": ["s0"]},
        {"id": "s4", "files": ["src/main.ts"], "depends_on": ["s1", "s2", "s3"]},
    ]
    waves = sliced_execution.group_slices_into_waves(ordered)
    assert [[s["id"] for s in w] for w in waves] == [
        ["s0"],
        ["s1", "s2"],  # disjoint files -> run in parallel!
        ["s3"],        # overlaps renderer.ts with s2 -> serialized to next wave!
        ["s4"],        # depends on s1, s2, s3
    ]

    in_flight = 0
    peak_concurrency = 0
    commit_order: list[str] = []

    class FakeWS:
        workspace_dir = tmp_path
        workspace_id = "ws-wave-1"
        base_commit = "sha-0"

        def current_head(self):
            return self.base_commit


        def list_files(self):
            return []

        def write_files(self, files, message=""):
            commit_order.append(next(iter(files.keys())))
            return f"sha-{len(commit_order)}"

        def _write_git_exclude(self, _d):
            return None

        def diff(self):
            return ""

    async def fake_codegen(*, slice_spec, context_pack, ws, metadata):
        nonlocal in_flight, peak_concurrency
        in_flight += 1
        peak_concurrency = max(peak_concurrency, in_flight)
        try:
            await asyncio.sleep(0.05)
            path = slice_spec["files"][0]
            return {"files": {path: f"// {slice_spec['id']}\n"}, "cost_usd": 0.01}
        finally:
            in_flight -= 1

    meta = {"mission_charter": {"slices": ordered}, "slices_completed": []}
    outcome = await sliced_execution.execute_mission_slices(
        mission_id="m-wave-1",
        metadata=meta,
        ws=FakeWS(),
        codegen_fn=fake_codegen,
        agent_id="AGENT-15-JAVASCRIPT",
        max_parallel_workers=3,
    )
    assert outcome["sliced"] is True
    assert len(outcome["slices_completed"]) == 5
    assert peak_concurrency >= 2
    assert commit_order[0] == "src/types.ts"
    assert commit_order[-1] == "src/main.ts"
    event_types = [e["event_type"] for e in meta["chain_events"]]
    assert "MISSION_SLICE_WAVE_STARTED" in event_types
    assert "MISSION_SLICE_WAVE_COMPLETE" in event_types
    assert meta["slice_wave_progress"]["status"] == "completed"
