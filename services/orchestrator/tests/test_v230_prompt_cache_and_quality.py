"""Unit tests for v2.3.0 prompt caching, live-bundle defect fixes, 12-model catalog, and audit escalation."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from orchestrator import (
    agent_integrations,
    deploy_exporter,
    llm_cost_ledger,
    milvus_store,
    sow_estimator,
    workspace,
)
from orchestrator.llm_delegation import capabilities, generators_artifacts, prompts


def test_cache_aware_cost_gemini_openai_anthropic() -> None:
    # Gemini: input_tokens includes cachedContentTokenCount; 95% discount on cached reads
    gem = llm_cost_ledger.estimate_cost_with_cache_breakdown(
        "gemini", "gemini-4-neon", 100_000, 10_000, cached_input_tokens=80_000
    )
    assert gem["pricing_known"] is True
    # Uncached: 100k * 0.003 + 10k * 0.015 = 0.30 + 0.15 = 0.45
    assert gem["uncached_cost_usd"] == pytest.approx(0.45, abs=1e-6)
    # Cached: 20k * 0.003 + 80k * 0.003 * 0.05 + 10k * 0.015 = 0.06 + 0.012 + 0.15 = 0.222
    assert gem["cost_usd"] == pytest.approx(0.222, abs=1e-6)
    assert gem["cache_savings_usd"] == pytest.approx(0.228, abs=1e-6)

    # OpenAI: input_tokens includes cached_tokens; 50% discount on cached reads
    oai = llm_cost_ledger.estimate_cost_with_cache_breakdown(
        "openai", "gpt-6.2-sol", 100_000, 10_000, cached_input_tokens=60_000
    )
    assert oai["pricing_known"] is True
    assert oai["uncached_cost_usd"] == pytest.approx(0.65, abs=1e-6)
    assert oai["cost_usd"] == pytest.approx(0.50, abs=1e-6)
    assert oai["cache_savings_usd"] == pytest.approx(0.15, abs=1e-6)

    # Anthropic: input_tokens is uncached base; reads=0.10x, writes=1.25x
    ant = llm_cost_ledger.estimate_cost_with_cache_breakdown(
        "anthropic",
        "claude-opus-5-5",
        10_000,
        5_000,
        cached_input_tokens=80_000,
        cache_write_tokens=10_000,
    )
    assert ant["pricing_known"] is True
    # Uncached baseline: 100k * 0.010 + 5k * 0.050 = 1.00 + 0.25 = 1.25
    assert ant["uncached_cost_usd"] == pytest.approx(1.25, abs=1e-6)
    # Actual: (10k + 8k + 12.5k) * 0.001? -> 10*0.010 + 80*0.001 + 10*0.0125 + 5*0.050 = 0.10 + 0.08 + 0.125 + 0.25 = 0.555
    assert ant["cost_usd"] == pytest.approx(0.555, abs=1e-6)
    assert ant["cache_savings_usd"] == pytest.approx(0.695, abs=1e-6)


def test_cost_efficiency_report_flags_low_cache_hit() -> None:
    report = llm_cost_ledger.build_cost_efficiency_report(
        mission_id="m-cache",
        usage_summary={
            "estimated_cost_usd": 1.2,
            "total_tokens": 120_000,
            "total_input_tokens": 100_000,
            "total_cached_input_tokens": 5_000,
            "cache_hit_pct": 5.0,
            "estimated_cache_savings_usd": 0.014,
            "call_count": 12,
            "by_agent": [],
        },
        cap_usd=5.0,
    )
    assert report["cache_hit_pct"] == 5.0
    assert any("cache hit rate" in rec.lower() for rec in report["recommendations"])


def test_codegen_prompt_keeps_stable_prefix_before_dynamic_slice() -> None:
    base_contract = {
        "contract_summary": "Build a tactical hex strategy game.",
        "acceptance_criteria": ["Unit tests pass", "Playable UI renders"],
        "functional_requirements": ["Deterministic combat resolver"],
    }
    p1 = prompts._build_codegen_prompt(
        mission_context={
            "mission_id": "m-prefix",
            "active_slice": {"id": "slice-1", "title": "Core", "files": ["src/core.ts"]},
        },
        mission_contract=base_contract,
        logicnodes=[],
        target_language="typescript",
        specialist_agent_id="AGENT-15-JAVASCRIPT",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    p2 = prompts._build_codegen_prompt(
        mission_context={
            "mission_id": "m-prefix",
            "active_slice": {"id": "slice-2", "title": "UI", "files": ["src/ui.ts"]},
        },
        mission_contract=base_contract,
        logicnodes=[],
        target_language="typescript",
        specialist_agent_id="AGENT-15-JAVASCRIPT",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    # Stable mission prefix (through Required JSON keys) must match byte-for-byte across slices.
    marker = "Required JSON keys:"
    assert marker in p1 and marker in p2
    assert p1.split(marker)[0] == p2.split(marker)[0]
    assert "THIS REPLY COVERS ONE SLICE" in p1.split(marker)[1]
    assert "THIS REPLY COVERS ONE SLICE" in p2.split(marker)[1]


def test_security_audit_code_assembly_exceeds_4000_chars() -> None:
    big_file = "export const data = '" + ("A" * 12_000) + "';\n"
    code, truncated, total_chars = generators_artifacts._assemble_security_audit_code(
        {
            "files": [
                {"path": "tests/app.test.ts", "content": "test('x', () => {});"},
                {"path": "src/app.ts", "content": big_file},
                {"path": "package.json", "content": '{"name":"demo"}'},
            ]
        }
    )
    assert truncated is False
    assert total_chars > 12_000
    assert code.index("## FILE package.json") < code.index("## FILE src/app.ts") < code.index("## FILE tests/app.test.ts")


def test_deploy_scaffold_generates_vite_dockerfile_for_ts_app() -> None:
    scaffold = deploy_exporter.generate_deploy_scaffold(
        mission_id="m-vite",
        language="typescript",
        generated_output={
            "filename": "src_main.ts",
            "files": [
                {
                    "path": "package.json",
                    "content": json.dumps(
                        {
                            "name": "demo-vite",
                            "scripts": {"build": "tsc --noEmit && vite build", "preview": "vite preview"},
                            "devDependencies": {"vite": "^5.4.10"},
                        }
                    ),
                },
                {"path": "index.html", "content": "<!doctype html><html></html>"},
                {"path": "src/main.ts", "content": "console.log('hi');"},
            ],
        },
    )
    dockerfile = scaffold["files"]["Dockerfile"]
    assert "RUN npm run build" in dockerfile
    assert "EXPOSE 4173" in dockerfile
    assert 'CMD ["npm", "run", "preview"' in dockerfile
    assert "src_main.ts" not in dockerfile


def test_workspace_skips_synthetic_generated_placeholder_when_real_files_exist(tmp_path: Path) -> None:
    assert workspace._is_synthetic_generated_placeholder("generated.typescript") is True
    assert workspace._is_synthetic_generated_placeholder("generated.python") is True
    # GAP-01: real source/config extensions must NEVER be treated as synthetic placeholders.
    assert workspace._is_synthetic_generated_placeholder("generated.py") is False
    assert workspace._is_synthetic_generated_placeholder("generated.go") is False
    assert workspace._is_synthetic_generated_placeholder("generated.ts") is False
    assert workspace._is_synthetic_generated_placeholder("src/generated.ts") is False
    assert workspace._is_synthetic_generated_placeholder("src/main.ts") is False

    class _Settings:
        workspace_root = str(tmp_path)

    meta: dict[str, Any] = {}
    ws = workspace.sync_generated_output_to_workspace(
        "m-placeholder",
        meta,
        {
            "files": [
                {"path": "generated.typescript", "content": "stray fallback"},
                {"path": "src/main.ts", "content": "export const ok = true;\n"},
                {"path": "index.html", "content": "<html></html>\n"},
            ]
        },
        settings=_Settings(),
    )
    assert ws is not None
    paths = {entry["path"] for entry in ws.list_files()}
    assert "src/main.ts" in paths
    assert "index.html" in paths
    assert "generated.typescript" not in paths


def test_milvus_compact_content_stays_under_limit() -> None:
    oversized = {
        "language": "typescript",
        "category": "assignment",
        "kind": "pod_assignment",
        "combined_text": "x" * 150_000,
    }
    compacted = milvus_store._compact_milvus_content(oversized)
    assert len(compacted.encode("utf-8")) <= milvus_store._MILVUS_MAX_CONTENT_BYTES
    parsed = json.loads(compacted)
    assert parsed["_milvus_truncated"] is True
    assert parsed["language"] == "typescript"


def test_pod_audit_auto_escalates_economy_to_flagship_on_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    async def fake_call(*, recommendation: dict[str, Any], prompt: str, call_context: str, agent_id: str, **_: Any):
        calls.append({"model": recommendation.get("model"), "ctx": call_context})
        if len(calls) == 1:
            return (
                {"verdict": "FAIL", "quality_score": 0.55, "findings": [{"id": "F1", "severity": "high", "description": "Missing contract check"}], "summary": "Initial fail"},
                "gemini",
                "gemini-4-hydrogen",
                "primary",
            )
        return (
            {"verdict": "WARN", "quality_score": 0.78, "findings": [{"id": "F1", "severity": "warn", "description": "Minor edge case"}], "summary": "Escalated review"},
            "gemini",
            "gemini-4-carbon",
            "primary",
        )

    monkeypatch.setattr(generators_artifacts, "_call_with_agent_system", fake_call)
    monkeypatch.setattr(
        generators_artifacts._pkg(),
        "_agent_recommendation",
        lambda _aid: {"provider": "gemini", "model": "gemini-4-hydrogen"},
    )

    verdict = asyncio.run(
        generators_artifacts.generate_pod_audit_verdict(
            mission_id="m-esc",
            pod_name="podA",
            mission_context={"requested_target_language": "typescript"},
            pod_group_standard={"canonical_logicnodes": [{"domain": "core", "concept": "calc", "intent": "compute total"}]},
            generated_output={"language": "typescript", "generated_code": "export const x = 1;"},
        )
    )
    assert len(calls) == 2
    assert calls[0]["model"] == "gemini-4-hydrogen"
    assert calls[1]["model"] == "gemini-4-carbon"
    assert verdict["escalated"] is True
    assert verdict["escalated_from_model"] == "gemini-4-hydrogen"
    assert verdict["escalated_to_model"] == "gemini-4-carbon"
    assert verdict["model"] == "gemini-4-carbon"


def test_pod_audit_does_not_escalate_on_clean_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    async def fake_call(*, recommendation: dict[str, Any], **_: Any):
        calls.append({"model": recommendation.get("model")})
        return (
            {"verdict": "PASS", "quality_score": 0.94, "findings": [], "summary": "Clean pass"},
            "gemini",
            "gemini-4-hydrogen",
            "primary",
        )

    monkeypatch.setattr(generators_artifacts, "_call_with_agent_system", fake_call)
    monkeypatch.setattr(
        generators_artifacts._pkg(),
        "_agent_recommendation",
        lambda _aid: {"provider": "gemini", "model": "gemini-4-hydrogen"},
    )

    verdict = asyncio.run(
        generators_artifacts.generate_pod_audit_verdict(
            mission_id="m-clean",
            pod_name="podA",
            mission_context={"requested_target_language": "typescript"},
            pod_group_standard={"canonical_logicnodes": [{"domain": "core", "concept": "calc", "intent": "compute total"}]},
            generated_output={"language": "typescript", "generated_code": "export const x = 1;"},
        )
    )
    assert len(calls) == 1
    assert verdict.get("escalated") is None


def test_12_model_catalog_and_tiered_presets() -> None:
    assert capabilities.get_model_capabilities("gemini", "gemini-helium").max_output_tokens == 65_536
    assert capabilities.get_model_capabilities("openai", "gpt-6.3-astra").context_window == 400_000
    assert capabilities.get_model_capabilities("openai", "gpt-6.1-terrea").model == "gpt-6.1-terrea"
    assert capabilities.get_model_capabilities("anthropic", "claude-fable-5-2").max_output_tokens == 32_768
    assert capabilities.get_model_capabilities("anthropic", "claude-haiku-5-5").max_output_tokens == 16_384

    assert agent_integrations.tiered_model_for_agent("gemini", "AGENT-02-CEO") == "gemini-4-carbon"
    assert agent_integrations.tiered_model_for_agent("openai", "AGENT-02-CEO") == "gpt-6.3-astra"
    assert agent_integrations.tiered_model_for_agent("openai", "AGENT-15-JAVASCRIPT") == "gpt-6.2-sol"
    assert agent_integrations.tiered_model_for_agent("openai", "AGENT-06-IS") == "gpt-6-luna"
    assert agent_integrations.tiered_model_for_agent("anthropic", "AGENT-02-CEO") == "claude-fable-5-2"
    assert agent_integrations.tiered_model_for_agent("anthropic", "AGENT-15-JAVASCRIPT") == "claude-opus-5-5"
    assert agent_integrations.tiered_model_for_agent("anthropic", "AGENT-06-IS") == "claude-haiku-5-5"

    oai_est = sow_estimator.estimate_mission_cost(
        mission_type="BUILD_NEW", complexity="medium", provider="openai", model="openai-tiered"
    )
    ant_est = sow_estimator.estimate_mission_cost(
        mission_type="BUILD_NEW", complexity="medium", provider="anthropic", model="claude-tiered"
    )
    assert oai_est["pricing_known"] is True and oai_est["likely_usd"] > 0
    assert ant_est["pricing_known"] is True and ant_est["likely_usd"] > 0
