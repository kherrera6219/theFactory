"""Unit tests for v2.2.0 P0/P1 fixes: truncation, slice gates, DAG subdivision, Qdrant UUID, ETA & adaptive thinking."""

from __future__ import annotations

import uuid

from orchestrator.file_tree import detect_truncated_source, normalize_codegen_files, parse_file_tree
from orchestrator.llm_cost_ledger import compute_planning_effectiveness_score
from orchestrator.llm_delegation.config import select_adaptive_thinking_level
from orchestrator.llm_delegation.text import (
    _clean_prompt_with_truncation_notice,
    extract_recovered_file_content,
)
from orchestrator.qdrant_store import _point_id
from orchestrator.slice_quality_gate import classify_modularity, validate_slice_files
from orchestrator.sliced_execution import auto_subdivide_oversized_slices, group_slices_into_waves
from orchestrator.sow_estimator import estimate_mission_cost


def test_file_tree_preserves_files_over_200k_chars() -> None:
    big = "export const DATA = `" + ("a" * 250_000) + "`;\n"
    parsed = normalize_codegen_files([{"path": "src/big.ts", "content": big}])
    assert len(parsed) == 1
    assert len(parsed[0]["content"]) == len(big)
    reparsed = parse_file_tree(f"## FILE src/big.ts\n{big}")
    assert len(reparsed[0]["content"]) == len(big)


def test_detect_truncated_source_catches_mid_expression_eof() -> None:
    broken = "export function score(u: any) {\n  const valueWeight = u.isSovereign ? 220 : Math.max(40, u.summon"
    issues = detect_truncated_source("src/engine/GameSimulation.ts", broken)
    assert any("unbalanced_braces" in i for i in issues)
    assert any("unbalanced_parens" in i for i in issues)

    healthy = "export function score(u: any): number {\n  return u.isSovereign ? 220 : 40;\n}\n"
    assert detect_truncated_source("src/engine/GameSimulation.ts", healthy) == []


def test_prompt_truncation_notice_preserves_full_13k_prompt() -> None:
    prompt = "Sovereigns " + ("x" * 13_500) + " END_MARKER"
    cleaned, truncated, orig = _clean_prompt_with_truncation_notice(prompt, max_length=64_000)
    assert not truncated
    assert orig == len(prompt)
    assert cleaned.endswith("END_MARKER")

    huge = "x" * 70_000
    _, truncated2, orig2 = _clean_prompt_with_truncation_notice(huge, max_length=64_000)
    assert truncated2
    assert orig2 == 70_000


def test_extract_recovered_file_content_recovers_fenced_code() -> None:
    broken_json = 'Here is the file:\n```typescript\nexport class TacticalAI {\n  computeMove(): string {\n    return "wait";\n  }\n}\n// ' + ("pad" * 40) + '\n```'
    recovered = extract_recovered_file_content(broken_json, "src/ai/TacticalAI.ts")
    assert recovered is not None
    assert "export class TacticalAI" in recovered


def test_slice_quality_gate_flags_missing_truncated_and_promotes_states() -> None:
    res = validate_slice_files(
        slice_id="slice-1",
        expected_files=["src/a.ts", "src/b.ts", "src/missing.ts"],
        generated_files={
            "src/a.ts": "export const a = 1;\n",
            "src/b.ts": "export function broken() { const x = Math.max(1,",
        },
    )
    assert not res["passed"]
    assert res["missing_files"] == ["src/missing.ts"]
    assert "src/b.ts" in res["truncated_files"]
    assert res["file_states"]["src/a.ts"] == "integrated"
    assert res["file_states"]["src/b.ts"] == "generated"


def test_modularity_thresholds_and_exemptions() -> None:
    assert classify_modularity("src/a.ts", "x\n" * 200)[0] == "normal"
    assert classify_modularity("src/a.ts", "x\n" * 400)[0] == "review_boundaries"
    assert classify_modularity("src/a.ts", "x\n" * 700)[0] == "evaluate_decomposition"
    assert classify_modularity("src/a.ts", "x\n" * 1500)[0] == "justification_required"
    assert classify_modularity("src/a.ts", "x\n" * 2500)[0] == "decomposition_required"
    assert classify_modularity("src/data/creatures.ts", "x\n" * 3000)[0] == "exempt"


def test_auto_subdivide_oversized_slices_unlocks_parallel_waves() -> None:
    raw = [
        {"id": "wave-0", "files": ["package.json", "tsconfig.json"], "depends_on": []},
        {
            "id": "wave-1",
            "files": [f"src/m{i}.ts" for i in range(9)],
            "depends_on": ["wave-0"],
        },
        {"id": "wave-2", "files": ["index.html", "src/main.ts"], "depends_on": ["wave-1"]},
    ]
    sub = auto_subdivide_oversized_slices(raw, max_files_per_slice=4)
    assert len(sub) == 5  # wave-0 + 3 parts of wave-1 + wave-2
    waves = group_slices_into_waves(sub)
    assert len(waves) == 3
    assert len(waves[1]) == 3  # all 3 parts execute in parallel!
    assert set(sub[-1]["depends_on"]) == {"wave-1-part-1", "wave-1-part-2", "wave-1-part-3"}


def test_qdrant_point_id_is_valid_deterministic_uuid() -> None:
    p1 = _point_id("__knowledge_lake__", "lesson.standards.typescript.m1")
    p2 = _point_id("__knowledge_lake__", "lesson.standards.typescript.m1")
    p3 = _point_id("__knowledge_lake__", "lesson.security.typescript.m1")
    assert p1 == p2
    assert p1 != p3
    parsed = uuid.UUID(p1)
    assert parsed.version == 5


def test_adaptive_thinking_and_calibrated_eta_and_score() -> None:
    assert select_adaptive_thinking_level(["package.json", "tsconfig.json"]) == "minimal"
    assert select_adaptive_thinking_level(["README.md"]) == "low"
    assert select_adaptive_thinking_level(["src/ui/Hud.ts"]) == "medium"
    assert select_adaptive_thinking_level(["src/engine/GameSimulation.ts"]) == "high"
    assert select_adaptive_thinking_level(["src/ui/Hud.ts"], task_kind="repair") == "high"

    small = estimate_mission_cost(mission_type="BUILD_NEW", complexity="medium", deliverable_count=2)
    large = estimate_mission_cost(mission_type="BUILD_NEW", complexity="high", deliverable_count=38)
    assert large["estimated_minutes_high"] > small["estimated_minutes_high"] * 2

    score = compute_planning_effectiveness_score(
        mission_id="m1",
        planned_files=38,
        delivered_files=35,
        missing_files=3,
        truncated_files=2,
        rework_tokens=200_000,
        total_tokens=2_200_000,
        thinking_tokens=60_000,
        output_tokens=400_000,
        estimated_minutes_high=44,
        actual_minutes=200,
    )
    assert 0 <= score["score"] < 60
    assert score["thinking_vs_output_ratio"] == 0.15


def test_legacy_gemini_4_argon_vault_override_routes_to_tiered_fleet() -> None:
    from orchestrator.agent_integrations import _llm_recommendation_for_agent
    from orchestrator.agent_registry import AGENT_REGISTRY
    from orchestrator.llm_delegation.config import current_vault_secrets

    by_id = {a.agent_id: a for a in AGENT_REGISTRY}
    tok = current_vault_secrets.set({"llm_provider": "gemini", "llm_model": "gemini-4-argon"})
    try:
        assert _llm_recommendation_for_agent(by_id["AGENT-02-CEO"])["model"] == "gemini-4-carbon"
        assert _llm_recommendation_for_agent(by_id["AGENT-15-JAVASCRIPT"])["model"] == "gemini-4-neon"
        assert _llm_recommendation_for_agent(by_id["AGENT-06-IS"])["model"] == "gemini-4-hydrogen"
    finally:
        current_vault_secrets.reset(tok)


def test_per_agent_vault_override_honored_and_tiered_sentinel_ignored() -> None:
    import json

    from orchestrator.agent_integrations import _llm_recommendation_for_agent
    from orchestrator.agent_registry import AGENT_REGISTRY
    from orchestrator.llm_delegation.config import current_vault_secrets

    by_id = {a.agent_id: a for a in AGENT_REGISTRY}
    routes = {
        "AGENT-13-PODA-AUDIT": {"provider": "gemini", "model": "gemini-4-carbon"},
        "AGENT-06-IS": {"provider": "gemini", "model": "gemini-4-tiered"},
    }
    tok = current_vault_secrets.set({"agent_routes_json": json.dumps(routes)})
    try:
        overridden = _llm_recommendation_for_agent(by_id["AGENT-13-PODA-AUDIT"])
        assert overridden["provider"] == "gemini"
        assert overridden["model"] == "gemini-4-carbon"
        assert overridden["profile"] == "agent_vault_override"
        # Tiered sentinel is ignored -> keeps default role-tiered routing.
        assert _llm_recommendation_for_agent(by_id["AGENT-06-IS"])["model"] == "gemini-4-hydrogen"
        # Non-overridden agents stay on Gemini 4 Tiered.
        assert _llm_recommendation_for_agent(by_id["AGENT-15-JAVASCRIPT"])["model"] == "gemini-4-neon"
    finally:
        current_vault_secrets.reset(tok)
