from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..agent_scaling import all_partitions_complete
from ..llm_delegation import build_deploy_readiness_assessment
from ..llm_delegation import current_mission_id as _llm_current_mission_id
from ..llm_delegation import current_settings as _llm_current_settings
from ..mission_flow import CEO_AGENT_ID, append_chain_event, with_chain_defaults
from ..models import MissionState
from .base import (
    RUNTIME_PHASES,
    _chain_event_exists,
    _data_classification_scope,
    _merge_or_update_metadata,
    _resolve_data_classification,
    _setting_bool,
)
from .phases_build import (
    _ensure_verified_build_artifact,
    _persist_runtime_phase_artifact,
    _prepare_pod_assignment,
    _prepare_specialist_assignment,
    _prepare_specialist_plan,
    _produce_pod_group_standard,
    quarantine_blocked_delivery,
)
from .phases_delivery import (
    _prepare_delivery_summary,
    _prepare_equivalence_report,
    _prepare_security_compliance_report,
)
from .phases_intake import (
    _emit_partition_work_items,
    _prepare_ceo_delegation,
    _prepare_fetch_phase,
    _prepare_pm_intake,
)
from .phases_runtime import (
    _prepare_depabs_execution,
    _prepare_dependency_absorption_reports,
    _prepare_fusion,
    _prepare_runtime_qc,
)
from .runtime_gap import gap_blocks
from .transitions import (
    V2_TRANSITIONS,
)

LOGGER = logging.getLogger(__name__)


def _pkg() -> Any:
    """Return the public ``mission_flow_v2`` package module (see base._pkg)."""
    from .. import mission_flow_v2 as pkg

    return pkg


async def _advance_running_to_gating(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    mission_id: str,
) -> bool:
    mission = await asyncio.to_thread(_pkg().storage.fetch_mission, settings, mission_id)
    if mission is None:
        return False
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    if metadata.get("generation_degraded_blocked"):
        return False
    if metadata.get("scaling_active"):
        if not metadata.get("scaling_partition_events_emitted"):
            mission = await _emit_partition_work_items(
                app=app,
                settings=settings,
                validator=validator,
                mission=mission,
            )
            metadata = with_chain_defaults(
                mission.metadata,
                mission.requested_target_language,
            )
        if not all_partitions_complete(metadata):
            return False
    return True


async def _delta_audit_gate(*, settings: Any, mission: Any) -> tuple[bool, dict[str, Any]]:
    """Require a consumed Delta audit verdict before a mission may COMPLETE.

    Returns ``(True, {})`` unchanged when ``EVENT_DRIVEN_CONTROL_PLANE_ENABLED``
    is off, so the flag-off path is byte-identical.

    With the flag on, three states are distinguished, and only the first passes:
    a consumed passing verdict; a consumed failing verdict; and no verdict at
    all -- which is what a down consumer looks like. Treating "no verdict" as
    permission would recreate exactly the silent completion this gate exists to
    prevent.
    """
    # _setting_bool, not bool(getattr(...)): a non-bool settings value (a mock,
    # a stray string) must fall back to the default rather than read as True.
    # A gate that switches itself on because a value was the wrong type is a
    # gate that blocks missions nobody asked it to block.
    if not _setting_bool(settings, "event_driven_control_plane_enabled", False):
        return True, {}

    metadata = mission.metadata if isinstance(mission.metadata, dict) else {}
    gate = metadata.get("delta_audit_gate")
    if not isinstance(gate, dict):
        return False, {
            "reason": "no Delta audit verdict has been consumed for this mission",
            "gate": "delta_audit",
            "consumer": "protocol-bus-orchestrator",
            "hint": (
                "the Delta consumer may be down; the verdict must be consumed off "
                "the bus, not merely produced"
            ),
        }
    if not gate.get("passed"):
        return False, {
            "reason": "consumed Delta audit verdict did not pass",
            "gate": "delta_audit",
            "audit_result": gate.get("audit_result"),
            "pod": gate.get("pod"),
        }
    return True, {}


async def _emit_blocked_redis_event(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission: Any,
    mission_id: str,
    event_type: str,
    label: str,
) -> None:
    if app is None or emit_state_event_fn is None:
        return
    redis_ready = bool(getattr(app.state, "redis_ready", False))
    redis_client = getattr(app.state, "redis", None)
    if not (redis_ready and redis_client is not None):
        return
    try:
        await emit_state_event_fn(
            settings=settings,
            validator=validator,
            redis_client=redis_client,
            mission=mission,
            event_type=event_type,
        )
    except Exception as exc:
        LOGGER.warning(
            "v2: failed to emit %s block event for mission %s: %s",
            label,
            mission_id,
            exc,
            exc_info=True,
        )


async def _persist_blocked_mission_record(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission: Any,
    mission_id: str,
    meta: dict[str, Any],
    report_id: str,
    details: dict[str, Any],
    db_event_types: tuple[str, ...],
    redis_event_type: str,
    label: str,
) -> None:
    """Persist block metadata via row-locked merge, quarantine, record events, and sync Neo4j/Redis."""
    patch = {
        "completion_blocked": True,
        "block_reason": meta.get("block_reason"),
        "chain_trace": meta.get("chain_trace"),
        "last_chain_event_type": meta.get("last_chain_event_type"),
        "last_chain_event_at": meta.get("last_chain_event_at"),
    }
    storage_mod = _pkg().storage
    await asyncio.to_thread(
        _merge_or_update_metadata,
        storage_mod,
        settings,
        mission_id,
        patch,
        meta,
    )
    await asyncio.to_thread(quarantine_blocked_delivery, settings, mission_id)
    for db_event in db_event_types:
        await asyncio.to_thread(
            storage_mod.insert_mission_event,
            settings,
            mission_id,
            MissionState.verified,
            MissionState.verified,
            db_event,
        )
    await _sync_blocked_report_to_neo4j(settings, mission_id, report_id, details)
    await _emit_blocked_redis_event(
        app=app,
        settings=settings,
        validator=validator,
        emit_state_event_fn=emit_state_event_fn,
        mission=mission,
        mission_id=mission_id,
        event_type=redis_event_type,
        label=label,
    )


async def _record_verified_gate_block(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission: Any,
    mission_id: str,
    gate_name: str,
    event_type: str,
    report: dict[str, Any] | None,
    default_reason: str,
) -> bool:
    """Persist completion block, quarantine output, sync Neo4j, emit events, return False."""
    rep = report if isinstance(report, dict) else {}
    meta = with_chain_defaults(
        mission.metadata,
        mission.requested_target_language,
    )
    reason = str(rep.get("summary") or default_reason)
    details: dict[str, Any] = {
        "gate": gate_name,
        "reason": reason,
        "report_id": rep.get("report_id"),
        "status": rep.get("status"),
    }
    meta["completion_blocked"] = True
    meta["block_reason"] = reason
    append_chain_event(
        meta,
        event_type="MISSION_COMPLETION_BLOCKED",
        agent_id=CEO_AGENT_ID,
        details=details,
    )
    await _persist_blocked_mission_record(
        app=app,
        settings=settings,
        validator=validator,
        emit_state_event_fn=emit_state_event_fn,
        mission=mission,
        mission_id=mission_id,
        meta=meta,
        report_id=f"blocked-{gate_name}",
        details=details,
        db_event_types=("MISSION_COMPLETION_BLOCKED", event_type),
        redis_event_type=event_type,
        label=gate_name,
    )
    LOGGER.info(
        "v2: mission %s blocked by %s report %s",
        mission_id,
        gate_name,
        rep.get("report_id"),
    )
    return False


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _build_runtime_qc_block_details(
    qc_metadata: dict[str, Any],
    runtime_qc_report: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    spend_cap = qc_metadata.get("spend_cap")
    spend_cap_paused = bool(qc_metadata.get("spend_cap_hit")) or (
        isinstance(spend_cap, dict) and spend_cap.get("state") == "pause"
    )
    preservation = runtime_qc_report.get("preservation_report")
    if isinstance(preservation, dict) and preservation.get("verdict") in {
        "REGRESSED", "UNVERIFIABLE",
    }:
        return {
            "gate": "preservation",
            "reason": preservation.get("reason") or "Existing behaviour could not be verified",
            "verdict": preservation.get("verdict"),
            "qc_verdict": runtime_qc_report.get("verdict"),
        }, False
    if spend_cap_paused:
        cap = spend_cap if isinstance(spend_cap, dict) else {}
        return {
            "gate": "spend_cap",
            "reason": (
                "LLM spend passed the approved cap, so the mission is paused before completion"
            ),
            "actual_usd": cap.get("actual_usd"),
            "cap_usd": cap.get("cap_usd"),
            "quoted_usd": cap.get("quoted_usd"),
            "qc_verdict": runtime_qc_report.get("verdict"),
        }, True
    if qc_metadata.get("security_qc_blocked") is True:
        sec_rep = _dict_or_empty(qc_metadata.get("security_qc_report"))
        return {
            "gate": "security_qc",
            "reason": (
                f"Security QC failed (verdict={sec_rep.get('verdict') or 'FAIL'}, "
                f"findings={len(sec_rep.get('findings') or [])}); blocking completion"
            ),
            "verdict": sec_rep.get("verdict") or "FAIL",
            "high_critical_count": sec_rep.get("high_critical_count", 0),
            "qc_verdict": runtime_qc_report.get("verdict"),
        }, False
    if gap_blocks(qc_metadata):
        gap = _dict_or_empty(qc_metadata.get("gap_analysis_report"))
        return {
            "gate": "gap_analysis",
            "reason": gap.get("summary") or "Post-build gap analysis could not verify this revision",
            "verdict": gap.get("verdict") or "ERROR",
            "blocking_count": _dict_or_empty(gap.get("counts")).get("blocking", 0),
            "qc_verdict": runtime_qc_report.get("verdict"),
        }, False
    if qc_metadata.get("requirement_validation_blocked") is True:
        val_rep = _dict_or_empty(qc_metadata.get("requirement_validation_report"))
        return {
            "gate": "requirement_validation",
            "reason": (
                "Requirement validation failed "
                f"({val_rep.get('verified_count', 0)}/{val_rep.get('total_requirements', 0)} verified); "
                "blocking completion"
            ),
            "verdict": val_rep.get("verdict") or "FAIL",
            "verified_count": val_rep.get("verified_count", 0),
            "total_requirements": val_rep.get("total_requirements", 0),
            "qc_verdict": runtime_qc_report.get("verdict"),
        }, False
    if qc_metadata.get("visual_qc_blocked") is True:
        vis_rep = _dict_or_empty(qc_metadata.get("visual_qc_report"))
        return {
            "gate": "visual_qc",
            "reason": (
                f"Visual QC failed (verdict={vis_rep.get('verdict') or 'FAIL'}); blocking completion"
            ),
            "verdict": vis_rep.get("verdict") or "FAIL",
            "visual_score": vis_rep.get("visual_score"),
            "qc_verdict": runtime_qc_report.get("verdict"),
        }, False
    return {
        "gate": "runtime_qc",
        "reason": "runtime QC did not pass, so the mission may not complete",
        "verdict": runtime_qc_report.get("verdict"),
        "exit_code": runtime_qc_report.get("exit_code"),
        "filename": runtime_qc_report.get("filename"),
        "execution_type": runtime_qc_report.get("execution_type"),
        "stderr_excerpt": str(runtime_qc_report.get("stderr_preview") or "")[:400],
    }, False


async def _sync_blocked_report_to_neo4j(
    settings: Any,
    mission_id: str,
    report_id: str,
    details: dict[str, Any],
) -> None:
    if not _setting_bool(settings, "neo4j_enabled", False):
        return
    try:
        from datetime import UTC, datetime

        from .. import neo4j_store as _neo4j

        await asyncio.to_thread(
            _neo4j.upsert_audit_report,
            settings,
            mission_id,
            report_id,
            "BLOCKED",
            dict(details),
            datetime.now(UTC).isoformat(),
        )
    except Exception as neo_exc:  # noqa: BLE001
        LOGGER.debug("neo4j sync on blocked mission %s skipped: %s", mission_id, neo_exc)


async def _record_completion_check_block(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission: Any,
    mission_id: str,
    details: Any,
) -> bool:
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    details_dict = dict(details) if isinstance(details, dict) else {"reason": str(details)}
    metadata["completion_blocked"] = True
    metadata["block_reason"] = str(
        details_dict.get("reason") if isinstance(details, dict) else "completion gate did not pass"
    )
    append_chain_event(
        metadata, event_type="MISSION_COMPLETION_BLOCKED", agent_id=CEO_AGENT_ID, details=details
    )
    await _persist_blocked_mission_record(
        app=app,
        settings=settings,
        validator=validator,
        emit_state_event_fn=emit_state_event_fn,
        mission=mission,
        mission_id=mission_id,
        meta=metadata,
        report_id=f"blocked-{details_dict.get('gate', 'completion')}",
        details=details_dict,
        db_event_types=("MISSION_COMPLETION_BLOCKED",),
        redis_event_type="MISSION_COMPLETION_BLOCKED",
        label="completion",
    )
    return False


async def _record_runtime_qc_block(
    *,
    settings: Any,
    mission: Any,
    mission_id: str,
    runtime_qc_report: dict[str, Any],
    app: Any = None,
    validator: Any = None,
    emit_state_event_fn: Any = None,
) -> bool:
    qc_metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    block_details, spend_cap_paused = _build_runtime_qc_block_details(qc_metadata, runtime_qc_report)
    qc_metadata["completion_blocked"] = True
    qc_metadata["block_reason"] = str(block_details.get("reason") or "")
    if not spend_cap_paused and isinstance(qc_metadata.get("qc_blocker_resolution"), dict):
        res_meta = qc_metadata["qc_blocker_resolution"]
        append_chain_event(
            qc_metadata,
            event_type="MISSION_QC_DECISION_REQUIRED",
            agent_id="AGENT-01-PM",
            details={
                "gate": block_details["gate"],
                "diagnosis_summary": str(res_meta.get("diagnosis_summary") or "")[:300],
                "question_count": len(res_meta.get("questions_structured") or []),
            },
        )
    append_chain_event(
        qc_metadata,
        event_type="MISSION_COMPLETION_BLOCKED",
        agent_id=CEO_AGENT_ID,
        details=block_details,
    )
    db_events = (
        ("MISSION_COMPLETION_BLOCKED",)
        if spend_cap_paused
        else ("MISSION_COMPLETION_BLOCKED", "MISSION_RUNTIME_QC_BLOCKED")
    )
    await _persist_blocked_mission_record(
        app=app,
        settings=settings,
        validator=validator,
        emit_state_event_fn=emit_state_event_fn,
        mission=mission,
        mission_id=mission_id,
        meta=qc_metadata,
        report_id=f"blocked-{block_details.get('gate', 'completion')}",
        details=block_details,
        db_event_types=db_events,
        redis_event_type="MISSION_COMPLETION_BLOCKED",
        label=str(block_details.get("gate") or "runtime_qc"),
    )
    LOGGER.info(
        "v2: mission %s blocked by %s (qc=%s exit=%s)",
        mission_id,
        block_details["gate"],
        runtime_qc_report.get("verdict"),
        runtime_qc_report.get("exit_code"),
    )
    return False


async def _recheck_post_repair_gates(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission: Any,
    mission_id: str,
) -> tuple[Any, bool]:
    mission, eq_ok, eq_rep = await _prepare_equivalence_report(
        app=app, settings=settings, mission=mission
    )
    if not eq_ok:
        await _record_verified_gate_block(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission=mission,
            mission_id=mission_id,
            gate_name="equivalence",
            event_type="MISSION_EQUIVALENCE_BLOCKED",
            report=eq_rep,
            default_reason="Post-repair equivalence verification did not pass, so the mission may not complete",
        )
        return mission, False
    try:
        mission, sec_ok, sec_rep = await _prepare_security_compliance_report(
            app=app, settings=settings, mission=mission, force_refresh=True
        )
    except TypeError as exc:
        if "force_refresh" not in str(exc):
            raise
        mission, sec_ok, sec_rep = await _prepare_security_compliance_report(
            app=app, settings=settings, mission=mission
        )
    if not sec_ok:
        await _record_verified_gate_block(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission=mission,
            mission_id=mission_id,
            gate_name="security_compliance",
            event_type="MISSION_SECURITY_COMPLIANCE_BLOCKED",
            report=sec_rep,
            default_reason="Post-repair security/compliance verification did not pass, so the mission may not complete",
        )
        return mission, False
    return mission, True


async def _assess_deploy_readiness(settings: Any, mission: Any, mission_id: str) -> Any:
    mission = await asyncio.to_thread(_pkg().storage.fetch_mission, settings, mission_id) or mission
    deploy_meta = with_chain_defaults(mission.metadata, mission.requested_target_language)
    build_artifacts = await asyncio.to_thread(
        _pkg().storage.list_build_artifacts, settings, mission_id, 50
    )
    deploy_readiness = build_deploy_readiness_assessment(
        mission_id=mission_id, metadata=deploy_meta, build_artifacts=build_artifacts
    )
    deploy_meta["deploy_readiness"] = deploy_readiness
    if not _chain_event_exists(deploy_meta, "MISSION_DEPLOY_READINESS_ASSESSED"):
        append_chain_event(
            deploy_meta,
            event_type="MISSION_DEPLOY_READINESS_ASSESSED",
            agent_id="AGENT-11-DEPLOY",
            details={
                "ready": deploy_readiness.get("ready"),
                "blockers": deploy_readiness.get("blockers"),
                "source": deploy_readiness.get("source"),
            },
        )
    await asyncio.to_thread(
        _merge_or_update_metadata,
        _pkg().storage,
        settings,
        mission_id,
        {
            "deploy_readiness": deploy_readiness,
            "chain_trace": deploy_meta.get("chain_trace"),
            "last_chain_event_type": deploy_meta.get("last_chain_event_type"),
            "last_chain_event_at": deploy_meta.get("last_chain_event_at"),
        },
        deploy_meta,
    )
    if not deploy_readiness.get("ready", True):
        LOGGER.info(
            "v2: mission %s deploy readiness check failed - blockers: %s",
            mission_id,
            deploy_readiness.get("blockers"),
        )
    return mission


async def _advance_verified_to_complete(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission_id: str,
    completion_check_fn: Any,
) -> bool:
    mission = await asyncio.to_thread(_pkg().storage.fetch_mission, settings, mission_id)
    if mission is None or (mission.metadata or {}).get("generation_degraded_blocked"):
        return False
    ready, details = await completion_check_fn(settings=settings, mission=mission)
    if ready:
        ready, details = await _delta_audit_gate(settings=settings, mission=mission)
    if not ready:
        return await _record_completion_check_block(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission=mission,
            mission_id=mission_id,
            details=details,
        )

    pre_gates = (
        ("equivalence", "MISSION_EQUIVALENCE_BLOCKED", _prepare_equivalence_report,
         "Equivalence verification did not pass, so the mission may not complete"),
        ("security_compliance", "MISSION_SECURITY_COMPLIANCE_BLOCKED", _prepare_security_compliance_report,
         "Security/compliance verification did not pass, so the mission may not complete"),
        ("dependency_absorption", "MISSION_DEPENDENCY_ABSORPTION_BLOCKED", _prepare_dependency_absorption_reports,
         "Dependency absorption verification did not pass, so the mission may not complete"),
    )
    for gate_name, event_type, gate_fn, default_reason in pre_gates:
        mission, gate_ok, gate_report = await gate_fn(app=app, settings=settings, mission=mission)
        if not gate_ok:
            return await _record_verified_gate_block(
                app=app,
                settings=settings,
                validator=validator,
                emit_state_event_fn=emit_state_event_fn,
                mission=mission,
                mission_id=mission_id,
                gate_name=gate_name,
                event_type=event_type,
                report=gate_report,
                default_reason=default_reason,
            )

    mission = await _prepare_depabs_execution(app=app, settings=settings, mission=mission)
    mission, runtime_qc_ready, runtime_qc_report = await _prepare_runtime_qc(
        app=app, settings=settings, mission=mission
    )
    if not runtime_qc_ready:
        return await _record_runtime_qc_block(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission=mission,
            mission_id=mission_id,
            runtime_qc_report=runtime_qc_report,
        )
    if isinstance(runtime_qc_report, dict) and runtime_qc_report.get("repair_succeeded") is True:
        mission, post_ok = await _recheck_post_repair_gates(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission=mission,
            mission_id=mission_id,
        )
        if not post_ok:
            return False

    mission = await _assess_deploy_readiness(settings, mission, mission_id)
    await _prepare_delivery_summary(app=app, settings=settings, mission=mission)
    return True


async def _advance_runtime_phases(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    mission_id: str,
    record: Any,
    new_state: MissionState,
    event_type: str,
) -> Any:
    record = await _persist_runtime_phase_artifact(
        settings=settings,
        mission=record,
        event_type=event_type,
    )
    if new_state == MissionState.verified:
        try:
            record = await _ensure_verified_build_artifact(
                app=app,
                settings=settings,
                mission=record,
            )
        except Exception as exc:
            LOGGER.warning(
                "v2: failed to package verified build artifact for mission %s: %s",
                mission_id,
                exc,
                exc_info=True,
            )
    if new_state == MissionState.running:
        record = await _emit_partition_work_items(
            app=app,
            settings=settings,
            validator=validator,
            mission=record,
        )
    return record


def _pending_v2_transitions(
    current_state: MissionState,
) -> tuple[tuple[MissionState, MissionState, str], ...]:
    for index, (expected_state, _new_state, _event_type) in enumerate(V2_TRANSITIONS):
        if expected_state == current_state:
            return V2_TRANSITIONS[index:]
    return ()


async def _run_v2_transition_step(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission_id: str,
    completion_check_fn: Any,
    stage_preparers: dict[MissionState, Any],
    expected_state: MissionState,
    new_state: MissionState,
    event_type: str,
) -> bool:
    preparer = stage_preparers.get(expected_state)
    if preparer is not None and not await preparer(
        app=app,
        settings=settings,
        validator=validator,
        emit_state_event_fn=emit_state_event_fn,
        mission_id=mission_id,
    ):
        return False

    if expected_state == MissionState.running and new_state == MissionState.gating:
        if not await _advance_running_to_gating(
            app=app, settings=settings, validator=validator, mission_id=mission_id
        ):
            return False

    if expected_state == MissionState.verified and new_state == MissionState.complete:
        if not await _advance_verified_to_complete(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission_id=mission_id,
            completion_check_fn=completion_check_fn,
        ):
            return False

    await asyncio.sleep(settings.transition_step_seconds)
    record = await asyncio.to_thread(
        _pkg().storage.transition_mission_state,
        settings,
        mission_id,
        expected_state,
        new_state,
        event_type,
    )
    if record is None:
        return False

    if new_state in RUNTIME_PHASES:
        record = await _advance_runtime_phases(
            app=app,
            settings=settings,
            validator=validator,
            mission_id=mission_id,
            record=record,
            new_state=new_state,
            event_type=event_type,
        )
    await _emit_v2_state_event(app, settings, validator, emit_state_event_fn, mission_id, record, event_type)
    if new_state == MissionState.gating:
        record = await _produce_pod_group_standard(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission=record,
        )
    if new_state == MissionState.fusion:
        await _prepare_fusion(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission=record,
        )
    return True


async def _emit_v2_state_event(
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission_id: str,
    record: Any,
    event_type: str,
) -> None:
    redis_ready = bool(getattr(app.state, "redis_ready", False))
    redis_client = getattr(app.state, "redis", None)
    if not (redis_ready and redis_client is not None):
        return
    try:
        await emit_state_event_fn(
            settings=settings,
            validator=validator,
            redis_client=redis_client,
            mission=record,
            event_type=event_type,
        )
    except Exception as exc:
        LOGGER.warning(
            "v2: failed to emit %s for mission %s: %s",
            event_type,
            mission_id,
            exc,
            exc_info=True,
        )


async def advance_mission_lifecycle_v2(
    *,
    app: Any,
    mission_id: str,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    prepare_chain_fn: Any,
    completion_check_fn: Any,
) -> None:
    """Drive a mission through all 11 v2 phases."""
    _t1 = _llm_current_mission_id.set(mission_id)
    _t2 = _llm_current_settings.set(settings)
    stage_preparers = {
        MissionState.queued: _prepare_pm_intake,
        MissionState.pm_intake: _prepare_fetch_phase,
        MissionState.fetch: _prepare_ceo_delegation,
        MissionState.ceo_delegated: _prepare_pod_assignment,
        MissionState.pod_assigned: _prepare_specialist_assignment,
        MissionState.specialist_assigned: _prepare_specialist_plan,
    }
    _ = prepare_chain_fn
    try:
        mission = await asyncio.to_thread(_pkg().storage.fetch_mission, settings, mission_id)
        if mission is None:
            return
        dc = _resolve_data_classification(mission, getattr(mission, "metadata", None))
        with _data_classification_scope(dc):
            for expected_state, new_state, event_type in _pending_v2_transitions(mission.state):
                if not await _run_v2_transition_step(
                    app=app,
                    settings=settings,
                    validator=validator,
                    emit_state_event_fn=emit_state_event_fn,
                    mission_id=mission_id,
                    completion_check_fn=completion_check_fn,
                    stage_preparers=stage_preparers,
                    expected_state=expected_state,
                    new_state=new_state,
                    event_type=event_type,
                ):
                    return
    finally:
        _llm_current_mission_id.reset(_t1)
        _llm_current_settings.reset(_t2)
