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


def test_surgical_repair_partial_html_preserves_original_filename_and_metadata(
    monkeypatch,
) -> None:
    phases_build = importlib.import_module("orchestrator.mission_flow_v2.phases_build")
    bundle = (
        "## FILE index.html\n<canvas id='game'></canvas>\n"
        "## FILE js/game.js\nexport function start() { return 1; }\n"
    )
    repaired_partial = "## FILE index.html\n<canvas id='game' width='320'></canvas>\n"
    seen_qc_outputs: list[dict] = []

    async def _fake_run_qc(**kwargs):
        seen_qc_outputs.append(dict(kwargs["generated_output"]))
        if len(seen_qc_outputs) == 1:
            return {
                "verdict": "FAIL",
                "verified_scope_detail": "browser_smoke",
                "stderr_preview": "missing width",
                "stdout_preview": "",
                "exit_code": 1,
            }
        return {"verdict": "PASS", "verified_scope_detail": "browser_smoke"}

    async def _fake_codegen(**_kwargs):
        return {
            "source": "llm",
            "filename": "index.html",
            "generated_code": repaired_partial,
            "model_provider": "gemini",
            "model": "gemini-4-argon",
        }

    async def _fake_assess(**_kwargs):
        return {"summary": "passed", "verdict": "PASS"}

    async def _fake_pres(**_kwargs):
        return None

    fake_pkg = SimpleNamespace(
        generate_code_from_contract=_fake_codegen,
        storage=SimpleNamespace(
            insert_testdata_manifest=lambda *_a, **_k: None,
            insert_runtime_qc_report=lambda *_a, **_k: None,
            update_mission_metadata=lambda _s, mid, meta: SimpleNamespace(
                mission_id=mid, metadata=meta
            ),
        ),
        record_audit_event=lambda *_a, **_k: asyncio.sleep(0),
    )
    monkeypatch.setattr(phases_runtime, "_pkg", lambda: fake_pkg)
    monkeypatch.setattr(phases_runtime, "run_runtime_qc", _fake_run_qc)
    monkeypatch.setattr(phases_runtime, "generate_rqca_assessment", _fake_assess)
    monkeypatch.setattr(phases_runtime, "_evaluate_workspace_preservation", _fake_pres)
    monkeypatch.setattr(
        phases_runtime,
        "_retry_with_corrected_tests",
        lambda **kw: asyncio.sleep(0, result=kw["execution"]),
    )
    monkeypatch.setattr(phases_runtime, "_mission_context", lambda *_a, **_k: {})
    monkeypatch.setattr(
        "orchestrator.workspace.sync_generated_output_to_workspace",
        lambda *_a, **_k: None,
    )

    metadata = {
        "generated_output": {
            "source": "llm",
            "filename": "js/game.js",
            "language": "javascript",
            "generated_code": bundle,
            "dependencies": ["vitest"],
            "usage_example": "open index.html",
            "provisioning_manifest": {"schema_version": "provisioning_manifest.v1"},
        },
        "integration_tests": {"source": "llm", "test_code": "expect(true).toBe(true);"},
        "testdata_manifest": {"schema_version": "testdata_manifest.v1"},
        "mission_contract": {"contract_summary": "Game"},
    }
    mission = SimpleNamespace(
        mission_id="mission-repair",
        prompt="build",
        title="Game",
        requested_target_language="javascript",
        metadata=metadata,
    )
    settings = SimpleNamespace(
        rqca_agent_enabled=True,
        rqca_enforcement_enabled=True,
        runtime_qc_max_repair_attempts=2,
        visual_qc_enabled=False,
    )

    _, allowed, report = asyncio.run(
        phases_runtime._prepare_runtime_qc(
            app=None,
            settings=settings,
            mission=mission,
        )
    )
    assert allowed is True
    assert report["verdict"] == "PASS"
    assert len(seen_qc_outputs) == 2
    repaired_qc_input = seen_qc_outputs[1]
    assert repaired_qc_input["filename"] == "js/game.js"
    assert repaired_qc_input["dependencies"] == ["vitest"]
    assert repaired_qc_input["usage_example"] == "open index.html"
    assert repaired_qc_input["provisioning_manifest"] == {
        "schema_version": "provisioning_manifest.v1"
    }
    assert repaired_qc_input["code_length_chars"] == len(repaired_qc_input["generated_code"])
    assert "width='320'" in repaired_qc_input["generated_code"]
    assert "export function start()" in repaired_qc_input["generated_code"]
    assert callable(phases_build._record_specialist_generation_outcome)


def test_record_specialist_generation_outcome_computes_code_length_chars(
    monkeypatch,
) -> None:
    phases_build = importlib.import_module("orchestrator.mission_flow_v2.phases_build")
    monkeypatch.setattr(
        phases_runtime,
        "_send_beta_production_result",
        lambda **_k: asyncio.sleep(0),
    )
    metadata: dict = {}
    mission = SimpleNamespace(mission_id="mission-len", state="RUNNING")
    generated_output = {
        "source": "llm",
        "filename": "index.html",
        "language": "javascript",
        "generated_code": "## FILE index.html\n<h1>Hi</h1>\n",
        "files": [{"path": "index.html"}],
    }
    asyncio.run(
        phases_build._record_specialist_generation_outcome(
            mission=mission,
            mission_id="mission-len",
            metadata=metadata,
            settings=SimpleNamespace(environment="development", mission_fallback_policy="auto"),
            generated_output=generated_output,
            specialist_agent_id="AGENT-12-JS",
            pod_manager_agent_id="AGENT-01-PODA",
            target_lang="javascript",
            port_source_logicnodes=[],
        )
    )
    events = [
        e for e in metadata.get("chain_trace", [])
        if e.get("event_type") == "GENERATED_OUTPUT_CREATED"
    ]
    assert len(events) == 1
    assert events[0]["details"]["code_length_chars"] == len(generated_output["generated_code"])


def test_normalizer_skips_test_and_config_filenames_for_primary_source() -> None:
    normalizers = importlib.import_module("orchestrator.llm_delegation.normalizers")
    ts_res = normalizers._normalize_codegen_result(
        {
            "filename": "test_sum_integers.test.ts",
            "language": "typescript",
            "files": [
                {"path": "package.json", "content": '{"name": "sum"}'},
                {"path": "src/sum_integers.ts", "content": "export function sum(s: string) { return 0; }\n"},
                {"path": "test/sum_integers.test.ts", "content": "import { sum } from '../src/sum_integers';\n"},
            ],
        },
        specialist_agent_id="AGENT-15-JAVASCRIPT",
        target_language="typescript",
        provider="gemini",
        model="gemini-4-argon",
        route="primary",
    )
    assert ts_res is not None
    assert ts_res["filename"] == "sum_integers.ts"

    kt_res = normalizers._normalize_codegen_result(
        {
            "filename": "src/test/kotlin/SumIntegersTest.kt",
            "language": "kotlin",
            "files": [
                {"path": "build.gradle.kts", "content": "plugins { kotlin(\"jvm\") }\n"},
                {"path": "src/main/kotlin/SumIntegers.kt", "content": "fun sum(s: String): Long = 0L\n"},
                {"path": "src/test/kotlin/SumIntegersTest.kt", "content": "class SumIntegersTest {}\n"},
            ],
        },
        specialist_agent_id="AGENT-29-KOTLIN",
        target_language="kotlin",
        provider="gemini",
        model="gemini-4-argon",
        route="primary",
    )
    assert kt_res is not None
    assert kt_res["filename"] == "SumIntegers.kt"


def test_go_resolve_test_command_uses_build_not_go_test() -> None:
    rqca_agent = importlib.import_module("orchestrator.rqca_agent")
    cmd = rqca_agent._resolve_test_command(
        filename="main.go",
        test_filename="test_main.go",
        language="go",
        settings=SimpleNamespace(rqca_test_command_template="", sandbox_vendored_test_images_enabled=True),
    )
    assert cmd == "/opt/factory/run-tests /workspace/main.go test_main.go"
    disabled_cmd = rqca_agent._resolve_test_command(
        filename="main.go",
        test_filename="test_main.go",
        language="go",
        settings=SimpleNamespace(rqca_test_command_template="", sandbox_vendored_test_images_enabled=False),
    )
    assert disabled_cmd is None


def test_sliced_codegen_preserves_primary_source_filename(monkeypatch) -> None:
    phases_build = importlib.import_module("orchestrator.mission_flow_v2.phases_build")
    workspace = importlib.import_module("orchestrator.workspace")
    sliced_exec = importlib.import_module("orchestrator.sliced_execution")

    monkeypatch.setattr(workspace, "ensure_mission_workspace", lambda *a, **kw: None)

    async def _no_kc(**_kw):
        return ""

    monkeypatch.setattr(phases_build, "_knowledge_context_for", _no_kc)
    monkeypatch.setattr(phases_build, "_aim_prompt_summary", lambda _m: {})

    calls = {"n": 0}

    async def _fake_codegen(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return {
                "filename": "sum_integers.ts",
                "code": "## FILE sum_integers.ts\nexport function sum(s: string) { return 0; }\n",
                "source": "llm",
            }
        return {
            "filename": "sum_integers.test.ts",
            "code": "## FILE sum_integers.test.ts\nimport { sum } from './sum_integers';\n",
            "source": "llm",
        }

    pkg = phases_build._pkg()
    monkeypatch.setattr(pkg, "generate_code_from_contract", _fake_codegen)

    async def _fake_execute_slices(*, codegen_fn, metadata, **_kw):
        await codegen_fn(
            slice_spec={"id": "s1", "files": ["sum_integers.ts"]},
            context_pack={},
            ws=None,
            metadata=metadata,
        )
        await codegen_fn(
            slice_spec={"id": "s2", "files": ["sum_integers.test.ts"]},
            context_pack={},
            ws=None,
            metadata=metadata,
        )
        return {"slices_completed": ["s1", "s2"]}

    monkeypatch.setattr(sliced_exec, "execute_mission_slices", _fake_execute_slices)

    metadata: dict = {}
    mission = SimpleNamespace(
        mission_id="mission-slice-ts",
        title="sum_integers",
        prompt="sum integers",
        requested_target_language="typescript",
        state="RUNNING",
    )
    out, paused = asyncio.run(
        phases_build._execute_sliced_specialist_codegen(
            mission=mission,
            mission_id="mission-slice-ts",
            metadata=metadata,
            settings=SimpleNamespace(environment="development"),
            mission_contract={},
            normalized_plan={},
            specialist_agent_id="AGENT-15-JAVASCRIPT",
            target_lang="typescript",
            port_source_logicnodes=[],
        )
    )
    assert paused is False
    assert out is not None
    assert out["filename"] == "sum_integers.ts"
    assert [f["path"] for f in out["files"]] == ["sum_integers.ts", "sum_integers.test.ts"]


def test_primary_source_filename_prefers_cli_entrypoint_over_helper() -> None:
    file_tree = importlib.import_module("orchestrator.file_tree")
    files = [
        {"path": "package.json", "content": '{"type": "module"}'},
        {"path": "src/sum.ts", "content": "export function sum(s: string) { return 0; }\n"},
        {
            "path": "src/sum_integers.ts",
            "content": (
                "import { fileURLToPath } from 'node:url';\n"
                "import * as fs from 'node:fs';\n"
                "const text = fs.readFileSync(0, 'utf8');\n"
                "if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) console.log(0);\n"
            ),
        },
        {"path": "test/sum.test.ts", "content": "import { expect, it } from 'vitest';\n"},
    ]
    assert file_tree.primary_source_filename(files, "typescript", "sum.test.ts") == "sum_integers.ts"


def test_file_tree_skips_native_build_configs_and_ranks_tier23_entrypoints() -> None:
    file_tree = importlib.import_module("orchestrator.file_tree")

    for cfg in ("Makefile", "CMakeLists.txt", "build.zig", "dune-project", "sum.cabal"):
        assert file_tree.is_test_or_config_path(cfg) is True

    # C / C++: Makefile skipped and `int main` beats library file
    c_files = [
        {"path": "Makefile", "content": "all:\n\tgcc main.c sum.c\n"},
        {"path": "sum.c", "content": "int add(int a, int b) { return a + b; }\n"},
        {"path": "main.c", "content": "#include <stdio.h>\nint main(void) { return 0; }\n"},
        {"path": "test_sum.c", "content": "int main(void) { return 0; }\n"},
    ]
    assert file_tree.resolve_primary_filename(c_files, "c", "Makefile", "generated.c") == "main.c"

    cpp_files = [
        {"path": "Makefile", "content": "all:\n\tg++ main.cpp sum.cpp\n"},
        {"path": "sum.cpp", "content": "int add(int a, int b) { return a + b; }\n"},
        {"path": "main.cpp", "content": "#include <iostream>\nint main() { return 0; }\n"},
        {"path": "test_sum.cpp", "content": "int main() { return 0; }\n"},
    ]
    assert file_tree.resolve_primary_filename(cpp_files, "cpp", "Makefile", "generated.cpp") == "main.cpp"

    # Haskell: Main module replaces SumIntegers library even if LLM chose SumIntegers.hs
    hs_files = [
        {"path": "SumIntegers.hs", "content": "module SumIntegers where\nf x = x\n"},
        {
            "path": "sum_integers.hs",
            "content": "module Main (main) where\nmain :: IO ()\nmain = getContents >>= print\n",
        },
        {"path": "sum_integers_test.hs", "content": "module Main (main) where\nmain = pure ()\n"},
    ]
    assert (
        file_tree.resolve_primary_filename(hs_files, "haskell", "SumIntegers.hs", "generated.hs")
        == "sum_integers.hs"
    )

    # OCaml: CLI `let () =` + `input stdin` replaces helper `sum_lib.ml`
    ml_files = [
        {"path": "sum_lib.ml", "content": "let add a b = a + b\n"},
        {
            "path": "sum_integers.ml",
            "content": "let () = let _ = input stdin in print_newline ()\n",
        },
        {"path": "test_sum_integers.ml", "content": "let () = assert true\n"},
    ]
    assert (
        file_tree.resolve_primary_filename(ml_files, "ocaml", "sum_lib.ml", "generated.ml")
        == "sum_integers.ml"
    )

    # Mathematica: executable .wls script replaces .wl package
    wl_files = [
        {"path": "SumIntegers.wl", "content": 'BeginPackage["SumIntegers`"];\nEndPackage[];\n'},
        {
            "path": "sum_integers.wls",
            "content": 'lines = ReadList["/dev/stdin", String];\nWriteString["stdout", "0\\n"];\nExit[0];\n',
        },
        {"path": "test_sum_integers.wls", "content": 'Exit[0];\n'},
    ]
    assert (
        file_tree.resolve_primary_filename(
            wl_files, "mathematica", "SumIntegers.wl", "generated.mathematica"
        )
        == "sum_integers.wls"
    )

    assert file_tree.is_test_or_config_path("TestMain.hs") is True
    assert file_tree.is_test_or_config_path("testimonial.py") is False
    cabal_hs_files = [
        {"path": "sum-integers.cabal", "content": "name: sum-integers\n"},
        {"path": "src/SumIntegers.hs", "content": "module SumIntegers where\nf x = x\n"},
        {"path": "app/Main.hs", "content": "module Main (main) where\nmain :: IO ()\nmain = pure ()\n"},
        {"path": "test/TestMain.hs", "content": "module Main (main) where\nmain :: IO ()\nmain = pure ()\n"},
    ]
    assert (
        file_tree.resolve_primary_filename(
            cabal_hs_files, "haskell", "TestMain.hs", "generated.haskell"
        )
        == "Main.hs"
    )


