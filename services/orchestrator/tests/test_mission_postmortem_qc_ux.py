"""Regression tests for RPG Pac-Man mission post-mortem QC gates & Runtime QC UX."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from orchestrator.file_tree import detect_truncated_source
from orchestrator.mission_flow_v2 import (
    build_sliced_codegen,
    build_wave_gates,
    phases_runtime,
    runtime_repair_helpers,
)
from orchestrator.models import DataClassification, MissionRecord, MissionState


def _make_mission(mission_id: str = "mission-pm-qc", metadata: dict | None = None) -> MissionRecord:
    return MissionRecord(
        mission_id=mission_id,
        prompt="Build Pac-Quest RPG",
        requested_target_language="typescript",
        data_classification=DataClassification.tier_1_internal,
        state=MissionState.verified,
        metadata=metadata or {},
        created_at=datetime.now(UTC),
    )


def test_detect_truncated_source_accepts_js_regex_with_quotes_and_template_literals() -> None:
    """Regression: progression.ts sanitizeHeroName regex /[<>&\"'`...]/g was flagged truncated."""
    ts_source = """\
export const MAX_HERO_NAME_LENGTH = 24 as const;

export function sanitizeHeroName(rawName: string): string {
  const cleaned = rawName
    .replace(/[<>&"'`\\u0000-\\u001f\\u007f]/g, '')
    .replace(/\\s+/g, ' ')
    .trim()
    .slice(0, MAX_HERO_NAME_LENGTH);
  return cleaned.length > 0 ? cleaned : 'PAC-KNIGHT';
}

export function formatRatio(a: number, b: number): string {
  const ratio = a / Math.max(1, b);
  const slashClass = 'x/y'.replace(/[a/b]/g, '_');
  const nested = `Hero=${sanitizeHeroName(`${slashClass}`)} ratio=${(ratio * 100).toFixed(0)}%`;
  return nested;
}

export function isMatch(value: string): boolean {
  return /foo\\/bar\\"'`/.test(value);
}
"""
    assert detect_truncated_source("src/rpg/progression.ts", ts_source) == []


def test_detect_truncated_source_still_catches_real_unclosed_js_constructs() -> None:
    assert "unclosed_string:\"" in detect_truncated_source(
        "src/broken.ts",
        'export const msg = "hello;\n',
    )
    assert "unclosed_string:`" in detect_truncated_source(
        "src/broken.ts",
        "export const msg = `hello ${name\n",
    )
    assert "unbalanced_braces:1" in detect_truncated_source(
        "src/broken.ts",
        "export function oops(): number {\n  return 1;\n",
    )
    # Non-JS brace language must not treat '/' as regex literal.
    go_code = "package main\nfunc calc(a, b int) int { return a / b }\n"
    assert detect_truncated_source("main.go", go_code) == []
    go_broken = 'package main\nvar s = "unterminated\n'
    assert "unclosed_string:\"" in detect_truncated_source("main.go", go_broken)


def test_record_slice_gate_action_uses_audit_events_not_storage(caplog: pytest.LogCaptureFixture) -> None:
    """_record_slice_gate_action must await audit_events.record_support_agent_action directly."""
    recorded: list[dict] = []

    async def fake_record_action(app, **kwargs):
        recorded.append({"app": app, **kwargs})
        return {"event_id": "evt-1"}

    fake_app = SimpleNamespace(state=SimpleNamespace(settings=SimpleNamespace()))
    mission = _make_mission()
    # Deliberately omit record_support_agent_action on storage to reproduce the bug.
    fake_storage = SimpleNamespace()
    state = build_sliced_codegen._SlicedRunState(
        pb=SimpleNamespace(_pkg=lambda: SimpleNamespace(storage=fake_storage)),
        mission=mission,
        mission_id=mission.mission_id,
        metadata={"assigned_pod_manager_agent_id": "AGENT-12-PODA-MGR"},
        settings=SimpleNamespace(),
        mission_contract={},
        normalized_plan={},
        specialist_agent_id="AGENT-15-JAVASCRIPT",
        target_lang="typescript",
        port_source_logicnodes=None,
        aim_summary=None,
        knowledge_context=None,
        knowledge_pack_block="",
        mission_codegen_thinking_level="medium",
        app=fake_app,
    )
    gate = {
        "slice_id": "slice-1",
        "passed": True,
        "missing_files": [],
        "truncated_files": {},
        "severe_modularity_files": [],
    }
    with (
        caplog.at_level(logging.WARNING),
        patch("orchestrator.audit_events.record_support_agent_action", side_effect=fake_record_action),
    ):
        asyncio.run(
            build_sliced_codegen._record_slice_gate_action(
                state,
                metadata=state.metadata,
                gate=gate,
            )
        )

    assert len(recorded) == 1
    assert recorded[0]["app"] is fake_app
    assert recorded[0]["event_type"] == "MISSION_SLICE_GATE_EVALUATED"
    assert recorded[0]["status"] == "SUCCESS"
    assert recorded[0]["mission_id"] == mission.mission_id
    assert "AttributeError" not in caplog.text
    assert "failed to record slice quality gate action" not in caplog.text


def test_execute_sliced_specialist_codegen_runs_final_wave_ts_gate(tmp_path: Path) -> None:
    """Wave 3 (final wave) must also run _run_wave_ts_gate before returning."""
    wave_gate_calls: list[dict] = []
    audit_calls: list[dict] = []

    async def fake_execute_slices(**kwargs):
        metadata = kwargs["metadata"]
        # Simulate sliced_execution recording waves 1 and 2, skipping final wave 3.
        metadata["slice_wave_gates"] = [
            {"wave_index": 1, "total_waves": 3, "slice_ids": ["s1"], "status": "NOT_EXECUTED"},
            {"wave_index": 2, "total_waves": 3, "slice_ids": ["s2", "s3"], "status": "PASS"},
        ]
        # Populate codegen files via the callback.
        await kwargs["codegen_fn"](
            slice_spec={"id": "s5", "title": "App Integration", "files": ["src/main.ts", "src/storage/saveManager.ts"]},
            context_pack={},
            ws=kwargs["ws"],
            metadata=metadata,
        )
        return {
            "sliced": True,
            "slices_completed": [
                {"id": "s1", "files": ["src/types/game.ts"]},
                {"id": "s2", "files": ["src/rpg/progression.ts"]},
                {"id": "s3", "files": ["src/engine/maze.ts"]},
                {"id": "s5", "files": ["src/main.ts", "src/storage/saveManager.ts"]},
            ],
            "paused": False,
            "regressed": False,
        }

    async def fake_gen_code(**kwargs):
        return {
            "code": (
                "## FILE src/main.ts\nexport const main = 1;\n"
                "## FILE src/storage/saveManager.ts\nexport const save = 1;\n"
            ),
            "language": "typescript",
        }

    async def fake_wave_ts_gate(**kwargs):
        wave_gate_calls.append(kwargs)
        return {
            "wave_index": kwargs["wave_index"],
            "total_waves": kwargs["total_waves"],
            "slice_ids": kwargs["wave_slice_ids"],
            "status": "PASS",
            "error_count_before": 3,
            "error_count_after": 0,
            "repaired_files": ["src/main.ts", "src/storage/saveManager.ts"],
        }

    async def fake_record_action(app, **kwargs):
        audit_calls.append(kwargs)
        return {"event_id": "evt"}

    metadata: dict = {}
    mission = _make_mission(metadata=metadata)
    settings = SimpleNamespace(max_parallel_slice_workers=2, workspace_root=str(tmp_path))
    fake_app = SimpleNamespace(state=SimpleNamespace(settings=settings))
    merged_patches: list[dict] = []
    fake_storage = SimpleNamespace(
        merge_mission_metadata_fields=lambda _s, _m, patch: merged_patches.append(patch),
    )

    with (
        patch("orchestrator.workspace.ensure_mission_workspace", return_value=None),
        patch("orchestrator.sliced_execution.execute_mission_slices", side_effect=fake_execute_slices),
        patch.object(build_sliced_codegen, "_run_wave_ts_gate", side_effect=fake_wave_ts_gate),
        patch("orchestrator.audit_events.record_support_agent_action", side_effect=fake_record_action),
        patch.object(build_sliced_codegen, "_pb", return_value=SimpleNamespace(
            _pkg=lambda: SimpleNamespace(generate_code_from_contract=fake_gen_code, storage=fake_storage),
            _aim_prompt_summary=lambda _m: None,
            _knowledge_context_for=AsyncMock(return_value=""),
            _knowledge_pack_block_for=AsyncMock(return_value=("", [])),
            _should_direct_parallel_slice=lambda _f, _l: False,
            _earlier_slice_files_for_prompt=lambda *_a, **_k: {},
            _default_entry_filename=lambda _l: "src/main.ts",
        )),
    ):
        output, halted = asyncio.run(
            build_sliced_codegen._execute_sliced_specialist_codegen(
                app=fake_app,
                mission=mission,
                mission_id=mission.mission_id,
                metadata=metadata,
                settings=settings,
                mission_contract={"summary": "RPG Pac-Man"},
                normalized_plan={"deliverables": ["src/main.ts"]},
                specialist_agent_id="AGENT-15-JAVASCRIPT",
                target_lang="typescript",
                port_source_logicnodes=None,
            )
        )

    assert halted is False
    assert output is not None
    assert len(wave_gate_calls) == 1
    assert wave_gate_calls[0]["wave_index"] == 3
    assert wave_gate_calls[0]["total_waves"] == 3
    assert wave_gate_calls[0]["wave_slice_ids"] == ["s5"]
    assert wave_gate_calls[0]["wave_files"] == ["src/main.ts", "src/storage/saveManager.ts"]
    assert [g["wave_index"] for g in metadata["slice_wave_gates"]] == [1, 2, 3]
    assert metadata["slice_wave_gates"][-1]["status"] == "PASS"
    assert any(c["event_type"] == "MISSION_WAVE_GATE_EVALUATED" for c in audit_calls)
    assert any(c["event_type"] == "MISSION_SLICE_GATE_EVALUATED" for c in audit_calls)
    assert any("slice_wave_gates" in p for p in merged_patches)


def test_final_wave_ts_gate_repairs_errors_in_earlier_slice_files() -> None:
    """When wave_index == total_waves and errors are in an earlier file (saveManager.ts), repair it."""
    repair_calls: list[dict] = []
    all_files = {
        "src/types/game.ts": "export type A = number;\n",
        "src/storage/saveManager.ts": "export const broken = 1;\n",
        "src/engine/maze.ts": "export const maze = 1;\n",
        "src/main.ts": "export const main = 1;\n",
    }

    async def fake_ts_check(**kwargs):
        if "broken = 1" in kwargs["generated_output"]["generated_code"]:
            return {
                "status": "FAIL",
                "verdict": "FAIL",
                "exit_code": 2,
                "stderr_preview": "src/storage/saveManager.ts(1,1): error TS1127: Invalid character.",
                "diagnostic_errors_by_file": {"src/storage/saveManager.ts": 1},
            }
        return {"status": "PASS", "verdict": "PASS", "exit_code": 0}

    async def fake_gen_slice(spec, _ctx, _meta, prior_files=None, task_kind="codegen"):
        repair_calls.append({"files": spec["files"], "task_kind": task_kind})
        return {"src/storage/saveManager.ts": "export const fixed = 1;\n"}, {}

    with patch("orchestrator.rqca_agent.run_typescript_compile_check", side_effect=fake_ts_check):
        res = asyncio.run(
            build_wave_gates._run_wave_ts_gate(
                mission_id="m-final",
                target_lang="typescript",
                settings=SimpleNamespace(),
                all_slice_files=all_files,
                generate_slice_files_fn=fake_gen_slice,
                wave_index=3,
                total_waves=3,
                wave_slice_ids=["s5"],
                wave_files=["src/main.ts"],
                ws=None,
                metadata={},
            )
        )

    assert res["status"] == "PASS"
    assert res["error_count_before"] == 1
    assert res["error_count_after"] == 0
    assert res["repaired_files"] == ["src/storage/saveManager.ts"]
    assert repair_calls[0]["files"] == ["src/storage/saveManager.ts"]
    assert all_files["src/storage/saveManager.ts"] == "export const fixed = 1;\n"


def test_runtime_qc_and_repair_loop_emit_live_ux_milestones() -> None:
    """Runtime QC and repair passes must update live_execution and emit agent_action_events."""
    audit_events: list[dict] = []
    metadata_patches: list[dict] = []
    code_v1 = "## FILE src/main.ts\nexport const bad: number = 'x';\n"
    code_v2 = "## FILE src/main.ts\nexport const good: number = 1;\n"
    qc_calls = 0

    async def fake_run_qc(**_kwargs):
        nonlocal qc_calls
        qc_calls += 1
        if qc_calls == 1:
            return {
                "verdict": "FAIL",
                "execution_type": "docker_live",
                "exit_code": 2,
                "stderr_preview": "src/main.ts(1,14): error TS2322: Type 'string' is not assignable to type 'number'.",
                "stdout_preview": "",
            }
        return {
            "verdict": "PASS",
            "execution_type": "docker_live",
            "exit_code": 0,
            "stderr_preview": "",
            "stdout_preview": "All tests passed",
        }

    async def fake_record_action(app, **kwargs):
        audit_events.append(kwargs)
        return {"event_id": f"evt-{len(audit_events)}"}

    fake_storage = SimpleNamespace(
        merge_mission_metadata_fields=lambda _s, _m, patch: metadata_patches.append(patch),
        update_mission_metadata=lambda _s, _m, meta: _make_mission(metadata=meta),
        insert_runtime_qc_report=lambda *_a, **_k: None,
    )
    fake_pkg = SimpleNamespace(
        storage=fake_storage,
        record_audit_event=AsyncMock(return_value=None),
        research_qc_blocker=AsyncMock(return_value={"needs_user_input": False, "blocker_category": "type_error"}),
        generate_code_from_contract=AsyncMock(return_value={
            "source": "llm",
            "generated_code": code_v2,
            "filename": "src/main.ts",
        }),
    )
    metadata: dict = {
        "generated_output": {"generated_code": code_v1, "filename": "src/main.ts", "language": "typescript"},
        "integration_tests": {"source": "llm", "test_code": "test('ok', () => {})", "framework": "vitest"},
        "testdata_manifest": {"base_image": "node:20"},
    }
    mission = _make_mission(metadata=metadata)
    settings = SimpleNamespace(
        rqca_agent_enabled=True,
        rqca_enforcement_enabled=True,
        runtime_qc_max_repair_attempts=2,
        security_engineering_enabled=False,
        visual_qc_enabled=False,
    )
    fake_app = SimpleNamespace(state=SimpleNamespace(settings=settings))

    with (
        patch.object(phases_runtime, "_pkg", return_value=fake_pkg),
        patch.object(phases_runtime, "run_runtime_qc", side_effect=fake_run_qc),
        patch.object(phases_runtime, "generate_rqca_assessment", AsyncMock(return_value={"qc_verdict": "PASS"})),
        patch.object(phases_runtime, "_ensure_workspace_dependencies_provisioned", AsyncMock(return_value=None)),
        patch.object(phases_runtime, "_evaluate_workspace_preservation", AsyncMock(return_value=None)),
        patch.object(phases_runtime, "_run_post_runtime_qc_subgates", AsyncMock(return_value=(mission, False, False, False))),
        patch.object(runtime_repair_helpers, "_attach_repair_playbooks", AsyncMock(return_value=None)),
        patch("orchestrator.workspace.sync_generated_output_to_workspace", return_value=None),
        patch("orchestrator.audit_events.record_support_agent_action", side_effect=fake_record_action),
    ):
        _updated, ready, _report = asyncio.run(
            phases_runtime._prepare_runtime_qc(app=fake_app, settings=settings, mission=mission)
        )

    assert ready is True
    event_types = [e["event_type"] for e in audit_events]
    assert "MISSION_RUNTIME_QC_STARTED" in event_types
    assert "MISSION_RUNTIME_QC_ISSUES_DETECTED" in event_types
    assert "MISSION_RUNTIME_QC_REPAIR_STARTED" in event_types
    assert "MISSION_RUNTIME_QC_VERIFY_STARTED" in event_types
    assert "MISSION_RUNTIME_QC_VERIFY_COMPLETE" in event_types
    assert "MISSION_RUNTIME_QC_REPAIRED" in event_types
    # Every milestone persisted live_execution to bump missions.updated_at.
    assert len(metadata_patches) >= 6
    assert all("live_execution" in p for p in metadata_patches)
    issues_evt = next(e for e in audit_events if e["event_type"] == "MISSION_RUNTIME_QC_ISSUES_DETECTED")
    assert issues_evt["payload_summary"]["error_count"] >= 1
    assert "TS2322" in issues_evt["payload_summary"]["message"]
    repair_evt = next(e for e in audit_events if e["event_type"] == "MISSION_RUNTIME_QC_REPAIR_STARTED")
    assert repair_evt["payload_summary"]["attempt"] == 1
    assert repair_evt["payload_summary"]["max_attempts"] == 2
    assert metadata_patches[-1]["live_execution"]["phase"] == "runtime_qc"


def test_find_missing_html_assets_detects_local_stylesheet_and_skips_external() -> None:
    from orchestrator.mission_flow_v2.build_wave_gates import _find_missing_html_assets

    files = {
        "index.html": (
            '<link rel="stylesheet" href="/src/styles.css" />'
            '<link rel="stylesheet" href="https://cdn.example.com/a.css" />'
            '<link rel="icon" href="/favicon.svg" />'
            '<script type="module" src="/src/main.ts"></script>'
            '<script type="module" src="/src/missing.ts"></script>'
        ),
        "src/main.ts": "console.log('ok');",
    }
    assert _find_missing_html_assets(files) == ["src/styles.css", "src/missing.ts"]


def test_typescript_and_jsx_skip_node_syntax_check_in_artifact_smoke() -> None:
    from orchestrator import rqca_agent

    with patch.object(
        rqca_agent, "_node_syntax_check", new=AsyncMock(side_effect=AssertionError("should not invoke"))
    ):
        smoke = asyncio.run(
            rqca_agent._build_artifact_smoke_report(
                code="export const x: number = 1;",
                filename="main.ts",
                language="typescript",
                settings=SimpleNamespace(),
            )
        )
    assert smoke["verdict"] == "SKIPPED"
    assert smoke["passed"] is True
    assert smoke["source"] == "skipped_transpiled_script"

    direct = asyncio.run(
        rqca_agent._node_syntax_check(
            code="export const y: number = 2;",
            filename="artifact.tsx",
            settings=SimpleNamespace(node_bin="node"),
        )
    )
    assert direct["verdict"] == "SKIPPED"
    assert direct["passed"] is True
    assert direct["execution_type"] == "node_check_skipped_transpiled"

    fake_sandbox_report = {"verdict": "PASS", "passed": True, "exit_code": 0}
    with (
        patch.object(rqca_agent, "_check_docker_available", new=AsyncMock(return_value=True)),
        patch.object(
            rqca_agent, "_execute_in_sandbox", new=AsyncMock(return_value=dict(fake_sandbox_report))
        ) as mock_exec,
    ):
        report = asyncio.run(
            rqca_agent.run_runtime_qc(
                mission_id="mission-ts-smoke",
                generated_output={
                    "filename": "main.ts",
                    "generated_code": "export const answer: number = 42;\n",
                    "language": "typescript",
                },
                testdata_manifest={},
                integration_tests=None,
                language="typescript",
                settings=SimpleNamespace(docker_bin="docker"),
            )
        )
    assert mock_exec.await_count == 1
    assert report["verdict"] == "PASS"
    assert report["artifact_smoke"]["verdict"] == "SKIPPED"


def test_static_security_audit_ignores_math_random_in_comments_but_catches_real_and_secrets() -> None:
    from orchestrator.security_engineering import static_security_crypto_audit

    comment_only = static_security_crypto_audit(
        {
            "files": [
                {
                    "path": "src/main.ts",
                    "content": (
                        "/** Generates a cryptographically strong session identifier without Math.random(). */\n"
                        "// Never call Math.random() for a token.\n"
                        "export function createSessionId(): string { return crypto.randomUUID(); }\n"
                    ),
                }
            ]
        },
        language="typescript",
    )
    assert comment_only["passed"] is True
    assert comment_only["high_critical_count"] == 0

    real_bug = static_security_crypto_audit(
        {
            "files": [
                {
                    "path": "src/auth.ts",
                    "content": "export const token = Math.random().toString(36);\n",
                }
            ]
        },
        language="typescript",
    )
    assert real_bug["passed"] is False
    assert any(f["rule"] == "CRYPTO-INSECURE-RANDOM" for f in real_bug["findings"])

    fake_live_key = "sk_" + "live_" + "1234567890abcdef1234"
    secret_in_comment = static_security_crypto_audit(
        {
            "files": [
                {
                    "path": "src/config.ts",
                    "content": f"// old key {fake_live_key}\nexport const ok = true;\n",
                }
            ]
        },
        language="typescript",
    )
    assert secret_in_comment["passed"] is False
    assert any(f["rule"] == "SECRET-HARDCODED-LIVE" for f in secret_in_comment["findings"])
