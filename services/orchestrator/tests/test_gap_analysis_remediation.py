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
