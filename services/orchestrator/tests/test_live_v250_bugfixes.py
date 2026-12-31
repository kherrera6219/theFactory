"""Regression tests for the 8 real bugs discovered in live Tests 1-6 (v2.5.0)."""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from orchestrator.aim_generator import _parse_source_bundle
from orchestrator.build_tiers import attach_build_tier_to_feature_contract, resolve_build_tier
from orchestrator.mission_attention import is_completion_blocked
from orchestrator.mission_flow_v2 import lifecycle as v2_lifecycle
from orchestrator.mission_flow_v2 import phases_build as v2_build
from orchestrator.mission_flow_v2 import phases_delivery as v2_delivery
from orchestrator.mission_flow_v2 import phases_intake as v2_intake
from orchestrator.mission_flow_v2 import phases_runtime as v2_runtime
from orchestrator.models import MissionRecord, MissionState


def _make_settings(**overrides: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "mission_flow_v2_enabled": True,
        "transition_step_seconds": 0.0,
        "security_engineering_enabled": True,
        "security_qc_enforcement_enabled": False,
        "requirement_validation_enforcement_enabled": False,
        "visual_qc_enabled": False,
        "visual_qc_enforcement_enabled": False,
        "expanded_roster_enabled": True,
        "pod_e_legacy_analysis_enabled": True,
        "expanded_roles_llm_enabled": False,
        "port_two_phase_enabled": True,
        "neo4j_enabled": True,
        "event_driven_control_plane_enabled": False,
        "documentation_pack_enabled": False,
        "pm_auto_accept_defaults_enabled": True,
        "mission_equivalence_enforcement_enabled": False,
        "mission_security_compliance_enforcement_enabled": False,
        "mission_default_spend_cap_usd": None,
        "workspace_root": "",
        "delivery_dir": "output",
        "auto_transition_enabled": False,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _make_mission(
    mission_id: str = "mission-reg-1",
    *,
    state: MissionState = MissionState.verified,
    prompt: str = "Build a secure token vault in Python.",
    target_language: str = "python",
    metadata: dict[str, Any] | None = None,
) -> MissionRecord:
    return MissionRecord(
        mission_id=mission_id,
        prompt=prompt,
        requested_target_language=target_language,
        metadata=dict(metadata or {}),
        state=state,
        created_at=datetime.now(UTC),
    )


def _make_app(settings: Any) -> SimpleNamespace:
    return SimpleNamespace(state=SimpleNamespace(settings=settings, redis_ready=False, redis=None))


# ── Bug #1: Explicit build_tier preserved & enterprise_grade blocking gates ──


def test_resolve_and_attach_build_tier_honor_explicit_caller_tier() -> None:
    assert (
        resolve_build_tier(
            "Build a simple token vault in Python",
            feature_contract={"build_tier": "full_v1"},
            explicit_build_tier="enterprise_grade",
        )
        == "enterprise_grade"
    )
    contract = attach_build_tier_to_feature_contract(
        {"intake_status": "ready", "build_tier": "full_v1"},
        prompt="Build a simple token vault in Python",
        explicit_build_tier="enterprise_grade",
    )
    assert contract["build_tier"] == "enterprise_grade"
    assert contract["recommended_depth_mode"] == "REGULATED"


@pytest.mark.asyncio
async def test_pm_intake_preserves_explicit_enterprise_grade_tier() -> None:
    settings = _make_settings()
    app = _make_app(settings)
    mission = _make_mission(
        state=MissionState.queued,
        metadata={"build_tier": "enterprise_grade", "mission_type": "BUILD_NEW"},
    )
    captured_fc_kwargs: dict[str, Any] = {}

    async def _fake_gen_fc(**kwargs: Any) -> dict[str, Any]:
        captured_fc_kwargs.update(kwargs)
        return {
            "title": "Token Vault",
            "summary": "Secure token vault.",
            "intake_status": "ready",
            "ambiguity_score": 0.1,
            "build_tier": "full_v1",
            "functional_requirements": ["store tokens"],
            "acceptance_criteria": ["tokens persist"],
        }

    with (
        patch("orchestrator.mission_flow_v2.phases_intake._pkg") as mock_pkg,
        patch("orchestrator.workspace.bind_mission_workspace", return_value=None),
    ):
        pkg = mock_pkg.return_value
        pkg.storage.fetch_mission = lambda _s, _id: mission
        pkg.storage.update_mission_metadata = (
            lambda _s, _id, md: setattr(mission, "metadata", md) or mission
        )
        pkg.generate_pm_feature_contract = _fake_gen_fc
        pkg.record_audit_event = AsyncMock()
        ok = await v2_intake._prepare_pm_intake(
            app=app,
            settings=settings,
            validator=MagicMock(),
            emit_state_event_fn=AsyncMock(),
            mission_id=mission.mission_id,
        )

    assert ok is True
    assert captured_fc_kwargs["explicit_build_tier"] == "enterprise_grade"
    assert mission.metadata["build_tier"] == "enterprise_grade"
    assert mission.metadata["build_tier_explicit"] is True
    assert mission.metadata["feature_contract"]["build_tier"] == "enterprise_grade"


@pytest.mark.asyncio
async def test_security_qc_and_requirement_validation_block_enterprise_grade() -> None:
    settings = _make_settings(neo4j_enabled=True)
    app = _make_app(settings)
    mission = _make_mission(
        state=MissionState.verified,
        metadata={
            "build_tier": "enterprise_grade",
            "generated_output": {"generated_code": "def f(): pass\n", "language": "python"},
            "security_qc_report": {"verdict": "FAIL", "findings": [{"severity": "high"}]},
            "security_qc_blocked": True,
        },
    )
    neo4j_calls: list[tuple[Any, ...]] = []
    inserted_events: list[str] = []

    with (
        patch("orchestrator.mission_flow_v2.lifecycle._pkg") as mock_pkg,
        patch("orchestrator.mission_flow_v2.lifecycle.quarantine_blocked_delivery"),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_equivalence_report",
            new=AsyncMock(return_value=(mission, True, {"report_id": "eq-1"})),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_security_compliance_report",
            new=AsyncMock(return_value=(mission, True, {"report_id": "sc-1"})),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_dependency_absorption_reports",
            new=AsyncMock(return_value=(mission, True, {"report_id": "da-1"})),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_depabs_execution",
            new=AsyncMock(return_value=mission),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_runtime_qc",
            new=AsyncMock(return_value=(mission, False, {"verdict": "PASS"})),
        ),
        patch(
            "orchestrator.neo4j_store.upsert_audit_report",
            side_effect=lambda *args: neo4j_calls.append(args),
        ),
    ):
        pkg = mock_pkg.return_value
        pkg.storage.fetch_mission = lambda _s, _id: mission
        pkg.storage.merge_mission_metadata_fields = (
            lambda _s, _id, fields: setattr(mission, "metadata", {**mission.metadata, **fields}) or mission
        )
        pkg.storage.update_mission_metadata = (
            lambda _s, _id, md: setattr(mission, "metadata", md) or mission
        )
        pkg.storage.insert_mission_event = (
            lambda _s, _id, _prev, _new, evt: inserted_events.append(evt)
        )
        ready = await v2_lifecycle._advance_verified_to_complete(
            app=app,
            settings=settings,
            validator=MagicMock(),
            emit_state_event_fn=AsyncMock(),
            mission_id=mission.mission_id,
            completion_check_fn=AsyncMock(return_value=(True, {})),
        )

    assert ready is False
    assert mission.metadata["completion_blocked"] is True
    assert "Security QC failed" in mission.metadata["block_reason"]
    assert "MISSION_COMPLETION_BLOCKED" in inserted_events
    assert "MISSION_RUNTIME_QC_BLOCKED" in inserted_events
    assert neo4j_calls and neo4j_calls[0][2] == "blocked-security_qc"
    assert is_completion_blocked(mission.state, mission.metadata) is True


@pytest.mark.asyncio
async def test_maybe_run_security_qc_persists_blocking_flag_before_return() -> None:
    settings = _make_settings()
    app = _make_app(settings)
    mission = _make_mission(
        metadata={"build_tier": "enterprise_grade", "security_qc_repair_attempted": True}
    )
    saved_snapshots: list[dict[str, Any]] = []

    with (
        patch("orchestrator.mission_flow_v2.phases_runtime._pkg") as mock_pkg,
        patch(
            "orchestrator.security_engineering.run_security_qc_audit",
            new=AsyncMock(
                return_value={
                    "verdict": "FAIL",
                    "high_critical_count": 2,
                    "findings": [{"severity": "high"}],
                    "needs_security_repair": False,
                }
            ),
        ),
        patch("orchestrator.audit_events.record_support_agent_action", new=AsyncMock()),
    ):
        mock_pkg.return_value.storage.update_mission_metadata = (
            lambda _s, _id, md: saved_snapshots.append(dict(md)) or mission
        )
        _updated, should_block = await v2_runtime._maybe_run_security_qc_and_repair(
            app=app,
            settings=settings,
            mission=mission,
            metadata=mission.metadata,
            generated_output={"generated_code": "x = 1\n", "language": "python"},
            manifest={},
            target_language="python",
        )

    assert should_block is True
    assert saved_snapshots
    assert saved_snapshots[-1]["security_qc_blocked"] is True
    assert saved_snapshots[-1]["security_qc_report"]["blocking"] is True


# ── Bug #2: Dockerfile creates & chowns /data/knowledge-packs ───────────────


def test_orchestrator_dockerfile_owns_knowledge_packs_dir() -> None:
    dockerfile = (
        Path(__file__).resolve().parents[1] / "Dockerfile"
    ).read_text(encoding="utf-8")
    assert "mkdir -p /data/knowledge-packs" in dockerfile
    assert "chown -R appuser:appuser /app /data/knowledge-packs" in dockerfile


# ── Bug #3: Orchestrator POST /missions validates metadata.mission_type ─────


def test_create_mission_rejects_invalid_metadata_mission_type() -> None:
    import orchestrator.main  # noqa: F401
    from orchestrator.auth import AuthContext
    from orchestrator.routes import missions as missions_routes

    app = FastAPI()
    app.state.settings = _make_settings()
    app.state.redis = None
    app.state.protocol_ready = False
    app.include_router(missions_routes.router)
    app.dependency_overrides[missions_routes.INTERNAL_AUTH_DEP.dependency] = lambda: AuthContext(
        api_key="test-key", roles={"internal"}
    )
    upserts: list[Any] = []

    with (
        patch("orchestrator.main._ensure_db_ready", new=AsyncMock(return_value=(False, True))),
        patch("orchestrator.main.start_lifecycle_task"),
        patch("orchestrator.routes.missions.bind_mission_workspace", return_value=None),
        patch("orchestrator.routes.missions.record_audit_event", new=AsyncMock()),
        patch(
            "orchestrator.routes.missions.storage.upsert_mission",
            side_effect=lambda *args: upserts.append(args),
        ),
        patch("orchestrator.routes.missions.storage.insert_mission_event"),
    ):
        client = TestClient(app)
        bad_resp = client.post(
            "/missions",
            json={
                "mission_id": "mission-bad-type",
                "prompt": "Build a ledger",
                "metadata": {"mission_type": "NEW_BUILD"},
            },
        )
        assert bad_resp.status_code == 422
        assert "NEW_BUILD" in bad_resp.text
        assert upserts == []

        ok_resp = client.post(
            "/missions",
            json={
                "mission_id": "mission-alias-type",
                "prompt": "Fix a bug in ledger",
                "metadata": {"mission_type": "BUG_FIX"},
            },
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["mission_type"] == "DEBUG_REPAIR"
        assert ok_resp.json()["metadata"]["mission_type"] == "DEBUG_REPAIR"
        assert len(upserts) == 1


# ── Bug #4: PORT two-phase runs Pod E & equivalence block flags attention ────


@pytest.mark.asyncio
async def test_port_extraction_runs_pod_e_even_on_prototype_mvp() -> None:
    cobol_code = (
        "IDENTIFICATION DIVISION.\n"
        "PROGRAM-ID. PAYCALC.\n"
        "WORKING-STORAGE SECTION.\n"
        "01 AMT PIC 9(7)V99 COMP-3.\n"
        "01 ALT REDEFINES AMT PIC X(5).\n"
        "PROCEDURE DIVISION.\n"
        "EXEC CICS RETURN END-EXEC.\n"
    )
    settings = _make_settings()
    app = _make_app(settings)
    mission = _make_mission(
        state=MissionState.specialist_assigned,
        prompt="Port legacy COBOL payroll calculation to Python",
        target_language="python",
        metadata={
            "mission_type": "PORT",
            "build_tier": "prototype_mvp",
            "port_phase": "extraction",
            "port_target_language": "python",
            "source_code": cobol_code,
            "source_filename": "paycalc.cob",
        },
    )

    with (
        patch("orchestrator.mission_flow_v2.phases_build._pkg") as mock_pkg,
        patch(
            "orchestrator.mission_flow_v2.phases_build.run_port_extraction_phase",
            new=AsyncMock(return_value={"port_phase": "generation", "port_source_logicnodes": []}),
        ),
        patch("orchestrator.audit_events.record_support_agent_action", new=AsyncMock()),
    ):
        mock_pkg.return_value.storage.fetch_mission = lambda _s, _id: mission
        mock_pkg.return_value.storage.update_mission_metadata = (
            lambda _s, _id, md: setattr(mission, "metadata", md) or mission
        )
        ok = await v2_build._prepare_specialist_plan(
            app=app,
            settings=settings,
            validator=MagicMock(),
            emit_state_event_fn=AsyncMock(),
            mission_id=mission.mission_id,
        )

    assert ok is True
    assert "cobol" in mission.metadata["pod_e_analysis"]["dialects"]
    assert "mainframe" in mission.metadata["pod_e_analysis"]["dialects"]
    cobol_report = next(
        r
        for r in mission.metadata["pod_e_analysis"]["dialect_reports"]
        if r["dialect"] == "cobol"
    )
    assert cobol_report["matched_files"] == ["paycalc.cob"]
    assert any("COMP-3" in item for item in cobol_report["unsupported_constructs"])
    assert any("REDEFINES" in item for item in cobol_report["unsupported_constructs"])
    assert any("EXEC CICS" in item for item in cobol_report["unsupported_constructs"])


@pytest.mark.asyncio
async def test_equivalence_block_sets_completion_blocked_and_quarantines() -> None:
    settings = _make_settings(neo4j_enabled=True)
    app = _make_app(settings)
    mission = _make_mission(state=MissionState.verified)
    inserted_events: list[str] = []
    quarantined: list[str] = []

    with (
        patch("orchestrator.mission_flow_v2.lifecycle._pkg") as mock_pkg,
        patch(
            "orchestrator.mission_flow_v2.lifecycle.quarantine_blocked_delivery",
            side_effect=lambda _s, mid: quarantined.append(mid),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_equivalence_report",
            new=AsyncMock(
                return_value=(
                    mission,
                    False,
                    {"report_id": "eq-fail", "status": "blocked", "summary": "Behavioural mismatch"},
                )
            ),
        ),
        patch("orchestrator.neo4j_store.upsert_audit_report"),
    ):
        pkg = mock_pkg.return_value
        pkg.storage.fetch_mission = lambda _s, _id: mission
        pkg.storage.merge_mission_metadata_fields = (
            lambda _s, _id, fields: setattr(mission, "metadata", {**mission.metadata, **fields}) or mission
        )
        pkg.storage.update_mission_metadata = (
            lambda _s, _id, md: setattr(mission, "metadata", md) or mission
        )
        pkg.storage.insert_mission_event = (
            lambda _s, _id, _prev, _new, evt: inserted_events.append(evt)
        )
        ready = await v2_lifecycle._advance_verified_to_complete(
            app=app,
            settings=settings,
            validator=MagicMock(),
            emit_state_event_fn=AsyncMock(),
            mission_id=mission.mission_id,
            completion_check_fn=AsyncMock(return_value=(True, {})),
        )

    assert ready is False
    assert quarantined == [mission.mission_id]
    assert mission.metadata["completion_blocked"] is True
    assert mission.metadata["block_reason"] == "Behavioural mismatch"
    assert "MISSION_COMPLETION_BLOCKED" in inserted_events
    assert "MISSION_EQUIVALENCE_BLOCKED" in inserted_events
    assert is_completion_blocked(mission.state, mission.metadata) is True


# ── Bug #5: aim_generator honors source_filename & _extract_expanded_source_inputs ─


def test_parse_source_bundle_and_pod_e_source_extraction_honor_filename() -> None:
    files = _parse_source_bundle("IDENTIFICATION DIVISION.\n", source_filename="payroll.cob")
    assert files[0]["path"] == "payroll.cob"

    src, paths = v2_build._extract_expanded_source_inputs(
        {
            "source_code": "IDENTIFICATION DIVISION.\n",
            "source_filename": "payroll.cob",
            "application_intelligence_map": {"files": [{"path": "inline_source.txt"}]},
        }
    )
    assert "IDENTIFICATION DIVISION" in src
    assert paths == ["payroll.cob"]


# ── Bug #6: _prepare_delivery_summary syncs completed mission to Neo4j ──────


@pytest.mark.asyncio
async def test_prepare_delivery_summary_syncs_neo4j_graph() -> None:
    settings = _make_settings(neo4j_enabled=True)
    app = _make_app(settings)
    mission = _make_mission(
        state=MissionState.verified,
        metadata={
            "build_tier": "full_v1",
            "output_mode": "ANALYZE_ONLY",
            "generated_output": {
                "files": [{"path": "app.py", "content": "pass\n"}],
                "language": "python",
            },
        },
    )
    audit_calls: list[tuple[Any, ...]] = []
    knowledge_calls: list[tuple[Any, ...]] = []

    with (
        patch("orchestrator.mission_flow_v2.phases_delivery._pkg") as mock_pkg,
        patch(
            "orchestrator.mission_flow_v2.phases_delivery._send_omega_handoff",
            new=AsyncMock(),
        ),
        patch(
            "orchestrator.neo4j_store.upsert_audit_report",
            side_effect=lambda *args: audit_calls.append(args),
        ),
        patch(
            "orchestrator.neo4j_store.upsert_knowledge",
            side_effect=lambda *args: knowledge_calls.append(args),
        ),
    ):
        pkg = mock_pkg.return_value
        pkg.storage.list_build_artifacts = lambda *_a: []
        pkg.storage.update_mission_metadata = (
            lambda _s, _id, md: setattr(mission, "metadata", md) or mission
        )
        pkg.generate_pm_delivery_summary = AsyncMock(
            return_value={
                "delivery_title": "Ledger",
                "summary": "Delivered ledger.",
                "source": "llm",
                "criteria_met": [],
            }
        )
        pkg.record_audit_event = AsyncMock()
        await v2_delivery._prepare_delivery_summary(app=app, settings=settings, mission=mission)

    assert len(audit_calls) == 1
    assert audit_calls[0][2] == f"delivery-{mission.mission_id}"
    assert audit_calls[0][3] == "COMPLETE"
    assert len(knowledge_calls) == 1
    assert knowledge_calls[0][2] == f"delivery-summary-{mission.mission_id}"


# ── Bug #8: Caller-supplied spend_cap_usd overrides 4x server quote ─────────


@pytest.mark.asyncio
async def test_refresh_spend_cap_honors_caller_spend_cap_usd_override() -> None:
    settings = _make_settings()
    metadata: dict[str, Any] = {
        "spend_cap_usd": 0.001,
        "on_spend_cap": "pause",
        "feature_contract": {
            "cost_estimate": {"likely_usd": 0.29274, "cap_usd": 1.17096},
            "on_spend_cap": "continue",
        },
    }
    with (
        patch(
            "orchestrator.llm_cost_ledger.get_mission_token_usage",
            new=AsyncMock(return_value={"estimated_cost_usd": 0.05}),
        ),
        patch("orchestrator.llm_cost_ledger.register_mission_spend_policy"),
    ):
        state, changed = await v2_runtime._refresh_spend_cap_state(
            settings=settings,
            mission_id="mission-cap-test",
            metadata=metadata,
        )

    assert state == "pause"
    assert changed is True
    assert metadata["spend_cap_hit"] is True
    assert metadata["spend_cap"]["cap_usd"] == 0.001
    assert metadata["spend_cap"]["policy"] == "pause"


@pytest.mark.asyncio
async def test_try_reserve_mission_spend_records_and_clears_spend_cap_block() -> None:
    from orchestrator import llm_cost_ledger as ledger

    mid = "mission-spend-block-rec"
    ledger.register_mission_spend_policy(mid, cap_usd=0.01, policy="pause")
    try:
        with patch(
            "orchestrator.llm_cost_ledger.get_mission_token_usage",
            new=AsyncMock(return_value={"estimated_cost_usd": 0.008}),
        ):
            ok, reason = await ledger.try_reserve_mission_spend(
                settings=_make_settings(),
                mission_id=mid,
                estimated_usd=0.005,
                reservation_id="res-1",
            )
        assert ok is False
        assert reason == "spend_cap_exceeded"
        block = ledger.get_mission_spend_cap_block(mid)
        assert block is not None
        assert block["cap_usd"] == 0.01
        assert block["actual_usd"] == 0.008
        assert pytest.approx(block["projected_usd"], rel=1e-6) == 0.013
        assert block["policy"] == "pause"
    finally:
        ledger.clear_mission_spend_policy(mid)

    assert ledger.get_mission_spend_cap_block(mid) is None


@pytest.mark.asyncio
async def test_fail_mission_without_code_surfaces_spend_cap_exceeded() -> None:
    from orchestrator import llm_cost_ledger as ledger

    mid = "mission-fail-spend-cap"
    settings = _make_settings()
    app = _make_app(settings)
    mission = _make_mission(mission_id=mid, state=MissionState.specialist_assigned)
    ledger.register_mission_spend_policy(mid, cap_usd=0.001, policy="pause")
    try:
        with (
            patch(
                "orchestrator.llm_cost_ledger.get_mission_token_usage",
                new=AsyncMock(return_value={"estimated_cost_usd": 0.1063}),
            ),
            patch("orchestrator.mission_flow_v2.phases_build._pkg") as mock_pkg,
            patch(
                "orchestrator.llm_delegation.health.quota_exhausted_providers",
                return_value={},
            ),
        ):
            ok, reason = await ledger.try_reserve_mission_spend(
                settings=settings,
                mission_id=mid,
                estimated_usd=0.02,
                reservation_id="res-2",
            )
            assert ok is False and reason == "spend_cap_exceeded"
            mock_pkg.return_value.storage.update_mission_metadata = (
                lambda _s, _id, md: setattr(mission, "metadata", md) or mission
            )
            mock_pkg.return_value.storage.transition_mission_state = (
                lambda _s, _id, _old, new_state, _evt: setattr(mission, "state", new_state) or mission
            )
            result = await v2_build._fail_mission_without_code(
                app=app,
                settings=settings,
                validator=MagicMock(),
                emit_state_event_fn=AsyncMock(),
                mission=mission,
                mission_id=mid,
                metadata=mission.metadata,
                generated_output={"source": "fallback", "model": "gemini-4-neon", "failed_slice_id": "slice-1"},
                specialist_agent_id="AGENT-14-PYTHON",
            )
    finally:
        ledger.clear_mission_spend_policy(mid)

    assert result is False
    assert "mission spend cap exceeded" in mission.metadata["failure_reason"]
    assert "$0.1063 spent" in mission.metadata["failure_reason"]
    assert "$0.0010 cap" in mission.metadata["failure_reason"]
    assert mission.metadata["spend_cap_hit"] is True
    assert mission.metadata["spend_cap"]["state"] == "pause"
    last_details = mission.metadata["chain_trace"][-1]["details"]
    assert last_details["gate"] == "spend_cap"
    assert last_details["spend_cap_exceeded"]["cap_usd"] == 0.001


# ── Post-repair equivalence / security compliance gates & HMAC Bus signing ──


@pytest.mark.asyncio
async def test_post_repair_equivalence_failure_blocks_completion() -> None:
    settings = _make_settings(neo4j_enabled=False)
    app = _make_app(settings)
    mission = _make_mission(state=MissionState.verified)
    inserted_events: list[str] = []
    quarantined: list[str] = []
    delivery_mock = AsyncMock(return_value=mission)

    with (
        patch("orchestrator.mission_flow_v2.lifecycle._pkg") as mock_pkg,
        patch(
            "orchestrator.mission_flow_v2.lifecycle.quarantine_blocked_delivery",
            side_effect=lambda _s, mid: quarantined.append(mid),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_equivalence_report",
            new=AsyncMock(
                side_effect=[
                    (mission, True, {"report_id": "eq-pre"}),
                    (mission, False, {"report_id": "eq-post", "status": "blocked", "summary": "Post-repair mismatch"}),
                ]
            ),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_security_compliance_report",
            new=AsyncMock(return_value=(mission, True, {"report_id": "sc-pre"})),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_dependency_absorption_reports",
            new=AsyncMock(return_value=(mission, True, {"report_id": "da-1"})),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_depabs_execution",
            new=AsyncMock(return_value=mission),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_runtime_qc",
            new=AsyncMock(return_value=(mission, True, {"verdict": "PASS", "repair_succeeded": True})),
        ),
        patch("orchestrator.mission_flow_v2.lifecycle._prepare_delivery_summary", new=delivery_mock),
    ):
        pkg = mock_pkg.return_value
        pkg.storage.fetch_mission = lambda _s, _id: mission
        pkg.storage.merge_mission_metadata_fields = (
            lambda _s, _id, fields: setattr(mission, "metadata", {**mission.metadata, **fields}) or mission
        )
        pkg.storage.update_mission_metadata = (
            lambda _s, _id, md: setattr(mission, "metadata", md) or mission
        )
        pkg.storage.insert_mission_event = (
            lambda _s, _id, _prev, _new, evt: inserted_events.append(evt)
        )
        ready = await v2_lifecycle._advance_verified_to_complete(
            app=app,
            settings=settings,
            validator=MagicMock(),
            emit_state_event_fn=AsyncMock(),
            mission_id=mission.mission_id,
            completion_check_fn=AsyncMock(return_value=(True, {})),
        )

    assert ready is False
    assert delivery_mock.await_count == 0
    assert quarantined == [mission.mission_id]
    assert mission.metadata["completion_blocked"] is True
    assert mission.metadata["block_reason"] == "Post-repair mismatch"
    assert "MISSION_COMPLETION_BLOCKED" in inserted_events
    assert "MISSION_EQUIVALENCE_BLOCKED" in inserted_events


@pytest.mark.asyncio
async def test_post_repair_security_compliance_failure_blocks_completion() -> None:
    settings = _make_settings(neo4j_enabled=False)
    app = _make_app(settings)
    mission = _make_mission(state=MissionState.verified)
    inserted_events: list[str] = []
    quarantined: list[str] = []
    sec_calls: list[dict[str, Any]] = []
    delivery_mock = AsyncMock(return_value=mission)

    async def _fake_sec(*, force_refresh: bool = False, **_kwargs: Any) -> tuple[Any, bool, dict[str, Any]]:
        sec_calls.append({"force_refresh": force_refresh})
        if len(sec_calls) == 1:
            return mission, True, {"report_id": "sc-pre"}
        return mission, False, {"report_id": "sc-post", "status": "blocked", "summary": "Post-repair secret leak"}

    with (
        patch("orchestrator.mission_flow_v2.lifecycle._pkg") as mock_pkg,
        patch(
            "orchestrator.mission_flow_v2.lifecycle.quarantine_blocked_delivery",
            side_effect=lambda _s, mid: quarantined.append(mid),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_equivalence_report",
            new=AsyncMock(return_value=(mission, True, {"report_id": "eq-ok"})),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_security_compliance_report",
            new=_fake_sec,
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_dependency_absorption_reports",
            new=AsyncMock(return_value=(mission, True, {"report_id": "da-1"})),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_depabs_execution",
            new=AsyncMock(return_value=mission),
        ),
        patch(
            "orchestrator.mission_flow_v2.lifecycle._prepare_runtime_qc",
            new=AsyncMock(return_value=(mission, True, {"verdict": "PASS", "repair_succeeded": True})),
        ),
        patch("orchestrator.mission_flow_v2.lifecycle._prepare_delivery_summary", new=delivery_mock),
    ):
        pkg = mock_pkg.return_value
        pkg.storage.fetch_mission = lambda _s, _id: mission
        pkg.storage.merge_mission_metadata_fields = (
            lambda _s, _id, fields: setattr(mission, "metadata", {**mission.metadata, **fields}) or mission
        )
        pkg.storage.update_mission_metadata = (
            lambda _s, _id, md: setattr(mission, "metadata", md) or mission
        )
        pkg.storage.insert_mission_event = (
            lambda _s, _id, _prev, _new, evt: inserted_events.append(evt)
        )
        ready = await v2_lifecycle._advance_verified_to_complete(
            app=app,
            settings=settings,
            validator=MagicMock(),
            emit_state_event_fn=AsyncMock(),
            mission_id=mission.mission_id,
            completion_check_fn=AsyncMock(return_value=(True, {})),
        )

    assert ready is False
    assert sec_calls == [{"force_refresh": False}, {"force_refresh": True}]
    assert delivery_mock.await_count == 0
    assert quarantined == [mission.mission_id]
    assert mission.metadata["completion_blocked"] is True
    assert mission.metadata["block_reason"] == "Post-repair secret leak"
    assert "MISSION_COMPLETION_BLOCKED" in inserted_events
    assert "MISSION_SECURITY_COMPLIANCE_BLOCKED" in inserted_events


@pytest.mark.asyncio
async def test_prepare_security_compliance_report_force_refresh_bypasses_cache() -> None:
    settings = _make_settings()
    app = _make_app(settings)
    mission = _make_mission(
        state=MissionState.verified,
        metadata={
            "generated_output": {"generated_code": "x = 1\n", "language": "python"},
            "security_compliance_report": {"report_id": "stale-pre", "blocking": False, "passed": True},
        },
    )
    rebuilt = {
        "report_id": "fresh-post",
        "status": "blocked",
        "passed": False,
        "blocking": True,
        "risk_level": "high",
        "findings": [{"id": "sec-1"}],
    }
    with (
        patch("orchestrator.mission_flow_v2.phases_delivery._pkg") as mock_pkg,
        patch(
            "orchestrator.mission_flow_v2.phases_delivery.build_security_compliance_report",
            return_value=rebuilt,
        ) as mock_build,
    ):
        mock_pkg.return_value.storage.update_mission_metadata = (
            lambda _s, _id, md: setattr(mission, "metadata", md) or mission
        )
        mock_pkg.return_value.record_audit_event = AsyncMock()
        _m_cached, ready_cached, rep_cached = await v2_delivery._prepare_security_compliance_report(
            app=app, settings=settings, mission=mission
        )
        assert ready_cached is True and rep_cached["report_id"] == "stale-pre"
        assert mock_build.call_count == 0

        _m_fresh, ready_fresh, rep_fresh = await v2_delivery._prepare_security_compliance_report(
            app=app, settings=settings, mission=mission, force_refresh=True
        )
        assert ready_fresh is False and rep_fresh["report_id"] == "fresh-post"
        assert mock_build.call_count == 1


def test_protocol_bus_producer_signs_with_per_agent_hmac_and_verifies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from orchestrator import protocol_bus_producer
    from protocol_bus import mcp_server

    class _FakeRedis:
        def __init__(self) -> None:
            self._seen: set[str] = set()

        async def set(self, key: str, *_args: Any, nx: bool = False, **_kwargs: Any) -> bool:
            if nx and key in self._seen:
                return False
            self._seen.add(key)
            return True

        async def publish(self, *_args: Any, **_kwargs: Any) -> int:
            return 1

        async def xlen(self, *_args: Any) -> int:
            return 0

        async def xadd(self, *_args: Any, **_kwargs: Any) -> str:
            return "1-0"

    monkeypatch.setattr(mcp_server, "MCP_API_KEY", "test-mcp-key")
    monkeypatch.setattr(mcp_server, "AGENT_HMAC_SIGNING_ENABLED", True)
    monkeypatch.setenv("AGENT_HMAC_SECRET_02_CEO", "super-secret-ceo-hmac-key")
    monkeypatch.setattr(mcp_server.app.state, "redis", _FakeRedis(), raising=False)
    monkeypatch.setattr(mcp_server.app.state, "redis_ready", True, raising=False)
    client = TestClient(mcp_server.app)

    class _FakeResp:
        def __init__(self, status: int) -> None:
            self.status = status

        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, *_a: Any) -> bool:
            return False

    seen_headers: list[dict[str, str]] = []

    def _fake_urlopen(req: Any, timeout: float = 5.0) -> _FakeResp:
        _ = timeout
        hdrs = {k.lower(): v for k, v in req.header_items()}
        seen_headers.append(hdrs)
        resp = client.post(
            "/send",
            content=req.data,
            headers=hdrs,
        )
        return _FakeResp(resp.status_code)

    settings = SimpleNamespace(
        protocol_bus_url="http://protocol-bus-mcp:8090",
        protocol_bus_api_key="test-mcp-key",
    )
    with patch("orchestrator.protocol_bus_producer.urlopen", side_effect=_fake_urlopen):
        ok_signed = protocol_bus_producer.send_alpha_directive(
            settings=settings,
            sender="AGENT-02-CEO",
            recipient="AGENT-12-PODA-MGR",
            target_pod="Pod A",
            directive_type="plan_ready",
            directive={"mission_id": "m-hmac-1"},
        )
        assert ok_signed is True
        assert seen_headers[-1].get("x-agent-signature")

        # Unsigned sender fails closed with HTTP 401 when signing is enabled
        monkeypatch.delenv("AGENT_HMAC_SECRET_02_CEO", raising=False)
        ok_unsigned = protocol_bus_producer.send_alpha_directive(
            settings=settings,
            sender="AGENT-02-CEO",
            recipient="AGENT-12-PODA-MGR",
            target_pod="Pod A",
            directive_type="plan_ready",
            directive={"mission_id": "m-hmac-2"},
        )
        assert ok_unsigned is False
        assert "x-agent-signature" not in seen_headers[-1]

        # Wrong secret also fails closed with HTTP 401
        monkeypatch.setenv("AGENT_HMAC_SECRET_02_CEO", "wrong-secret-value")
        monkeypatch.setenv("AGENT_HMAC_SECRET_02_CEO_SERVER", "unused")
        orig_secret_fn = mcp_server._agent_hmac_secret
        monkeypatch.setattr(mcp_server, "_agent_hmac_secret", lambda _aid: "super-secret-ceo-hmac-key")
        try:
            ok_wrong = protocol_bus_producer.send_alpha_directive(
                settings=settings,
                sender="AGENT-02-CEO",
                recipient="AGENT-12-PODA-MGR",
                target_pod="Pod A",
                directive_type="plan_ready",
                directive={"mission_id": "m-hmac-3"},
            )
            assert ok_wrong is False
        finally:
            monkeypatch.setattr(mcp_server, "_agent_hmac_secret", orig_secret_fn)
