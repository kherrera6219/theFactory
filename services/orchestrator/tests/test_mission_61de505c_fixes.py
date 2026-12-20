"""Regression tests for all 6 root-cause fixes uncovered by mission-61de505c."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from orchestrator.llm_delegation.prompts import (
    _build_codegen_prompt,
    _build_codegen_prompt_parts,
)
from orchestrator.llm_delegation.providers import (
    _call_gemini,
    _call_with_agent_system,
    _extract_gemini_cached_tokens,
)
from orchestrator.mission_flow_v2.phases_build import (
    _earlier_slice_files_for_prompt,
    _should_direct_parallel_slice,
)
from orchestrator.rqca_agent import (
    _TS_COMPILE_CHECK_COMMAND,
    _extract_stubbed_deps_from_stderr,
    _maybe_typescript_compile_check,
)
from orchestrator.rqca_repair import (
    build_qc_research_dossier,
    build_surgical_repair_context,
    count_diagnostic_errors,
    execution_error_count,
    summarize_diagnostics,
)
from orchestrator.sliced_execution import execute_mission_slices
from orchestrator.workspace import MissionWorkspace, sync_generated_output_to_workspace


def test_earlier_slice_files_includes_types_dir_verbatim_first() -> None:
    files = {
        "src/engine/bigImpl.ts": "export const big = 1;\n" * 1000,
        "src/types/content.ts": "export type FactionId = 'ash' | 'sylvan';\n",
        "types/top.ts": "export interface TopContract { ok: boolean; }\n",
        "src/types/game.ts": "export interface GameState { turn: number; }\n",
        "package.json": '{"name": "game", "dependencies": {"phaser": "^3.87.0"}}',
    }
    selected = _earlier_slice_files_for_prompt(files, exclude=set())
    assert selected["src/types/content.ts"] == files["src/types/content.ts"]
    assert selected["src/types/game.ts"] == files["src/types/game.ts"]
    assert selected["types/top.ts"] == files["types/top.ts"]
    assert selected["package.json"] == files["package.json"]
    # Big implementation file is summarized, not dumped verbatim
    assert "src/engine/bigImpl.ts" not in selected
    assert "__earlier_slices_symbol_index__" in selected


def test_should_direct_parallel_slice_classifies_heavy_vs_lightweight() -> None:
    assert _should_direct_parallel_slice(
        ["src/engine/combat.ts", "src/engine/spells.ts", "src/engine/evolution.ts"],
        "typescript",
    )
    assert not _should_direct_parallel_slice(
        ["package.json", "tsconfig.json", "vite.config.ts", "index.html"],
        "typescript",
    )
    assert not _should_direct_parallel_slice(
        ["src/types/game.ts", "src/types/content.ts", "src/types/save.ts"],
        "typescript",
    )
    assert not _should_direct_parallel_slice(
        ["README.md", "docs/ARCH.md", "docs/MANUAL.md"],
        "typescript",
    )
    assert not _should_direct_parallel_slice(
        ["src/engine/combat.ts", "src/engine/spells.ts"],
        "typescript",
    )


def test_ts_compile_check_command_links_deps_and_stubs_external_packages() -> None:
    assert "/deps/node_modules" in _TS_COMPILE_CHECK_COMMAND
    assert "__thefactory_external_deps.d.ts" in _TS_COMPILE_CHECK_COMMAND
    assert "__thefactory_tsconfig.json" in _TS_COMPILE_CHECK_COMMAND
    assert "__THEFACTORY_STUBBED_DEPS__=" in _TS_COMPILE_CHECK_COMMAND
    assert "declare module" in _TS_COMPILE_CHECK_COMMAND
    assert "@types/" in _TS_COMPILE_CHECK_COMMAND

    cleaned, deps = _extract_stubbed_deps_from_stderr(
        "__THEFACTORY_STUBBED_DEPS__=electron,phaser,vite\nsome real stderr\n"
    )
    assert deps == ["electron", "phaser", "vite"]
    assert cleaned == "some real stderr"


def test_maybe_typescript_compile_check_marks_external_stubs_honestly() -> None:
    async def fake_exec(**kwargs):
        return {
            "execution_type": "docker_live",
            "exit_code": 2,
            "verdict": "FAIL",
            "external_deps_stubbed": ["phaser", "vite"],
            "diagnostic_error_count": 42,
        }

    with (
        patch("orchestrator.rqca_agent._vendored_test_runtime", return_value={"image": "img"}),
        patch("orchestrator.rqca_agent._check_docker_available", new=AsyncMock(return_value=True)),
        patch("orchestrator.rqca_agent._execute_in_sandbox", side_effect=fake_exec),
    ):
        res = asyncio.run(
            _maybe_typescript_compile_check(
                mission_id="m-stub",
                generated_output={
                    "filename": "vite.config.ts",
                    "language": "typescript",
                    "generated_code": (
                        "## FILE tsconfig.json\n{\"include\":[\"src\"]}\n"
                        "## FILE src/a.ts\nexport const a = 1;\n"
                        "## FILE src/b.ts\nexport const b = 2;\n"
                    ),
                },
                language="typescript",
                settings=SimpleNamespace(docker_bin="docker"),
            )
        )
    assert res is not None
    assert res["verified_scope_detail"] == "typecheck_with_external_stubs"
    assert res["external_deps_stubbed"] == ["phaser", "vite"]
    assert "not proven" in str(res["not_exercised_note"])


def test_summarize_diagnostics_counts_full_untruncated_errors() -> None:
    # Build >10,000 chars of TS diagnostics (well past any 2k/6k preview slice).
    lines = [f"src/scenes/BattleScene.ts({i},1): error TS2339: prop_{i} missing." for i in range(1, 201)]
    lines += [f"src/data/creatures.ts({i},1): error TS2322: bad_{i}." for i in range(1, 133)]
    full_stdout = "\n".join(lines)
    assert len(full_stdout) > 10_000
    summary = summarize_diagnostics("", full_stdout, exit_code=2)
    assert summary["error_count"] == 332
    assert summary["errors_by_file"]["src/scenes/BattleScene.ts"] == 200
    assert summary["errors_by_file"]["src/data/creatures.ts"] == 132
    # execution_error_count prefers untruncated diagnostic_error_count over preview
    assert execution_error_count({"diagnostic_error_count": 332, "stdout_preview": full_stdout[:500]}) == 332
    assert execution_error_count({"stdout_preview": full_stdout[:500], "exit_code": 2}) < 20


def test_execute_mission_slices_records_explicit_wave_gate_verdicts() -> None:
    async def fake_codegen(*, slice_spec, context_pack, ws, metadata):
        return {"files": {slice_spec["files"][0]: "export const ok = 1;\n"}}

    async def gate_pass(**kwargs):
        return {"status": "PASS", "error_count_before": 0, "error_count_after": 0}

    async def gate_fail(**kwargs):
        return {"status": "FAIL", "error_count_before": 12, "error_count_after": 7}

    async def gate_boom(**kwargs):
        raise RuntimeError("sandbox crashed")

    # PASS
    m1 = {"mission_charter": {"slices": [
        {"id": "s1", "title": "S1", "files": ["src/a.ts"], "depends_on": []},
        {"id": "s2", "title": "S2", "files": ["src/b.ts"], "depends_on": ["s1"]},
    ]}}
    asyncio.run(execute_mission_slices(mission_id="m1", metadata=m1, codegen_fn=fake_codegen, wave_gate_fn=gate_pass, max_parallel_workers=2))
    assert m1["slice_wave_gates"][0]["status"] == "PASS"

    # FAIL
    m2 = {"mission_charter": {"slices": [
        {"id": "s1", "title": "S1", "files": ["src/a.ts"], "depends_on": []},
        {"id": "s2", "title": "S2", "files": ["src/b.ts"], "depends_on": ["s1"]},
    ]}}
    asyncio.run(execute_mission_slices(mission_id="m2", metadata=m2, codegen_fn=fake_codegen, wave_gate_fn=gate_fail, max_parallel_workers=2))
    assert m2["slice_wave_gates"][0]["status"] == "FAIL"
    assert m2["slice_wave_gates"][0]["error_count_after"] == 7

    # BLOCKED on exception (never silently swallowed)
    m3 = {"mission_charter": {"slices": [
        {"id": "s1", "title": "S1", "files": ["src/a.ts"], "depends_on": []},
        {"id": "s2", "title": "S2", "files": ["src/b.ts"], "depends_on": ["s1"]},
    ]}}
    asyncio.run(execute_mission_slices(mission_id="m3", metadata=m3, codegen_fn=fake_codegen, wave_gate_fn=gate_boom, max_parallel_workers=2))
    assert m3["slice_wave_gates"][0]["status"] == "BLOCKED"
    assert "RuntimeError" in m3["slice_wave_gates"][0]["reason"]

    # NOT_EXECUTED when gate returns None
    async def gate_none(**kwargs):
        return None

    m4 = {"mission_charter": {"slices": [
        {"id": "s1", "title": "S1", "files": ["src/a.ts"], "depends_on": []},
        {"id": "s2", "title": "S2", "files": ["src/b.ts"], "depends_on": ["s1"]},
    ]}}
    asyncio.run(execute_mission_slices(mission_id="m4", metadata=m4, codegen_fn=fake_codegen, wave_gate_fn=gate_none, max_parallel_workers=2))
    assert m4["slice_wave_gates"][0]["status"] == "NOT_EXECUTED"


def test_maybe_typescript_compile_check_propagates_provisioning_manifest() -> None:
    captured: dict = {}

    async def fake_exec(**kwargs):
        captured.update(kwargs)
        return {"execution_type": "docker_live", "exit_code": 0, "verdict": "PASS"}

    prov = {"dep_cache_dir": "/dep-cache/m1", "packages": []}
    with (
        patch("orchestrator.rqca_agent._vendored_test_runtime", return_value={"image": "img"}),
        patch("orchestrator.rqca_agent._check_docker_available", new=AsyncMock(return_value=True)),
        patch("orchestrator.rqca_agent._execute_in_sandbox", side_effect=fake_exec),
    ):
        res = asyncio.run(
            _maybe_typescript_compile_check(
                mission_id="m1",
                generated_output={
                    "filename": "vite.config.ts",
                    "language": "typescript",
                    "generated_code": (
                        "## FILE tsconfig.json\n{}\n"
                        "## FILE src/a.ts\nexport const a = 1;\n"
                        "## FILE src/b.ts\nexport const b = 2;\n"
                    ),
                },
                language="typescript",
                settings=SimpleNamespace(docker_bin="docker"),
                testdata_manifest={"provisioning_manifest": prov},
            )
        )
    assert res is None
    assert captured["testdata_manifest"]["provisioning_manifest"] == prov


def test_count_diagnostic_errors_and_expanded_surgical_context() -> None:
    stdout = (
        "src/AppController.ts(1,20): error TS2307: Cannot find module 'phaser'.\n"
        "src/data/campaign.ts(9,5): error TS2353: Unknown property 'description'.\n"
        "src/data/creatures.ts(66,5): error TS2322: Type '\"ember\"' not assignable.\n"
    )
    assert count_diagnostic_errors("", stdout, exit_code=2) == 3
    assert count_diagnostic_errors("", "", exit_code=0) == 0
    assert count_diagnostic_errors("", "", exit_code=2) == 1

    long_stdout = "x" * 3500 + "\nsrc/a.ts(1,1): error TS2322: tail\n"
    bundle = (
        "## FILE src/types/content.ts\nexport type FactionId = 'ash';\n"
        "## FILE src/f1.ts\n" + ("export const f1 = 1;\n" * 1600)
        + "## FILE src/f2.ts\n" + ("export const f2 = 2;\n" * 1600)
        + "## FILE src/f3.ts\n" + ("export const f3 = 3;\n" * 1600)
        + "## FILE src/f4.ts\n" + ("export const f4 = 4;\n" * 1600)
    )
    exec_obj = {
        "exit_code": 2,
        "stderr_preview": "",
        "stdout_preview": (
            long_stdout
            + "src/f1.ts(1,1): error TS1\nsrc/f2.ts(1,1): error TS2\n"
            + "src/f3.ts(1,1): error TS3\nsrc/f4.ts(1,1): error TS4\n"
        ),
    }
    dossier = build_qc_research_dossier(execution=exec_obj, generated_code=bundle)
    assert len(dossier["stdout_preview"]) > 2000

    ctx = build_surgical_repair_context(execution=exec_obj, generated_code=bundle)
    assert len(ctx["stdout_preview"]) > 2000
    assert "src/types/content.ts" in ctx["previous_code"]
    assert len(ctx["failing_files"]) == 4


def test_sync_generated_output_purges_stale_generated_typescript(tmp_path: Path) -> None:
    ws = MissionWorkspace.create_from_files(
        {"README.md": "# project\n"},
        workspace_id="ws-purge-test",
        display_name="purge-test",
        settings=SimpleNamespace(workspace_root=str(tmp_path)),
    )
    ws.branch("m-purge")
    # Write a NON-baseline synthetic placeholder (baseline files are preserved under GAP-01).
    (ws.workspace_dir / "generated.typescript").write_text("stale blob", encoding="utf-8")
    metadata: dict = {
        "workspace": {
            "workspace_id": ws.workspace_id,
            "branch": ws.branch_name,
            "base_commit": ws.base_commit,
        }
    }
    assert (ws.workspace_dir / "generated.typescript").exists()
    sync_generated_output_to_workspace(
        "m-purge",
        metadata,
        {
            "files": [
                {"path": "src/main.ts", "content": "console.log('hi');\n"},
                {"path": "package.json", "content": '{"name":"ok"}'},
            ]
        },
        settings=SimpleNamespace(workspace_root=str(tmp_path)),
    )
    assert not (ws.workspace_dir / "generated.typescript").exists()
    assert (ws.workspace_dir / "src/main.ts").exists()


def test_execute_mission_slices_invokes_wave_gate_between_waves() -> None:
    gate_calls: list[dict] = []

    async def fake_codegen(*, slice_spec, context_pack, ws, metadata):
        f = slice_spec["files"][0]
        return {"files": {f: "export const ok = 1;\n"}}

    async def fake_wave_gate(**kwargs):
        gate_calls.append(kwargs)

    metadata = {
        "mission_charter": {
            "slices": [
                {"id": "s1", "title": "S1", "files": ["src/a.ts"], "depends_on": []},
                {"id": "s2", "title": "S2", "files": ["src/b.ts"], "depends_on": ["s1"]},
                {"id": "s3", "title": "S3", "files": ["src/c.ts"], "depends_on": ["s2"]},
            ]
        }
    }
    res = asyncio.run(
        execute_mission_slices(
            mission_id="m-wave",
            metadata=metadata,
            codegen_fn=fake_codegen,
            wave_gate_fn=fake_wave_gate,
            max_parallel_workers=2,
        )
    )
    assert res["sliced"] is True
    # Gate runs between waves (after wave 1 and wave 2, not after final wave 3)
    assert [c["wave_index"] for c in gate_calls] == [1, 2]
    assert gate_calls[0]["wave_files"] == ["src/a.ts"]
    assert gate_calls[1]["wave_files"] == ["src/b.ts"]


def test_gemini_cached_token_extraction_and_system_instruction_payload() -> None:
    assert _extract_gemini_cached_tokens({"cachedContentTokenCount": 4200}) == 4200
    assert _extract_gemini_cached_tokens({"totalCachedTokens": 5100}) == 5100
    assert (
        _extract_gemini_cached_tokens(
            {"cacheTokensDetails": [{"tokenCount": 3000}, {"tokenCount": 1500}]}
        )
        == 4500
    )
    assert _extract_gemini_cached_tokens(None) == 0

    stable, dynamic = _build_codegen_prompt_parts(
        mission_context={"prompt": "Build a game", "active_slice": {"id": "s1", "files": ["src/a.ts"]}},
        mission_contract={"contract_summary": "Hex strategy game"},
        logicnodes=[],
        target_language="typescript",
        specialist_agent_id="AGENT-15-JAVASCRIPT",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    assert "Hex strategy game" in stable
    assert "Write ONLY these files: src/a.ts" in dynamic
    assert "Write ONLY these files" not in stable
    combined = _build_codegen_prompt(
        mission_context={"prompt": "Build a game", "active_slice": {"id": "s1", "files": ["src/a.ts"]}},
        mission_contract={"contract_summary": "Hex strategy game"},
        logicnodes=[],
        target_language="typescript",
        specialist_agent_id="AGENT-15-JAVASCRIPT",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    assert combined == f"{stable}\n\n{dynamic}"

    seen_payloads: list[dict] = []

    class FakeResp:
        status_code = 200

        def json(self):
            return {
                "candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}, "finishReason": "STOP"}],
                "usageMetadata": {
                    "promptTokenCount": 6000,
                    "candidatesTokenCount": 100,
                    "thoughtsTokenCount": 20,
                    "totalCachedTokens": 4800,
                },
            }

    async def fake_post(url, *, json_payload, headers, timeout, call_context):
        seen_payloads.append(json_payload)
        return FakeResp()

    with (
        patch("orchestrator.llm_delegation._post_with_retry", side_effect=fake_post),
        patch("orchestrator.llm_delegation.GEMINI_API_KEY", "test-key"),
    ):
        parsed = asyncio.run(
            _call_gemini(
                "gemini-4-neon",
                "dynamic user turn",
                call_context="specialist codegen",
                system_prompt="persona\n\nstable mission dossier",
            )
        )
    assert parsed is not None
    assert parsed["__cached_input_tokens__"] == 4800
    assert seen_payloads[0]["systemInstruction"] == {"parts": [{"text": "persona\n\nstable mission dossier"}]}
    assert seen_payloads[0]["contents"][0]["role"] == "user"
    assert "system_instruction" not in seen_payloads[0]

    captured_call: dict = {}

    async def fake_rec_call(**kwargs):
        captured_call.update(kwargs)
        return {"ok": True}, "gemini", "gemini-4-neon", "primary"

    with patch("orchestrator.llm_delegation._call_with_recommendation", side_effect=fake_rec_call):
        asyncio.run(
            _call_with_agent_system(
                recommendation={"provider": "gemini", "model": "gemini-4-neon"},
                prompt="user turn",
                call_context="specialist codegen",
                agent_id="AGENT-15-JAVASCRIPT",
                extra_system_prompt="STABLE DOSSIER BLOCK",
            )
        )
    assert "STABLE DOSSIER BLOCK" in str(captured_call.get("system_prompt") or "")
