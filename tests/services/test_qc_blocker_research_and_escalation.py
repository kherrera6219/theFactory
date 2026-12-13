"""Unit tests for cross-file ESM/TS checks, QC blocker research, and PM escalation."""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
for service_dir in ("shared_runtime", "services/orchestrator", "services/api-gateway"):
    path_str = str(ROOT / service_dir)
    if path_str not in sys.path:
        sys.path.insert(0, path_str)

cross_file_check = importlib.import_module("orchestrator.cross_file_check")
rqca_classification = importlib.import_module("orchestrator.rqca_classification")
rqca_repair = importlib.import_module("orchestrator.rqca_repair")
mission_flow_v2 = importlib.import_module("orchestrator.mission_flow_v2")
phases_runtime = importlib.import_module("orchestrator.mission_flow_v2.phases_runtime")
orchestrator_main = importlib.import_module("orchestrator.main")
missions_router = importlib.import_module("orchestrator.routes.missions")


def test_cross_file_check_catches_missing_exports_and_class_methods() -> None:
    bundle = (
        "## FILE index.html\n"
        '<div id="app"></div><script type="module" src="/src/main.ts"></script>\n'
        "## FILE src/engine/hex.ts\n"
        "export function calculateCombatPreview() { return {}; }\n"
        "## FILE src/engine/audio.ts\n"
        "export class LunarAudioEngine {\n"
        "  playLaserBurst() {}\n"
        "}\n"
        "export const soundEngine = new LunarAudioEngine();\n"
        "## FILE src/main.ts\n"
        "import { calculateCombatPreview, executeCombat } from './engine/hex';\n"
        "import { soundEngine, EditorBrush } from './engine/audio';\n"
        "executeCombat();\n"
        "soundEngine.playLaserShot();\n"
    )
    findings = cross_file_check.check_browser_bundle(bundle)
    kinds = {f["kind"] for f in findings}
    messages = "\n".join(f["message"] for f in findings)
    assert "missing_named_export" in kinds
    assert "missing_class_method" in kinds
    assert "executeCombat" in messages
    assert "EditorBrush" in messages
    assert "playLaserShot" in messages


def test_cross_file_check_accepts_consistent_ts_esm_bundle() -> None:
    bundle = (
        "## FILE index.html\n"
        '<div id="app"></div><script type="module" src="/src/main.ts"></script>\n'
        "## FILE src/engine/hex.ts\n"
        "export function executeCombat() { return true; }\n"
        "## FILE src/engine/audio.ts\n"
        "export type EditorBrush = { kind: 'terrain' };\n"
        "export class LunarAudioEngine {\n"
        "  playLaserBurst() {}\n"
        "}\n"
        "export const soundEngine = new LunarAudioEngine();\n"
        "## FILE src/main.ts\n"
        "import { executeCombat } from './engine/hex';\n"
        "import { soundEngine, type EditorBrush } from './engine/audio';\n"
        "const brush: EditorBrush = { kind: 'terrain' };\n"
        "executeCombat();\n"
        "soundEngine.playLaserBurst();\n"
    )
    assert cross_file_check.check_browser_bundle(bundle) == []


def test_dev_tooling_dependencies_do_not_trigger_unmet_runtime_dry_run() -> None:
    runtime_code = "import { executeCombat } from './engine/hex';\nexecuteCombat();\n"
    declared, test_only = rqca_classification._split_test_dependencies(
        "typescript",
        ["typescript", "vite", "vitest", "jsdom"],
        runtime_code,
    )
    assert declared == []
    assert set(test_only) == {"typescript", "vite", "vitest", "jsdom"}


def test_surgical_context_expands_related_modules_and_symbol_index() -> None:
    bundle = (
        "## FILE src/engine/hex.ts\n"
        "export function helper() { return 1; }\n"
        "## FILE src/main.ts\n"
        "import { helper, executeCombat } from './engine/hex';\n"
        "executeCombat();\n"
    )
    execution = {
        "verdict": "FAIL",
        "exit_code": 1,
        "stderr_preview": "src/main.ts(1,18): error TS2305: no exported member 'executeCombat'",
        "stdout_preview": "",
        "cross_file_findings": [
            {"kind": "missing_named_export", "file": "src/main.ts", "line": 1, "message": "missing executeCombat"}
        ],
    }
    ctx = rqca_repair.build_surgical_repair_context(
        execution=execution,
        generated_code=bundle,
        attempt=1,
        max_attempts=3,
    )
    assert "src/main.ts" in ctx["failing_files"]
    assert "src/engine/hex.ts" in ctx["related_files"]
    assert "src/engine/hex.ts | exports=[helper]" in ctx["symbol_index_summary"]


def test_prepare_runtime_qc_researches_repairs_and_reexports_artifact(monkeypatch) -> None:
    bundle = (
        "## FILE index.html\n<script type='module' src='/src/main.ts'></script>\n"
        "## FILE src/hex.ts\nexport function calc() { return 1; }\n"
        "## FILE src/main.ts\nimport { executeCombat } from './hex';\nexecuteCombat();\n"
    )
    repaired_hex = "## FILE src/hex.ts\nexport function executeCombat() { return 1; }\n"

    qc_calls: list[str] = []
    reexported_ids: list[str] = []

    async def fake_run_qc(**kwargs: Any) -> dict[str, Any]:
        code = kwargs["generated_output"]["generated_code"]
        qc_calls.append(code)
        if len(qc_calls) == 1:
            return {
                "verdict": "FAIL",
                "passed": False,
                "exit_code": 1,
                "stderr_preview": "src/main.ts:1: imports 'executeCombat' from src/hex.ts",
                "stdout_preview": "",
                "verified_scope": "cross-file-consistency",
                "verified_scope_detail": "static_check",
                "source": "static_analysis",
            }
        return {
            "verdict": "PASS",
            "passed": True,
            "exit_code": 0,
            "stderr_preview": "",
            "stdout_preview": "ok",
            "verified_scope": "typescript-tests",
            "verified_scope_detail": "tests",
            "source": "live_execution",
        }

    async def fake_research(**kwargs: Any) -> dict[str, Any]:
        assert "src/main.ts" in kwargs["dossier"]["failing_files"]
        return {
            "needs_user_input": False,
            "blocker_category": "cross_file_mismatch",
            "diagnosis_summary": "src/hex.ts is missing executeCombat export.",
            "root_causes": ["src/main.ts imports executeCombat which src/hex.ts omitted."],
            "repair_plan": [{"file": "src/hex.ts", "action": "Export executeCombat"}],
            "source": "llm",
        }

    async def fake_codegen(**kwargs: Any) -> dict[str, Any]:
        diag = kwargs["mission_context"]["runtime_qc_repair_context"]["research_diagnosis"]
        assert diag["blocker_category"] == "cross_file_mismatch"
        return {
            "source": "llm",
            "filename": "src/hex.ts",
            "generated_code": repaired_hex,
            "language": "typescript",
        }

    async def fake_ensure_artifact(**kwargs: Any) -> Any:
        reexported_ids.append(kwargs["mission"].mission_id)
        return kwargs["mission"]

    metadata: dict[str, Any] = {
        "requested_target_language": "typescript",
        "assigned_specialist_agent_id": "AGENT-15-JAVASCRIPT",
        "generated_output": {
            "source": "llm",
            "filename": "src/main.ts",
            "language": "typescript",
            "generated_code": bundle,
        },
        "integration_tests": {"source": "llm", "test_code": "expect(executeCombat()).toBe(1);"},
        "testdata_manifest": {"schema_version": "testdata_manifest.v1"},
        "mission_contract": {"contract_summary": "Hex game"},
        "equivalence_report": {"passed": True, "report_id": "old-digest"},
    }
    mission = SimpleNamespace(
        mission_id="mission-repair-reexport",
        prompt="build",
        title="Game",
        requested_target_language="typescript",
        metadata=metadata,
    )
    def _replace_meta(_s: Any, _mid: str, meta: dict[str, Any]) -> Any:
        snapshot = dict(meta)
        metadata.clear()
        metadata.update(snapshot)
        return mission

    fake_pkg = SimpleNamespace(
        generate_code_from_contract=fake_codegen,
        research_qc_blocker=fake_research,
        build_pm_qc_escalation=lambda **_k: asyncio.sleep(0, result={}),
        storage=SimpleNamespace(
            insert_testdata_manifest=lambda *_a, **_k: None,
            insert_runtime_qc_report=lambda *_a, **_k: None,
            upsert_build_artifact=lambda *_a, **_k: None,
            update_mission_metadata=_replace_meta,
        ),
        record_audit_event=lambda *_a, **_k: asyncio.sleep(0),
    )
    monkeypatch.setattr(phases_runtime, "_pkg", lambda: fake_pkg)
    monkeypatch.setattr(phases_runtime, "run_runtime_qc", fake_run_qc)
    monkeypatch.setattr(phases_runtime, "generate_rqca_assessment", lambda **_k: asyncio.sleep(0, result={"qc_verdict": "PASS"}))
    monkeypatch.setattr(phases_runtime, "_evaluate_workspace_preservation", lambda **_k: asyncio.sleep(0, result=None))
    monkeypatch.setattr(phases_runtime, "_retry_with_corrected_tests", lambda **kw: asyncio.sleep(0, result=kw["execution"]))
    monkeypatch.setattr(phases_runtime, "_ensure_verified_build_artifact", fake_ensure_artifact)
    monkeypatch.setattr(phases_runtime, "_mission_context", lambda *_a, **_k: {})
    monkeypatch.setattr("orchestrator.workspace.sync_generated_output_to_workspace", lambda *_a, **_k: None)

    settings = SimpleNamespace(rqca_agent_enabled=True, rqca_enforcement_enabled=True, runtime_qc_max_repair_attempts=2)
    _, allowed, report = asyncio.run(phases_runtime._prepare_runtime_qc(app=None, settings=settings, mission=mission))

    assert allowed is True
    assert report["verdict"] == "PASS"
    assert report["repair_succeeded"] is True
    assert reexported_ids == ["mission-repair-reexport"]
    assert "equivalence_report" not in metadata
    events = [e["event_type"] for e in metadata.get("chain_trace", [])]
    assert "MISSION_QC_BLOCKER_RESEARCHED" in events


def test_prepare_runtime_qc_escalates_when_user_input_required(monkeypatch) -> None:
    async def fake_run_qc(**_k: Any) -> dict[str, Any]:
        return {
            "verdict": "FAIL",
            "passed": False,
            "exit_code": 1,
            "stderr_preview": "baseline regression",
            "stdout_preview": "",
            "verified_scope_detail": "tests",
            "source": "sandbox",
        }

    async def fake_research(**_k: Any) -> dict[str, Any]:
        return {
            "needs_user_input": True,
            "blocker_category": "scope_or_baseline_conflict",
            "diagnosis_summary": "Requested change conflicts with existing baseline test.",
            "root_causes": ["Legacy export test fails after payload update."],
            "repair_plan": [],
            "conversational_reply": "Existing baseline tests failed. Choose how to proceed.",
            "questions_structured": [
                {
                    "id": "baseline_choice",
                    "question": "Preserve legacy test or authorize behavior update?",
                    "recommended_default": "Preserve legacy behavior",
                    "options": ["Preserve legacy behavior", "Authorize behavior update"],
                }
            ],
            "source": "llm",
        }

    async def codegen_must_not_run(**_k: Any) -> dict[str, Any]:
        raise AssertionError("specialist codegen must not burn tokens when user input is needed")

    metadata: dict[str, Any] = {
        "requested_target_language": "python",
        "generated_output": {"source": "llm", "filename": "app.py", "generated_code": "def f(): pass\n"},
        "integration_tests": {"source": "fallback", "test_code": "assert True"},
        "testdata_manifest": {},
        "mission_contract": {"contract_summary": "Update app"},
    }
    mission = SimpleNamespace(
        mission_id="mission-needs-input",
        prompt="update",
        title="App",
        requested_target_language="python",
        metadata=metadata,
    )
    fake_pkg = SimpleNamespace(
        generate_code_from_contract=codegen_must_not_run,
        research_qc_blocker=fake_research,
        build_pm_qc_escalation=importlib.import_module("orchestrator.llm_delegation").build_pm_qc_escalation,
        storage=SimpleNamespace(
            insert_testdata_manifest=lambda *_a, **_k: None,
            insert_runtime_qc_report=lambda *_a, **_k: None,
            update_mission_metadata=lambda _s, _mid, meta: metadata.update(meta) or mission,
        ),
        record_audit_event=lambda *_a, **_k: asyncio.sleep(0),
    )
    monkeypatch.setattr(phases_runtime, "_pkg", lambda: fake_pkg)
    monkeypatch.setattr(phases_runtime, "run_runtime_qc", fake_run_qc)
    monkeypatch.setattr(phases_runtime, "generate_rqca_assessment", lambda **_k: asyncio.sleep(0, result={"qc_verdict": "FAIL"}))
    monkeypatch.setattr(phases_runtime, "_evaluate_workspace_preservation", lambda **_k: asyncio.sleep(0, result=None))
    monkeypatch.setattr(phases_runtime, "_retry_with_corrected_tests", lambda **kw: asyncio.sleep(0, result=kw["execution"]))
    monkeypatch.setattr(phases_runtime, "_mission_context", lambda *_a, **_k: {})

    settings = SimpleNamespace(rqca_agent_enabled=True, rqca_enforcement_enabled=True, runtime_qc_max_repair_attempts=2)
    _, allowed, report = asyncio.run(phases_runtime._prepare_runtime_qc(app=None, settings=settings, mission=mission))

    assert allowed is False
    assert report["repair_stop_reason"] == "needs_user_input"
    escalation = metadata["qc_blocker_resolution"]
    assert escalation["awaiting_user_decision"] is True
    assert escalation["questions_structured"][0]["options"] == ["Preserve legacy behavior", "Authorize behavior update"]


def test_resolve_qc_block_endpoint_records_decision_and_triggers_lifecycle(monkeypatch) -> None:
    orchestrator_main = importlib.import_module("orchestrator.main")
    models = importlib.import_module("orchestrator.models")

    stored_metadata: dict[str, Any] = {
        "last_chain_event_type": "MISSION_COMPLETION_BLOCKED",
        "chain_trace": [],
        "chain_events": [],
        "runtime_qc_report": {"verdict": "FAIL", "exit_code": 1},
        "runtime_qc_repair_attempted": True,
        "qc_blocker_resolution": {"awaiting_user_decision": True, "status": "awaiting_user_decision"},
    }
    mission_obj = models.MissionRecord(
        mission_id="mission-qc-1",
        prompt="build",
        requested_target_language="typescript",
        mission_type="BUILD_NEW",
        state=models.MissionState.verified,
        created_at="2026-12-13T05:00:00Z",
        metadata=stored_metadata,
    )
    started: list[str] = []

    monkeypatch.setattr(orchestrator_main, "_ensure_db_ready", lambda _app: asyncio.sleep(0, result=(False, False)))
    monkeypatch.setattr(orchestrator_main, "_fetch_existing_mission", lambda _app, _mid: asyncio.sleep(0, result=mission_obj))
    monkeypatch.setattr(orchestrator_main, "start_lifecycle_task", lambda _app, mid: started.append(mid))
    monkeypatch.setattr(missions_router, "record_audit_event", lambda *_a, **_k: asyncio.sleep(0))
    monkeypatch.setattr(missions_router.storage, "insert_mission_event", lambda *_a, **_k: None)

    def _update_meta(_s: Any, _mid: str, meta: dict[str, Any]) -> Any:
        stored_metadata.clear()
        stored_metadata.update(meta)
        mission_obj.metadata = stored_metadata
        return mission_obj

    monkeypatch.setattr(missions_router.storage, "update_mission_metadata", _update_meta)

    test_app = FastAPI()
    test_app.state.settings = SimpleNamespace(
        auto_transition_enabled=True,
        auth_mode="api_key",
        environment="development",
        gateway_admin_bypass=True,
    )
    test_app.include_router(missions_router.router)
    test_app.dependency_overrides[missions_router.INTERNAL_AUTH_DEP.dependency] = lambda: SimpleNamespace(
        role="internal", actor="test"
    )

    client = TestClient(test_app)
    resp = client.post(
        "/missions/mission-qc-1/resolve-qc-block",
        json={"operator_decision": "Fix missing exports and re-run", "max_repair_attempts": 3},
    )
    assert resp.status_code == 200
    assert started == ["mission-qc-1"]
    assert stored_metadata["runtime_qc_repair_attempted"] is False
    assert "runtime_qc_report" not in stored_metadata
    assert stored_metadata["runtime_qc_max_attempts_override"] == 3
    assert stored_metadata["qc_operator_decisions"][0]["decision"] == "Fix missing exports and re-run"
    assert stored_metadata["qc_operator_decisions"][0]["consumed"] is False
    assert stored_metadata["qc_blocker_resolution"]["awaiting_user_decision"] is False


def test_research_escalation_and_codegen_prompt_serialize_without_errors(monkeypatch) -> None:
    generators_artifacts = importlib.import_module("orchestrator.llm_delegation.generators_artifacts")
    prompts = importlib.import_module("orchestrator.llm_delegation.prompts")
    captured_prompts: list[str] = []

    async def fake_call(**kwargs: Any) -> tuple[dict[str, Any], str, str, str]:
        captured_prompts.append(kwargs["prompt"])
        if "AGENT-41-RQCA" in kwargs["agent_id"]:
            return (
                {
                    "needs_user_input": False,
                    "blocker_category": "cross_file_mismatch",
                    "diagnosis_summary": "Missing export executeCombat",
                    "root_causes": ["src/main.ts imports executeCombat from hexAndCombat.ts"],
                    "repair_plan": [{"file": "src/hexAndCombat.ts", "action": "Export executeCombat"}],
                },
                "gemini",
                "gemini-4-argon",
                "primary",
            )
        return (
            {
                "diagnosis_summary": "Missing export",
                "root_causes": ["src/main.ts:28"],
                "conversational_reply": "Here are your options.",
                "questions_structured": [
                    {
                        "id": "q1",
                        "question": "Pick repair path",
                        "recommended_default": "Fix exports",
                        "options": ["Fix exports", "Adjust scope"],
                    }
                ],
            },
            "gemini",
            "gemini-4-argon",
            "primary",
        )

    monkeypatch.setattr(generators_artifacts, "_call_with_agent_system", fake_call)
    dossier = {"gate": "runtime_qc", "failing_files": ["src/main.ts"], "stderr_preview": "error TS2305"}
    decisions = [{"decision": "Fix exports", "selected_options": {"q1": "Fix exports"}}]

    research = asyncio.run(
        generators_artifacts.research_qc_blocker(
            mission_id="m-ser",
            language="typescript",
            dossier=dossier,
            feature_contract={"title": "Game", "acceptance_criteria": ["Builds cleanly"]},
            operator_decisions=decisions,
        )
    )
    assert research["source"] == "llm"
    assert research["needs_user_input"] is False

    escalation = asyncio.run(
        generators_artifacts.build_pm_qc_escalation(
            mission_id="m-ser",
            gate="runtime_qc",
            dossier=dossier,
            research=research,
            feature_contract={"title": "Game"},
        )
    )
    assert escalation["questions_structured"][0]["options"] == ["Fix exports", "Adjust scope"]

    prompt = prompts._build_codegen_prompt(
        mission_context={
            "mission_id": "m-ser",
            "runtime_qc_repair_context": {
                "attempt": 1,
                "max_attempts": 3,
                "failing_files": ["src/main.ts"],
                "related_files": ["src/hexAndCombat.ts"],
                "symbol_index_summary": "- src/hexAndCombat.ts | exports=[calc]",
                "research_diagnosis": research,
                "operator_decisions": decisions,
                "stderr_preview": "TS2305",
                "stdout_preview": "",
                "previous_code": "## FILE src/main.ts\nimport { executeCombat } from './hexAndCombat';",
            },
        },
        specialist_agent_id="AGENT-15-JAVASCRIPT",
        mission_contract={"contract_summary": "Game"},
        logicnodes=[],
        target_language="typescript",
        recommended_provider="gemini",
        recommended_model="gemini-4-argon",
    )
    assert "Approved Operator Decisions" in prompt
    assert "Cross-File Symbol Index" in prompt
    assert "Fix exports" in captured_prompts[0]

