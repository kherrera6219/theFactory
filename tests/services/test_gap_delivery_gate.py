"""Post-build blockers must follow the same revision through repair and delivery."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from orchestrator.expanded_roles import compute_artifact_digest
from orchestrator.llm_delegation.prompts_codegen import _build_codegen_prompt
from orchestrator.mission_flow_v2 import lifecycle, phases_runtime, runtime_gap, runtime_qc_helpers

BUNDLE = "## FILE main.py\nprint(broken)\n## FILE utils.py\nVALUE = 7\n"
OUTPUT = {"generated_code": BUNDLE, "language": "python"}
PASSED = {"verdict": "PASS", "passed": True, "verified_scope_detail": "tests"}
BLOCKED = {
    "verdict": "FAIL", "passed": False, "counts": {"blocking": 1},
    "repair_target_files": ["main.py"],
    "blocking_gaps": [{"file": "main.py", "kind": "entrypoint_boot_error", "message": "name broken is undefined"}],
}


def _mission():
    return SimpleNamespace(mission_id="gap", metadata={}, requested_target_language="python")


def _runtime(result):
    pkg = SimpleNamespace(
        generate_code_from_contract=AsyncMock(return_value={"generated_code": "## FILE main.py\nprint(7)\n"})
    )
    return SimpleNamespace(
        _pkg=lambda: pkg, _mission_context=lambda *_: {}, run_runtime_qc=AsyncMock(return_value=result)
    )


async def _repair(rt, metadata):
    return await runtime_qc_helpers._maybe_run_gap_sweep_repair(
        rt=rt, settings=SimpleNamespace(), mission=_mission(), metadata=metadata,
        generated_output=OUTPUT, manifest={}, execution=PASSED, gap_report=BLOCKED,
        vis_qc_report=metadata.get("visual_qc_report"), target_language="python",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [
    {"verdict": "DRY_RUN"}, {"verdict": "TIMEOUT"}, {"verdict": "SKIPPED"},
    {"verdict": "ADVISORY"}, {}, {"verdict": "PASS", "passed": False},
    {"verdict": "PASS", "verified_scope_detail": "started_only"},
])
async def test_rejects_unverified_repairs(bad):
    metadata = {"generated_output": OUTPUT, "gap_analysis_report": BLOCKED}
    candidate, _, gap = await _repair(_runtime(bad), metadata)
    assert candidate == OUTPUT and gap == BLOCKED
    assert metadata["gap_sweep_repair_rolled_back"] and runtime_gap.gap_blocks(metadata)


@pytest.mark.asyncio
@pytest.mark.parametrize("verdict", ["PASS", "SKIPPED", "FAIL"])
async def test_gap_prompt_and_entrypoint_recheck(monkeypatch, verdict):
    sweep = AsyncMock(return_value={"verdict": verdict})
    monkeypatch.setattr("orchestrator.entrypoint_sweep.run_non_ui_entrypoint_sweep", sweep)
    rt = _runtime(PASSED)
    metadata = {"entrypoint_sweep_report": {"verdict": "FAIL"}, "gap_analysis_report": BLOCKED}
    candidate, execution, gap = await _repair(rt, metadata)
    context = rt._pkg().generate_code_from_contract.await_args.kwargs
    prompt = _build_codegen_prompt(**context, recommended_provider="test", recommended_model="test")
    for value in ("name broken is undefined", "main.py", "print(broken)", "Return ONLY the files"):
        assert value in prompt
    assert "print(7)" in sweep.await_args.kwargs["generated_output"]["generated_code"]
    if verdict == "PASS":
        assert "VALUE = 7" in candidate["generated_code"]
        assert execution["repair_succeeded"] and not runtime_gap.gap_blocks(metadata)
        assert gap["artifact_digest"] == execution["artifact_digest"] == compute_artifact_digest(candidate)
        assert metadata["entrypoint_sweep_report"]["verdict"] == "PASS"
    else:
        assert candidate == OUTPUT and gap == BLOCKED and runtime_gap.gap_blocks(metadata)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["chromium_live", "static_audit"])
async def test_browser_repair_cannot_discard_live_failures(monkeypatch, mode):
    visual = AsyncMock(return_value={
        "capture_mode": mode, "verdict": "WARN", "metrics": {"pageErrors": ["still broken"]},
    })
    monkeypatch.setattr("orchestrator.visual_qc.run_visual_audio_qc", visual)
    monkeypatch.setattr("orchestrator.visual_qc._find_browser_page_in_output", lambda _: "index.html")
    metadata = {"visual_qc_report": {"capture_mode": "chromium_live"}, "gap_analysis_report": BLOCKED}
    candidate, _, gap = await _repair(_runtime(PASSED), metadata)
    visual.assert_awaited_once()
    assert candidate == OUTPUT and gap == BLOCKED
    assert metadata["gap_sweep_repair_rolled_back"]


@pytest.mark.asyncio
@pytest.mark.parametrize("gap", [BLOCKED, {"verdict": "ERROR", "passed": False}])
async def test_gap_blocks_fresh_cached_and_missing_role_paths(monkeypatch, gap):
    mission = _mission()
    settings = SimpleNamespace(visual_qc_enabled=False, security_engineering_enabled=False)
    execution = {**PASSED, "artifact_digest": compute_artifact_digest(OUTPUT)}
    metadata = {
        "generated_output": OUTPUT, "gap_sweep_repair_attempted": True,
        "runtime_qc_report": {
            **execution, "harness_version": phases_runtime.RQCA_HARNESS_VERSION,
            "qc_assessment": {"qc_verdict": "PASS"},
        },
    }
    storage = MagicMock()
    storage.update_mission_metadata.return_value = mission
    monkeypatch.setattr(phases_runtime, "_pkg", lambda: SimpleNamespace(storage=storage))
    monkeypatch.setattr("orchestrator.entrypoint_sweep.run_non_ui_entrypoint_sweep", AsyncMock(return_value=PASSED))
    monkeypatch.setattr("orchestrator.gap_analysis.run_post_build_gap_analysis", lambda **_: gap)
    _, _, _, blocked = await phases_runtime._run_post_runtime_qc_subgates(
        app=None, settings=settings, mission=mission, updated=mission, metadata=metadata,
        generated_output=OUTPUT, manifest={}, execution=execution, target_language="python", blocked=False,
    )
    assert blocked and storage.update_mission_metadata.called
    report = metadata["runtime_qc_report"]
    _, ready, _ = await phases_runtime._handle_cached_runtime_qc(
        settings=settings, mission=mission, metadata=metadata, cached_report=report,
    )
    assert not ready
    assert lifecycle._build_runtime_qc_block_details(metadata, report)[0]["gate"] == "gap_analysis"
    metadata["generated_output"] = {"generated_code": "print(9)"}
    assert await phases_runtime._handle_cached_runtime_qc(
        settings=settings, mission=mission, metadata=metadata, cached_report=report,
    ) is None
    assert "gap_analysis_report" not in metadata and "runtime_qc_report" not in metadata


@pytest.mark.asyncio
@pytest.mark.parametrize("verdict", ["REGRESSED", "PRESERVED", None])
async def test_preservation_is_refreshed_before_export(monkeypatch, verdict):
    mission = _mission()
    metadata = {"generated_output": OUTPUT, "preservation_report": {"verdict": "PRESERVED"}}
    mission.metadata = metadata
    pkg = MagicMock()
    pkg.storage.update_mission_metadata.return_value = mission
    pkg.record_audit_event = AsyncMock()
    monkeypatch.setattr(phases_runtime, "_pkg", lambda: pkg)
    sync = MagicMock()
    monkeypatch.setattr("orchestrator.workspace.sync_generated_output_to_workspace", sync)
    monkeypatch.setattr(phases_runtime, "_evaluate_workspace_preservation", AsyncMock(
        return_value={"verdict": verdict} if verdict else None,
    ))
    monkeypatch.setattr(phases_runtime, "generate_rqca_assessment", AsyncMock(return_value={"qc_verdict": "PASS"}))
    export = AsyncMock(return_value=mission)
    monkeypatch.setattr(phases_runtime, "_ensure_verified_build_artifact", export)
    _, blocked = await phases_runtime._refresh_repaired_runtime_qc(
        app=None, settings=SimpleNamespace(), mission=mission, metadata=metadata,
        execution={**PASSED, "artifact_digest": compute_artifact_digest(OUTPUT)}, target_language="python",
    )
    sync.assert_called_once()
    assert blocked == (verdict != "PRESERVED")
    assert export.await_count == int(not blocked)
    assert metadata["runtime_qc_report"]["repair_succeeded"] == (not blocked)


@pytest.mark.asyncio
@pytest.mark.parametrize("bound", ["neither", "runtime", "gap", "both"])
async def test_only_revision_bound_passes_can_authorize_cached_delivery(monkeypatch, bound):
    digest = compute_artifact_digest(OUTPUT)
    cached = {**PASSED, "harness_version": phases_runtime.RQCA_HARNESS_VERSION,
              "qc_assessment": {"qc_verdict": "PASS"}}
    gap = {"passed": True, "verdict": "PASS"}
    if bound in ("runtime", "both"):
        cached["artifact_digest"] = digest
    if bound in ("gap", "both"):
        gap["artifact_digest"] = digest
    metadata = {"generated_output": OUTPUT, "runtime_qc_report": cached, "gap_analysis_report": gap}
    monkeypatch.setattr(phases_runtime, "_refresh_spend_cap_state", AsyncMock(return_value=("continue", False)))
    result = await phases_runtime._handle_cached_runtime_qc(
        settings=SimpleNamespace(), mission=_mission(), metadata=metadata, cached_report=cached,
    )
    if bound == "both":
        assert result is not None and result[1] is True
    else:
        assert result is None
        assert "runtime_qc_report" not in metadata and "gap_analysis_report" not in metadata
