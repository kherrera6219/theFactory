"""Adversarial regression tests covering every item in Astra's and Gemini's v2.4.0 gap analyses."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from orchestrator.dependency_provisioner import _is_vendored_satisfaction
from orchestrator.equivalence_verifier import attach_behavioural_report
from orchestrator.expanded_roles import run_independent_requirement_validation
from orchestrator.llm_delegation.config import (
    clear_mission_terminal,
    current_mission_id,
    is_mission_terminal,
    mark_mission_terminal,
)
from orchestrator.llm_delegation.providers import _call_provider
from orchestrator.port_coordinator import (
    _POD_MANAGER_BY_LANGUAGE,
    _SPECIALIST_BY_LANGUAGE,
    _detect_source_language_from_bundle,
)
from orchestrator.rqca_agent import run_typescript_compile_check
from orchestrator.workspace import (
    MissionWorkspace,
    _is_synthetic_generated_placeholder,
    sync_generated_output_to_workspace,
)


def test_gap01_imported_customer_files_never_deleted(tmp_path: Path) -> None:
    # Real source/config extensions MUST NOT be treated as synthetic placeholders.
    assert not _is_synthetic_generated_placeholder("generated.go")
    assert not _is_synthetic_generated_placeholder("generated.ts")
    assert not _is_synthetic_generated_placeholder("generated.json")
    assert not _is_synthetic_generated_placeholder("generated.py")
    assert not _is_synthetic_generated_placeholder("generated.js")
    assert _is_synthetic_generated_placeholder("generated.typescript")

    ws = MissionWorkspace.create_from_files(
        {
            "generated.go": "package main\n",
            "generated.ts": "export const x = 1;\n",
            "generated.json": '{"ok": true}\n',
            "generated.typescript": "// customer baseline file\n",
            "normal.ts": "export const y = 2;\n",
        },
        workspace_id="ws-gap01",
        display_name="gap01",
        settings=SimpleNamespace(workspace_root=str(tmp_path)),
    )
    ws.branch("m-gap01")
    metadata: dict = {
        "workspace": {
            "workspace_id": ws.workspace_id,
            "branch": ws.branch_name,
            "base_commit": ws.base_commit,
        }
    }
    sync_generated_output_to_workspace(
        "m-gap01",
        metadata,
        {
            "files": [
                {"path": "src/new_file.ts", "content": "export const z = 3;\n"},
                {"path": "src/other.ts", "content": "export const w = 4;\n"},
            ]
        },
        settings=SimpleNamespace(workspace_root=str(tmp_path)),
    )
    # Every baseline file — including generated.typescript if it came from baseline — survives!
    for keep in ("generated.go", "generated.ts", "generated.json", "generated.typescript", "normal.ts"):
        assert (ws.workspace_dir / keep).exists(), f"{keep} was wrongly deleted"

    # A non-baseline synthetic placeholder created later IS cleaned up safely.
    (ws.workspace_dir / "generated.python").write_text("temp", encoding="utf-8")
    sync_generated_output_to_workspace(
        "m-gap01",
        metadata,
        {"files": [{"path": "src/new_file.ts", "content": "export const z = 5;\n"}]},
        settings=SimpleNamespace(workspace_root=str(tmp_path)),
    )
    assert not (ws.workspace_dir / "generated.python").exists()
    assert (ws.workspace_dir / "generated.go").exists()


def test_gap02_agent60_rejects_untested_and_readme_only_requirements() -> None:
    # 1. Zero acceptance criteria MUST NOT return PASS.
    empty = run_independent_requirement_validation(
        mission_id="m-empty",
        generated_output={"files": [{"path": "src/a.ts", "content": "export const a = 1;"}]},
        feature_contract={"acceptance_criteria": []},
        runtime_qc_report={"passed": True, "verified_scope_detail": "tests"},
    )
    assert empty["verdict"] == "NOT_EXECUTED"
    assert empty["passed"] is False

    # 2. 20-seed AI testing requirement + browser-smoke-only PASS MUST NOT be verified.
    smoke_only = run_independent_requirement_validation(
        mission_id="m-smoke",
        generated_output={
            "files": [
                {"path": "src/ai.ts", "content": "export function runSoak() {}"},
                {"path": "tests/aiSoak.test.ts", "content": "test('20 seed ai soak matches', () => {});"},
            ]
        },
        feature_contract={"acceptance_criteria": ["20-seed AI soak testing completes with zero crashes"]},
        runtime_qc_report={"passed": True, "verified_scope_detail": "browser-smoke"},
    )
    assert smoke_only["passed"] is False
    assert smoke_only["matrix"][0]["status"] == "unverified"

    # 3. Matching keywords in README.md MUST NOT satisfy implementation requirement.
    readme_only = run_independent_requirement_validation(
        mission_id="m-readme",
        generated_output={
            "files": [
                {"path": "README.md", "content": "Supports ledger imports and reconciliation exports cleanly."},
                {"path": "src/index.ts", "content": "console.log('hello');"},
            ]
        },
        feature_contract={"acceptance_criteria": ["Ledger imports and reconciliation exports"]},
        runtime_qc_report={"passed": True, "verified_scope_detail": "tests"},
    )
    assert readme_only["passed"] is False
    assert readme_only["matrix"][0]["status"] == "unverified"

    # 4. All 21 acceptance criteria MUST be evaluated (no [:20] cap).
    all_21 = [f"Implement module_{i} behavior cleanly" for i in range(1, 22)]
    res_21 = run_independent_requirement_validation(
        mission_id="m-21",
        generated_output={"files": [{"path": "src/index.ts", "content": "export const x = 1;"}]},
        feature_contract={"acceptance_criteria": all_21},
    )
    assert res_21["total_requirements"] == 21
    assert len(res_21["matrix"]) == 21


def test_gap03_port_legacy_language_detection_matches_pod_e() -> None:
    cases = [
        (None, "Port this COBOL payroll system to Go", "cobol"),
        (None, "Modernize our Delphi desktop application to C#", "pascal"),
        (None, "Translate Fortran numerical solver to Python", "fortran"),
        (None, "Migrate legacy VB6 billing app to TypeScript", "vb"),
        (None, "Port Java backend service to Go", "java"),
        (None, "Port C++ engine to Rust", "cpp"),
        (None, "Port C# console app to Go", "csharp"),
        (None, "Port Go CLI tool to Rust", "go"),
        ("## FILE payroll.cob\nIDENTIFICATION DIVISION.\n", "Port to Python", "cobol"),
        ("## FILE billing.vb\nOption Explicit\n", "Port to TypeScript", "vb"),
        ("## FILE ledger.pas\nunit Ledger;\n", "Port to C#", "pascal"),
        ("## FILE solver.f90\nPROGRAM SOLVER\n", "Port to Python", "fortran"),
    ]
    for src, prompt, expected in cases:
        got = _detect_source_language_from_bundle(src, prompt)
        assert got == expected, f"prompt={prompt!r}: expected {expected}, got {got}"
        assert expected in _POD_MANAGER_BY_LANGUAGE
        assert expected in _SPECIALIST_BY_LANGUAGE


def test_gap04_run_typescript_compile_check_never_turns_unavailable_into_pass() -> None:
    with (
        patch("orchestrator.rqca_agent._vendored_test_runtime", return_value={"image": "img"}),
        patch("orchestrator.rqca_agent._check_docker_available", new=AsyncMock(return_value=False)),
    ):
        res = asyncio.run(
            run_typescript_compile_check(
                mission_id="m-nodocker",
                generated_output={
                    "filename": "vite.config.ts",
                    "language": "typescript",
                    "generated_code": (
                        "## FILE tsconfig.json\n{}\n"
                        "## FILE src/a.ts\nexport const a=1;\n"
                        "## FILE src/b.ts\nexport const b=2;\n"
                    ),
                },
                language="typescript",
                settings=SimpleNamespace(docker_bin="docker"),
            )
        )
    assert res["status"] == "BLOCKED"
    assert res["reason"] == "docker_unavailable"

    non_ts = asyncio.run(
        run_typescript_compile_check(
            mission_id="m-py",
            generated_output={"generated_code": "print(1)", "language": "python"},
            language="python",
            settings=SimpleNamespace(docker_bin="docker"),
        )
    )
    assert non_ts["status"] == "NOT_EXECUTED"


def test_gap05_failed_behavioural_never_reports_overall_passed() -> None:
    base = {"status": "passed", "passed": True, "blocking": False, "risk_level": "low", "findings": []}
    out = attach_behavioural_report(
        base,
        {"status": "failed", "findings": ["vector 1 mismatch"]},
        enforce=False,
    )
    assert out["passed"] is False
    assert out["status"] == "failed"
    assert out["risk_level"] == "high"
    assert out["behavioural_evidence_state"] == "failed"

    out_enforced = attach_behavioural_report(
        base,
        {"status": "failed", "findings": ["vector 1 mismatch"]},
        enforce=True,
    )
    assert out_enforced["blocking"] is True
    assert out_enforced["status"] == "blocked"
    assert out_enforced["blocked_by"] == "behavioural"


def test_extra3_terminal_mission_aborts_outbound_llm_call() -> None:
    mid = "m-term-abort-test"
    mark_mission_terminal(mid)
    try:
        assert is_mission_terminal(mid)
        tok = current_mission_id.set(mid)
        try:
            with patch("orchestrator.llm_delegation._call_gemini", new=AsyncMock(side_effect=AssertionError("must not call provider"))):
                res = asyncio.run(
                    _call_provider(
                        provider="gemini",
                        model="gemini-4-neon",
                        prompt="hello",
                        call_context="repair",
                    )
                )
            assert res is None
        finally:
            current_mission_id.reset(tok)
    finally:
        clear_mission_terminal(mid)
        assert not is_mission_terminal(mid)


def test_gap06_node_vendored_packages_and_visual_qc_nodepaths() -> None:
    for pkg in ("vitest", "esbuild", "jsdom", "typescript"):
        assert _is_vendored_satisfaction(pkg, "typescript")
        assert _is_vendored_satisfaction(pkg, "javascript")
    visual_qc_script = Path("deploy/sandbox-images/browser/visual-qc").read_text(encoding="utf-8")
    assert "'/deps/node_modules'" in visual_qc_script
    assert "nodePaths" in visual_qc_script


def test_library_without_cli_entrypoint_detection() -> None:
    from orchestrator.equivalence_execution import _is_library_without_cli_entrypoint

    assert _is_library_without_cli_entrypoint(
        "java",
        "package com.example.legacy;\npublic class LedgerCalc { public int add(int a) { return a; } }",
        {"pom.xml": "<project/>"},
        {"src/test/java/com/example/legacy/LedgerCalcTest.java": "class LedgerCalcTest {}"},
    )
    assert _is_library_without_cli_entrypoint(
        "php",
        "<?php\nnamespace App;\nclass InvoiceCalc {}",
        {"composer.json": "{}"},
        {"tests/InvoiceCalcTest.php": "<?php class InvoiceCalcTest {}"},
    )
    assert _is_library_without_cli_entrypoint(
        "c",
        '#include "strbuf.h"\nvoid strbuf_append(void) {}',
        {"Makefile": "test:\n\tcc test.c", "strbuf.h": "void strbuf_append(void);"},
        {"tests/test_strbuf.c": "int main() { return 0; }"},
    )
    assert _is_library_without_cli_entrypoint(
        "csharp",
        "namespace LegacyCsv { public class CsvParser {} }",
        {"LegacyCsv.csproj": "<Project/>"},
        {"CsvParserTests.cs": "public class CsvParserTests {}"},
    )
    assert not _is_library_without_cli_entrypoint(
        "go",
        "package main\nfunc main() {}",
        {"go.mod": "module metricscli\n"},
        {"internal/cli/runner.go": "package cli\nfunc Run() {}"},
    )


def test_stage_equivalence_workspace_preserves_nested_tree_without_flat_collision(
    tmp_path: Path,
) -> None:
    from orchestrator.equivalence_execution import _stage_equivalence_workspace

    _stage_equivalence_workspace(
        tmpdir=str(tmp_path),
        artifact_filename="main.go",
        primary="package main\nfunc main() {}\n",
        siblings={
            "go.mod": "module metricscli\n",
            "runner.go": "package cli // flat collision copy\n",
        },
        reserved_names={"main.go"},
        bundle_tree={
            "internal/cli/runner.go": "package cli\nfunc Run() {}\n",
            "internal/metrics/aggregator.go": "package metrics\n",
        },
        suppress_flat_tree_duplicates=True,
    )
    assert (tmp_path / "go.mod").is_file()
    assert (tmp_path / "main.go").is_file()
    assert (tmp_path / "internal" / "cli" / "runner.go").is_file()
    assert (tmp_path / "internal" / "metrics" / "aggregator.go").is_file()
    assert not (tmp_path / "runner.go").exists()


def test_iter_output_files_falls_back_to_generated_code_and_pascalcase_tests() -> None:
    from orchestrator.expanded_roles import _iter_output_files

    files = _iter_output_files(
        {
            "files": [{"path": "CsvParser.cs"}, {"path": "CsvParserTests.cs"}],
            "generated_code": (
                "## FILE CsvParser.cs\n"
                "public class CsvParser { public string ParseLine(string s) => s; }\n"
                "## FILE CsvParserTests.cs\n"
                "public class CsvParserTests { public void ParseLineWorks() {} }\n"
            ),
        }
    )
    assert len(files) == 2
    assert files[0][0] == "CsvParser.cs"
    assert "class CsvParser" in files[0][1]

    report = run_independent_requirement_validation(
        mission_id="m-cs-lib",
        generated_output={
            "files": [{"path": "CsvParser.cs"}, {"path": "CsvParserTests.cs"}],
            "generated_code": (
                "## FILE CsvParser.cs\n"
                "public class CsvParser { public string ParseLine(string s) => s; }\n"
                "## FILE CsvParserTests.cs\n"
                "public class CsvParserTests { public void ParseLineWorks() {} }\n"
            ),
        },
        feature_contract={
            "acceptance_criteria": [
                "CsvParserTests ParseLineWorks unit test passes for CsvParser."
            ]
        },
        runtime_qc_report={"passed": True, "verified_scope_detail": "tests"},
    )
    # Discovering a test method in the bundle is not execution evidence.
    assert report["verdict"] == "WARN"
    assert report["verified_count"] == 0


def test_codegen_stable_prefix_is_identical_across_slices_with_imported_source() -> None:
    from orchestrator.llm_delegation.prompts import _build_codegen_prompt_parts

    baseline_src = "## FILE app.py\ndef hello():\n    return 'world'\n"
    aim = {"primary_language": "python", "frameworks": ["flask"], "entrypoints": ["app.py"]}
    contract = {"contract_summary": "Extend Flask app", "acceptance_criteria": ["GET /health"]}

    sp1, dp1 = _build_codegen_prompt_parts(
        mission_context={
            "imported_source_code": baseline_src,
            "active_slice": {"id": "s1", "title": "Slice 1", "files": ["app.py"]},
            "context_pack": {
                "aim_excerpt": aim,
                "target_files": [{"path": "app.py", "content": "print('slice1')"}],
            },
        },
        mission_contract=contract,
        logicnodes=[],
        target_language="python",
        specialist_agent_id="AGENT-14-PYTHON",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    sp2, dp2 = _build_codegen_prompt_parts(
        mission_context={
            "imported_source_code": baseline_src,
            "active_slice": {"id": "s2", "title": "Slice 2", "files": ["test_app.py"]},
            "context_pack": {
                "aim_excerpt": aim,
                "target_files": [{"path": "test_app.py", "content": "assert True"}],
            },
        },
        mission_contract=contract,
        logicnodes=[],
        target_language="python",
        specialist_agent_id="AGENT-14-PYTHON",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    assert sp1 == sp2
    assert "def hello():" in sp1
    assert "flask" in sp1.lower()
    assert "slice1" in dp1
    assert "assert True" in dp2
    assert "Workspace Application Intelligence Map" not in dp1
    assert "Workspace Application Intelligence Map" not in dp2


def test_codegen_stable_prefix_source_code_fallback_matches_imported_source() -> None:
    from orchestrator.llm_delegation.prompts import _build_codegen_prompt_parts

    baseline_src = "## FILE main.go\npackage main\nfunc main() {}\n"
    contract = {"contract_summary": "Port CLI", "acceptance_criteria": ["exits 0"]}
    sp_imported, _ = _build_codegen_prompt_parts(
        mission_context={"imported_source_code": baseline_src},
        mission_contract=contract,
        logicnodes=[],
        target_language="go",
        specialist_agent_id="AGENT-19-GO",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    sp_fallback, _ = _build_codegen_prompt_parts(
        mission_context={"source_code": baseline_src},
        mission_contract=contract,
        logicnodes=[],
        target_language="go",
        specialist_agent_id="AGENT-19-GO",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    assert sp_imported == sp_fallback
    assert "func main() {}" in sp_fallback


def test_sliced_codegen_uses_consistent_mission_thinking_level_and_compact_source(
    monkeypatch,
) -> None:
    from datetime import UTC, datetime
    from types import SimpleNamespace

    import orchestrator.mission_flow_v2 as mf2
    import orchestrator.sliced_execution as sliced_mod
    import orchestrator.workspace as workspace_mod
    from orchestrator.llm_delegation.config import current_thinking_level
    from orchestrator.mission_flow_v2 import phases_build
    from orchestrator.models import DataClassification, MissionRecord, MissionState

    observed: list[tuple[str | None, bool]] = []

    async def _fake_codegen(*, mission_context, **_kwargs):
        observed.append(
            (current_thinking_level.get(), "imported_source_code" in mission_context)
        )
        slice_files = (mission_context.get("active_slice") or {}).get("files") or ["a.ts"]
        fname = slice_files[0]
        if fname.endswith(".json"):
            body = '{"name": "t"}\n'
        elif fname.endswith(".md"):
            body = "# Docs\n"
        else:
            body = "export const x = 1;\n"
        return {
            "code": f"## FILE {fname}\n{body}",
            "filename": fname,
            "source": "llm",
        }

    async def _fake_exec(*, codegen_fn, metadata, **_kwargs):
        await codegen_fn(
            slice_spec={"id": "s1", "title": "Config", "files": ["package.json"]},
            context_pack={"target_files": []},
            ws=None,
            metadata=metadata,
        )
        await codegen_fn(
            slice_spec={"id": "s2", "title": "Docs", "files": ["README.md"]},
            context_pack={"target_files": []},
            ws=None,
            metadata=metadata,
        )
        await codegen_fn(
            slice_spec={"id": "s3", "title": "Engine", "files": ["src/engine/Combat.ts"]},
            context_pack={"target_files": []},
            ws=None,
            metadata=metadata,
        )
        return {"slices_completed": ["s1", "s2", "s3"]}

    monkeypatch.setattr(mf2, "generate_code_from_contract", _fake_codegen)
    monkeypatch.setattr(sliced_mod, "execute_mission_slices", _fake_exec)
    monkeypatch.setattr(workspace_mod, "ensure_mission_workspace", lambda *_a, **_k: None)
    monkeypatch.setattr(phases_build.knowledge_lake, "get_language_context", lambda **_k: "")

    mission = MissionRecord(
        mission_id="m-think-consistent",
        prompt="Build tactical engine",
        requested_target_language="typescript",
        data_classification=DataClassification.tier_1_internal,
        state=MissionState.specialist_assigned,
        metadata={},
        created_at=datetime.now(UTC),
    )
    metadata = {"source_code": "## FILE src/app.ts\nexport const ok = true;\n"}
    asyncio.run(
        phases_build._execute_sliced_specialist_codegen(
            mission=mission,
            mission_id="m-think-consistent",
            metadata=metadata,
            settings=SimpleNamespace(max_parallel_slice_workers=1),
            mission_contract={"title": "Tactical"},
            normalized_plan={"deliverables": ["package.json", "README.md", "src/engine/Combat.ts"]},
            specialist_agent_id="AGENT-15-JAVASCRIPT",
            target_lang="typescript",
            port_source_logicnodes=None,
        )
    )
    assert observed == [("high", True), ("high", True), ("high", True)]
