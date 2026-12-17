"""Unit tests for follow-up guardrails discovered during live E2E validation."""
from __future__ import annotations

import asyncio

from orchestrator import llm_delegation


def test_generate_integration_tests_forbids_parametrized_reflection(monkeypatch) -> None:
    """Tester prompt must forbid calling test_* functions via reflection."""
    prompts: list[str] = []

    monkeypatch.setattr(
        llm_delegation,
        "_agent_recommendation",
        lambda _agent_id: {"provider": "gemini", "model": "gemini-4-neon"},
    )

    async def _capture_call(*, recommendation, prompt, call_context, agent_id=None, **_kwargs):
        prompts.append(prompt)
        return (
            {
                "schema_version": "integration_tests.v1",
                "test_filename": "test_calc.py",
                "test_code": "def test_ok():\n    assert 1 + 1 == 2\n",
                "test_cases": [{"name": "test_ok", "description": "ok", "expected_outcome": "2"}],
                "framework": "pytest",
            },
            "gemini",
            "gemini-4-neon",
            "primary",
        )

    monkeypatch.setattr(llm_delegation.generators_artifacts, "_call_with_agent_system", _capture_call)
    asyncio.run(
        llm_delegation.generate_integration_tests(
            mission_id="mission-reflection-guard",
            mission_context={"requested_target_language": "python"},
            generated_output={"filename": "calc.py", "generated_code": "def add(a, b):\n    return a + b\n"},
            mission_contract={"acceptance_criteria": ["pytest passes"]},
        )
    )

    assert len(prompts) == 1
    assert "@pytest.mark.parametrize" in prompts[0]
    assert "via reflection" in prompts[0]


def test_generate_pm_delivery_summary_includes_qc_and_preservation_evidence(monkeypatch) -> None:
    """PM delivery summary prompt includes Runtime QC & Preservation evidence."""
    prompts: list[str] = []

    monkeypatch.setattr(
        llm_delegation,
        "_agent_recommendation",
        lambda _agent_id: {"provider": "gemini", "model": "gemini-4-neon"},
    )

    async def _capture_call(*, recommendation, prompt, call_context, agent_id=None, **_kwargs):
        prompts.append(prompt)
        return (
            {
                "delivery_title": "Delivered Flask API",
                "delivery_summary": "Passed QC and baseline checks.",
                "criteria_met": ["python -m pytest -q test_app.py passes"],
                "criteria_unmet": [],
                "usage_notes": "Run pytest",
                "recommendations": [],
            },
            "gemini",
            "gemini-4-neon",
            "primary",
        )

    monkeypatch.setattr(llm_delegation.generators_artifacts, "_call_with_agent_system", _capture_call)
    result = asyncio.run(
        llm_delegation.generate_pm_delivery_summary(
            mission_context={"mission_id": "mission-evidence", "requested_target_language": "python"},
            generated_output={"filename": "app.py", "language": "python", "generated_code": "## FILE app.py\n"},
            build_artifacts=[],
            feature_contract={"acceptance_criteria": ["python -m pytest -q test_app.py passes"]},
            mission_contract={"contract_summary": "Extend Flask service"},
            runtime_qc_report={"verdict": "PASS", "qc_assessment": {"qc_verdict": "PASS"}},
            preservation_report={"verdict": "PRESERVED"},
        )
    )

    assert result["source"] == "llm"
    assert len(prompts) == 1
    assert "Runtime QC: execution=PASS, assessment=PASS" in prompts[0]
    assert "Baseline preservation: PRESERVED" in prompts[0]
    assert "Do not mark compile or test acceptance criteria as unmet when Runtime QC or Baseline Preservation already passed." in prompts[0]
