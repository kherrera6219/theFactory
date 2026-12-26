"""Regression tests for Audit Findings A08 (P1), A10 (P1), and A16 (P2)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from orchestrator import llm_cost_ledger
from orchestrator.baseline_verification import _wrap_workspace_test_command
from orchestrator.equivalence_execution import _stage_equivalence_workspace
from orchestrator.equivalence_verifier import attach_behavioural_report
from orchestrator.expanded_roles import compute_artifact_digest
from orchestrator.llm_delegation import providers
from orchestrator.mission_flow_v2 import phases_runtime
from orchestrator.models import MissionRecord, MissionState
from orchestrator.rqca_agent import _stage_rqca_workspace
from orchestrator.sow_store import check_mission_spend_cap


def test_wrap_workspace_test_command_stages_compiled_work_into_tmp_and_keeps_python_ro() -> None:
    """A08: C/compiled builds copy read-only /workspace into /tmp/work; Python runs in /workspace."""
    c_cmd = _wrap_workspace_test_command("make test", language="c")
    assert "cp -a /workspace/. /tmp/work" in c_cmd
    assert "cd /tmp/work && make test" in c_cmd

    py_cmd = _wrap_workspace_test_command("python -m pytest -q", language="python")
    assert "cd /workspace && python -m pytest -q -o cache_dir=/tmp/.pytest_cache" in py_cmd
    assert "/tmp/work" not in py_cmd


def test_attach_behavioural_report_distinguishes_verified_failed_and_unavailable() -> None:
    """A08: unavailable evidence stays unblocked by default and blocks only when require_evidence=True."""
    base = {
        "status": "verified",
        "passed": True,
        "blocking": False,
        "findings": [],
    }

    verified = attach_behavioural_report(
        base, {"status": "passed", "findings": []}, enforce=True, require_evidence=True
    )
    assert verified["behavioural_evidence_state"] == "verified"
    assert verified["blocking"] is False
    assert verified["passed"] is True

    failed = attach_behavioural_report(
        base, {"status": "failed", "findings": ["mismatch"]}, enforce=True, require_evidence=False
    )
    assert failed["behavioural_evidence_state"] == "failed"
    assert failed["blocking"] is True
    assert failed["blocked_by"] == "behavioural"

    skipped_advisory = attach_behavioural_report(
        base, {"status": "skipped", "findings": []}, enforce=True, require_evidence=False
    )
    assert skipped_advisory["behavioural_evidence_state"] == "unavailable"
    assert skipped_advisory["blocking"] is False

    skipped_required = attach_behavioural_report(
        base, {"status": "skipped", "findings": []}, enforce=True, require_evidence=True
    )
    assert skipped_required["behavioural_evidence_state"] == "unavailable"
    assert skipped_required["blocking"] is True
    assert skipped_required["blocked_by"] == "behavioural_unavailable"


def test_evaluate_runtime_qc_gate_shared_decision_logic() -> None:
    """A16: cached and fresh QC paths share one pure decision function."""
    assert phases_runtime._evaluate_runtime_qc_gate(
        enforcement_enabled=True,
        qc_verdict="PASS",
        preservation_report={"verdict": "PRESERVED"},
        spend_state="ok",
    ) == (True, False, False)
    assert phases_runtime._evaluate_runtime_qc_gate(
        enforcement_enabled=True,
        qc_verdict="FAIL",
        preservation_report=None,
        spend_state="ok",
    ) == (False, True, False)
    assert phases_runtime._evaluate_runtime_qc_gate(
        enforcement_enabled=True,
        qc_verdict="PASS",
        preservation_report={"verdict": "REGRESSED"},
        spend_state="ok",
    ) == (False, True, False)
    assert phases_runtime._evaluate_runtime_qc_gate(
        enforcement_enabled=False,
        qc_verdict="FAIL",
        preservation_report=None,
        spend_state="pause",
    ) == (False, False, True)
    assert phases_runtime._evaluate_runtime_qc_gate(
        enforcement_enabled=True,
        qc_verdict="PASS",
        preservation_report=None,
        spend_state="over_cap_continue",
        spend_cap_hit=False,
    ) == (True, False, False)


def test_check_mission_spend_cap_strict_mode_fails_closed_on_missing_usage() -> None:
    """A10: strict=True fails closed to pause on unavailable spend when policy is pause."""
    assert check_mission_spend_cap(actual_usd=None, cap_usd=1.0) == "ok"
    assert check_mission_spend_cap(actual_usd=None, cap_usd=1.0, strict=True) == "pause"
    assert (
        check_mission_spend_cap(actual_usd=None, cap_usd=1.0, policy="continue", strict=True)
        == "over_cap_continue"
    )


@pytest.mark.asyncio
async def test_cached_runtime_qc_rechecks_live_spend_and_fails_closed_on_ledger_outage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A10: cached QC re-evaluates spend ledger after new usage and pauses on cap or outage."""
    settings = SimpleNamespace(
        testdata_agent_enabled=True,
        rqca_agent_enabled=True,
        rqca_enforcement_enabled=True,
    )
    app = SimpleNamespace(state=SimpleNamespace())
    persisted_updates: list[dict] = []

    class _DummyPkg:
        class storage:
            @staticmethod
            def update_mission_metadata(_settings, _mid, meta):
                persisted_updates.append(dict(meta))
                return SimpleNamespace(mission_id=_mid, metadata=dict(meta))

    monkeypatch.setattr(phases_runtime, "_pkg", lambda: _DummyPkg)

    output = {"generated_code": "print('hello')", "filename": "solution.py", "language": "python"}
    digest = compute_artifact_digest(output)
    base_meta = {
        "generated_output": output,
        "gap_analysis_report": {"passed": True, "verdict": "PASS", "artifact_digest": digest},
        "feature_contract": {
            "cost_estimate": {"likely_usd": 0.2, "cap_usd": 0.8},
            "on_spend_cap": "pause",
        },
        "runtime_qc_report": {
            "artifact_digest": digest,
            "passed": True,
            "verdict": "PASS",
            "execution_type": "subprocess",
            "source": "test",
            "verified_scope_detail": "tests",
            "deployment_safe": True,
            "harness_version": phases_runtime.RQCA_HARNESS_VERSION,
            "qc_assessment": {"qc_verdict": "PASS", "deployment_safe": True},
        },
    }

    mission = MissionRecord(
        mission_id="mission-a10-cached",
        state=MissionState.verified,
        prompt="Build app",
        requested_target_language="python",
        metadata=dict(base_meta),
        created_at="2026-12-16T00:00:00Z",
    )

    try:
        # 1) New ledger spend exceeds cap even though runtime_qc_report is cached PASS
        monkeypatch.setattr(
            llm_cost_ledger,
            "get_mission_token_usage",
            AsyncMock(return_value={"estimated_cost_usd": 0.95}),
        )
        _m1, ready1, _r1 = await phases_runtime._prepare_runtime_qc(
            app=app, settings=settings, mission=mission
        )
        assert ready1 is False
        assert persisted_updates[-1]["spend_cap_hit"] is True
        assert persisted_updates[-1]["spend_cap"]["state"] == "pause"

        # 2) Ledger outage fails closed under pause policy
        mission.metadata = dict(base_meta)
        monkeypatch.setattr(
            llm_cost_ledger,
            "get_mission_token_usage",
            AsyncMock(side_effect=RuntimeError("pgbouncer down")),
        )
        _m2, ready2, _r2 = await phases_runtime._prepare_runtime_qc(
            app=app, settings=settings, mission=mission
        )
        assert ready2 is False
        assert persisted_updates[-1]["spend_cap_hit"] is True
        assert persisted_updates[-1]["spend_cap"].get("ledger_error") == "RuntimeError"

        # 3) Explicit operator_override stays open even if ledger is unavailable
        mission.metadata = {
            **base_meta,
            "spend_cap": {"state": "over_cap_continue", "operator_override": True, "cap_usd": 0.8},
            "spend_cap_hit": False,
        }
        _m3, ready3, _r3 = await phases_runtime._prepare_runtime_qc(
            app=app, settings=settings, mission=mission
        )
        assert ready3 is True
        assert _r3 == base_meta["runtime_qc_report"]

        # 4) A spend override cannot authorize a pass for an unknown code revision.
        legacy = {**mission.metadata, "runtime_qc_report": dict(_r3)}
        legacy["runtime_qc_report"].pop("artifact_digest")
        assert await phases_runtime._handle_cached_runtime_qc(
            settings=settings, mission=mission, metadata=legacy, cached_report=legacy["runtime_qc_report"],
        ) is None
        assert "runtime_qc_report" not in legacy
    finally:
        llm_cost_ledger.clear_mission_spend_policy("mission-a10-cached")


@pytest.mark.asyncio
async def test_concurrent_spend_reservations_allow_only_one_and_release_idempotently(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A10: parallel calls competing for remaining budget reserve atomically."""
    mission_id = "mission-a10-concurrent"
    llm_cost_ledger.clear_mission_spend_policy(mission_id)
    llm_cost_ledger.register_mission_spend_policy(
        mission_id, cap_usd=1.0, policy="pause", operator_override=False
    )
    monkeypatch.setattr(
        llm_cost_ledger,
        "get_mission_token_usage",
        AsyncMock(return_value={"estimated_cost_usd": 0.70}),
    )

    try:
        r1, r2 = await asyncio.gather(
            llm_cost_ledger.try_reserve_mission_spend(
                settings=object(),
                mission_id=mission_id,
                estimated_usd=0.25,
                reservation_id="req-1",
            ),
            llm_cost_ledger.try_reserve_mission_spend(
                settings=object(),
                mission_id=mission_id,
                estimated_usd=0.25,
                reservation_id="req-2",
            ),
        )
        outcomes = sorted([r1, r2])
        assert outcomes == [(False, "spend_cap_exceeded"), (True, "reserved")]

        # Idempotent release frees budget again
        await llm_cost_ledger.release_mission_spend_reservation(mission_id, "req-1")
        await llm_cost_ledger.release_mission_spend_reservation(mission_id, "req-2")
        await llm_cost_ledger.release_mission_spend_reservation(mission_id, "req-1")

        ok_after, reason_after = await llm_cost_ledger.try_reserve_mission_spend(
            settings=object(),
            mission_id=mission_id,
            estimated_usd=0.25,
            reservation_id="req-3",
        )
        assert (ok_after, reason_after) == (True, "reserved")
    finally:
        llm_cost_ledger.clear_mission_spend_policy(mission_id)


@pytest.mark.asyncio
async def test_call_provider_blocks_dispatch_when_spend_reservation_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A10: _call_provider skips outbound HTTP backend when pre-call reservation fails."""
    mission_id = "mission-a10-provider-block"
    llm_cost_ledger.clear_mission_spend_policy(mission_id)
    llm_cost_ledger.register_mission_spend_policy(
        mission_id, cap_usd=0.50, policy="pause", operator_override=False
    )
    monkeypatch.setattr(
        llm_cost_ledger,
        "get_mission_token_usage",
        AsyncMock(return_value={"estimated_cost_usd": 0.49}),
    )
    backend_spy = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(providers, "_call_gemini", backend_spy)

    tok = providers.current_mission_id.set(mission_id)
    try:
        res = await providers._call_provider(
            provider="gemini",
            model="gemini-4-neon",
            prompt="hello " * 100,
            call_context="unit-test",
            max_tokens=4096,
        )
        assert res is None
        assert backend_spy.await_count == 0
    finally:
        providers.current_mission_id.reset(tok)
        llm_cost_ledger.clear_mission_spend_policy(mission_id)


def test_stage_workspace_helpers_block_path_escape_and_write_safe_files(tmp_path: Path) -> None:
    """A16: extracted sync staging helpers enforce workspace containment cleanly."""
    eq_dir = tmp_path / "eq"
    eq_dir.mkdir()
    stdin_path = _stage_equivalence_workspace(
        tmpdir=str(eq_dir),
        artifact_filename="main.py",
        primary="print('ok')\n",
        siblings={
            "pkg/helper.py": "VALUE = 1\n",
            "../../etc/passwd": "bad",
        },
        reserved_names={"main.py"},
        stdin_text="42\n",
    )
    assert stdin_path is not None
    assert (eq_dir / "main.py").is_file()
    assert (eq_dir / "pkg" / "helper.py").is_file()
    assert not (tmp_path / "etc" / "passwd").exists()

    rqca_dir = tmp_path / "rqca"
    rqca_dir.mkdir()
    _stage_rqca_workspace(
        tmpdir=str(rqca_dir),
        filename="app.py",
        code="print('app')\n",
        test_code="def test_ok(): assert True\n",
        testdata_manifest={"invocation_args": ["input.txt", "--flag"]},
        bundle_siblings={"util.py": "def helper(): return 1\n"},
        bundle_tree={
            "src/sub.py": "X = 2\n",
            "../escape.py": "NO",
        },
    )
    assert (rqca_dir / "app.py").is_file()
    assert (rqca_dir / "test_app.py").is_file()
    assert (rqca_dir / "util.py").is_file()
    assert (rqca_dir / "src" / "sub.py").is_file()
    assert (rqca_dir / "input.txt").is_file()
    assert not (tmp_path / "escape.py").exists()
