"""Triage of failing generated tests: correct the tests before repairing the code."""

from __future__ import annotations

import asyncio
import importlib
from types import SimpleNamespace

phases_runtime = importlib.import_module("orchestrator.mission_flow_v2.phases_runtime")
generators = importlib.import_module("orchestrator.llm_delegation.generators_artifacts")
llm_delegation = importlib.import_module("orchestrator.llm_delegation")

FAILED = {
    "verdict": "FAIL",
    "verified_scope_detail": "tests",
    "stderr_preview": "AssertionError: expected undefined to be defined",
    "stdout_preview": "6 failed | 2 passed",
}
OUTPUT = {"filename": "game.js", "generated_code": "export const add = (a, b) => a + b;\n"}


def _metadata() -> dict:
    return {
        "integration_tests": {"source": "llm", "test_code": "expect(add(1, 1)).toBe(3);"},
        "mission_contract": {"contract_summary": "Add"},
    }


def _run(monkeypatch, *, fault: str, metadata: dict, execution=FAILED, corrected=None):
    calls: list[str] = []

    async def _triage(**kwargs):
        calls.append("triage")
        assert "expected undefined" in kwargs["failure_output"]
        return {"fault": fault, "reason": "the test expects 3 for 1 + 1"}

    async def _tests(**kwargs):
        calls.append("tests")
        assert kwargs["previous_attempt"]["reason"] == "the test expects 3 for 1 + 1"
        return corrected or {"source": "llm", "test_code": "expect(add(1, 1)).toBe(2);"}

    async def _qc(**kwargs):
        calls.append("qc")
        assert kwargs["integration_tests"]["test_code"].endswith("toBe(2);")
        return {"verdict": "PASS"}

    monkeypatch.setattr(phases_runtime, "triage_test_failure", _triage)
    monkeypatch.setattr(phases_runtime, "generate_integration_tests", _tests)
    monkeypatch.setattr(phases_runtime, "run_runtime_qc", _qc)
    mission = SimpleNamespace(mission_id="mission-triage", prompt="p", title="t", metadata={})
    monkeypatch.setattr(phases_runtime, "_mission_context", lambda *_a, **_k: {})
    result = asyncio.run(
        phases_runtime._retry_with_corrected_tests(
            mission=mission, metadata=metadata, generated_output=OUTPUT, manifest={},
            execution=execution, target_language="javascript", settings=SimpleNamespace(),
        )
    )
    return result, calls


def test_tests_at_fault_get_one_corrected_attempt(monkeypatch) -> None:
    metadata = _metadata()
    result, calls = _run(monkeypatch, fault="test", metadata=metadata)
    assert result == {"verdict": "PASS"}
    assert calls == ["triage", "tests", "qc"]
    assert metadata["integration_tests"]["test_code"].endswith("toBe(2);")
    assert metadata["integration_tests_superseded"]["test_code"].endswith("toBe(3);")
    events = [e["event_type"] for e in metadata.get("chain_trace", [])]
    assert "MISSION_RUNTIME_QC_TRIAGED" in events


def test_code_at_fault_leaves_the_failure_for_repair(monkeypatch) -> None:
    metadata = _metadata()
    result, calls = _run(monkeypatch, fault="code", metadata=metadata)
    assert result is FAILED
    assert calls == ["triage"]
    assert metadata["runtime_qc_triage"]["fault"] == "code"


def test_triage_runs_once_and_only_for_failed_generated_tests(monkeypatch) -> None:
    metadata = {**_metadata(), "runtime_qc_triage": {"fault": "test"}}
    assert _run(monkeypatch, fault="test", metadata=metadata)[1] == []
    for execution in (
        {**FAILED, "verdict": "PASS"},
        {**FAILED, "verified_scope_detail": "browser_smoke"},
    ):
        assert _run(monkeypatch, fault="test", metadata=_metadata(), execution=execution)[1] == []
    fallback = {**_metadata(), "integration_tests": {"source": "fallback", "test_code": "x"}}
    assert _run(monkeypatch, fault="test", metadata=fallback)[1] == []


def test_unusable_corrected_tests_keep_the_original_failure(monkeypatch) -> None:
    metadata = _metadata()
    result, calls = _run(
        monkeypatch, fault="test", metadata=metadata, corrected={"source": "fallback", "test_code": ""}
    )
    assert result is FAILED and calls == ["triage", "tests"]
    assert metadata["integration_tests"]["test_code"].endswith("toBe(3);")


def test_triage_test_failure_parses_and_defaults(monkeypatch) -> None:
    replies = iter([({"fault": "TEST", "reason": "wrong API"}, "gemini", "m", "primary"), (None, "", "", "")])

    async def _call(**_kwargs):
        return next(replies)

    monkeypatch.setattr(generators, "_call_with_agent_system", _call)
    kwargs = dict(mission_id="m", language="javascript", test_code="t", failure_output="f",
                  generated_code="## FILE a.js\nx\n", filename="a.js")
    first = asyncio.run(generators.triage_test_failure(**kwargs))
    assert first["fault"] == "test" and first["reason"] == "wrong API" and first["source"] == "llm"
    assert asyncio.run(generators.triage_test_failure(**kwargs))["fault"] == "unknown"


def test_corrected_tests_prompt_carries_the_previous_attempt(monkeypatch) -> None:
    prompts: list[str] = []

    async def _capture(**kwargs):
        prompts.append(kwargs["prompt"])
        return (None, "gemini", "m", "primary")

    monkeypatch.setattr(generators, "_call_with_agent_system", _capture)
    asyncio.run(
        llm_delegation.generate_integration_tests(
            mission_id="m", mission_context={"requested_target_language": "javascript"},
            generated_output=OUTPUT, mission_contract={},
            previous_attempt={"test_code": "OLD_TEST", "failure": "BOOM", "reason": "wrong name"},
        )
    )
    assert "FAILED BECAUSE OF THE TESTS" in prompts[0]
    assert "OLD_TEST" in prompts[0] and "BOOM" in prompts[0] and "wrong name" in prompts[0]
