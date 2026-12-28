"""Mission Flow v2 delivery summary, equivalence, and security-compliance phase drivers.

Cohesive helper submodules:
- ``delivery_artifacts``       : pre-analysis compliance/testdata gates, concurrent delivery
                                 analyses, cost-efficiency reporting, and behavioural/contract
                                 equivalence runners.
- ``delivery_docs_and_exports``: migration notes, tiered documentation packs, deploy scaffolds,
                                 dependency hygiene, VC changelog, GitHub PR export, and Neo4j
                                 delivery mirroring.

All previously exported symbols and test monkeypatch targets remain available on
this module and are resolved dynamically by the helper submodules.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..equivalence_verifier import (
    attach_behavioural_report,
    build_equivalence_report,
    mission_requires_equivalence,
)
from ..llm_delegation import (  # noqa: F401
    generate_compliance_assessment,
    generate_integration_tests,
    generate_security_analysis,
    generate_vc_commit_strategy,
)
from ..mission_flow import PM_AGENT_ID, append_chain_event, with_chain_defaults
from ..protocol_bus_emissions import OMEGA_MESSAGE_TYPE_KEY, PBLA_DELIVERY_HANDOFF
from ..security_compliance import (
    build_security_compliance_report,
    mission_requires_security_compliance,
)
from .base import (
    _chain_event_exists,
    _data_classification_scope,
    _mission_context,
    _record_artifact,
    _resolve_data_classification,
    _setting_bool,
)
from .delivery_artifacts import (  # noqa: F401
    _record_delivery_cost_and_clarification,
    _run_behavioural_equivalence,
    _run_concurrent_delivery_analyses,
    _run_contract_equivalence,
    _run_pre_analysis_gates,
)
from .delivery_docs_and_exports import (  # noqa: F401
    _append_files_to_generated_output,
    _generate_delivery_docs_and_exports,
    _sync_delivered_mission_to_neo4j,
)

LOGGER = logging.getLogger(__name__)


def _pkg() -> Any:
    """Return the public ``mission_flow_v2`` package module.

    Dependencies that tests patch on the package namespace (``storage``,
    ``record_audit_event``, ``generate_aim`` and the LLM ``generate_*``
    helpers) are resolved through this accessor so that
    ``unittest.mock.patch('orchestrator.mission_flow_v2.<name>')`` keeps
    reaching the live call sites after the monolith was split into this
    package (issue #186).
    """
    from .. import mission_flow_v2 as pkg

    return pkg


async def _send_omega_handoff(
    *,
    settings: Any,
    mission_id: str,
    pm_agent_id: str,
    delivery_summary: dict[str, Any],
    feature_contract: dict[str, Any] | None,
) -> None:
    """Broadcast the PM delivery handoff as a Protocol Omega message (PBLA-02).

    Non-blocking: failures are swallowed by the producer and by this wrapper so
    mission progression is never affected by a bus outage. Omega's bus schema is
    intentionally user-intent shaped (per the EDCP-02 deferral in
    ``protocol_bus_producer.py``) — do not extend ``OmegaPayload``; the handoff
    discriminator rides inside ``feature_contract``. The ``message_type``
    (``protocol_bus_emissions``) lets EDCP-02's charter handler filter this
    handoff out of the shared Omega broadcast channel.
    """
    from ..protocol_bus_producer import send_omega_message  # noqa: PLC0415

    try:
        await asyncio.to_thread(
            send_omega_message,
            settings=settings,
            sender=pm_agent_id,
            recipient="broadcast",
            user_intent=str(
                delivery_summary.get("delivery_title")
                or delivery_summary.get("summary")
                or "mission handoff"
            ),
            feature_contract={
                OMEGA_MESSAGE_TYPE_KEY: PBLA_DELIVERY_HANDOFF,
                **(feature_contract or {}),
            },
            correlation_id=f"omega-{mission_id}",
        )
    except Exception:
        LOGGER.warning(
            "Omega handoff dispatch failed for mission %s (non-blocking)",
            mission_id,
        )


async def _prepare_delivery_summary(
    *,
    app: Any,
    settings: Any,
    mission: Any,
) -> Any:
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    mission_context = _mission_context(mission, metadata)
    raw_gen = metadata.get("generated_output")
    generated_output: dict[str, Any] = raw_gen if isinstance(raw_gen, dict) else {}
    raw_contract = metadata.get("mission_contract")
    mission_contract: dict[str, Any] = raw_contract if isinstance(raw_contract, dict) else {}

    build_artifacts = await asyncio.to_thread(
        _pkg().storage.list_build_artifacts,
        settings,
        mission.mission_id,
        50,
    )
    with _data_classification_scope(_resolve_data_classification(mission, metadata)):
        delivery_summary = await _pkg().generate_pm_delivery_summary(
            mission_context=mission_context,
            generated_output=generated_output,
            build_artifacts=build_artifacts,
            feature_contract=metadata.get("feature_contract") or {},
            mission_contract=mission_contract,
            runtime_qc_report=(
                metadata.get("runtime_qc_report")
                if isinstance(metadata.get("runtime_qc_report"), dict)
                else None
            ),
            preservation_report=(
                metadata.get("preservation_report")
                if isinstance(metadata.get("preservation_report"), dict)
                else None
            ),
        )
    is_degraded = (
        bool(metadata.get("generation_degraded"))
        or str((generated_output or {}).get("source") or "").strip().lower() == "fallback"
        or (
            isinstance(delivery_summary, dict)
            and str(delivery_summary.get("source") or "").strip().lower() == "fallback"
        )
    )
    if isinstance(delivery_summary, dict):
        delivery_summary["degraded"] = is_degraded
    if is_degraded:
        metadata["generation_degraded"] = True
    metadata["delivery_summary"] = delivery_summary

    # PBLA-02: broadcast the PM delivery handoff on the Omega lane (fire-and-forget).
    await _send_omega_handoff(
        settings=settings,
        mission_id=mission.mission_id,
        pm_agent_id=PM_AGENT_ID,
        delivery_summary=delivery_summary if isinstance(delivery_summary, dict) else {},
        feature_contract=metadata.get("feature_contract") or {},
    )

    build_tier = str(metadata.get("build_tier") or "full_v1").strip().lower()
    output_mode = str(metadata.get("output_mode") or "").strip().upper()
    language = str(
        (generated_output or {}).get("language")
        or mission.requested_target_language
        or "python"
    ).strip().lower()

    license_scan, boundary_vectors = await _run_pre_analysis_gates(
        app=app,
        mission=mission,
        metadata=metadata,
        mission_context=mission_context,
        generated_output=generated_output,
        build_tier=build_tier,
        output_mode=output_mode,
        language=language,
    )
    with _data_classification_scope(_resolve_data_classification(mission, metadata)):
        await _run_concurrent_delivery_analyses(
            app=app,
            mission=mission,
            metadata=metadata,
            mission_context=mission_context,
            generated_output=generated_output,
            mission_contract=mission_contract,
            delivery_summary=delivery_summary,
            build_tier=build_tier,
            license_scan=license_scan,
            boundary_vectors=boundary_vectors,
        )
    await _record_delivery_cost_and_clarification(
        app=app,
        settings=settings,
        mission=mission,
        metadata=metadata,
    )
    await _generate_delivery_docs_and_exports(
        app=app,
        settings=settings,
        mission=mission,
        metadata=metadata,
        generated_output=generated_output,
        build_tier=build_tier,
        output_mode=output_mode,
        language=language,
    )

    if not _chain_event_exists(metadata, "MISSION_DELIVERED"):
        append_chain_event(
            metadata,
            event_type="MISSION_DELIVERED",
            agent_id=PM_AGENT_ID,
            details={
                "delivery_title": delivery_summary["delivery_title"],
                "artifact_type": delivery_summary.get("primary_artifact_type"),
                "criteria_met_count": len(delivery_summary.get("criteria_met", [])),
                "source": delivery_summary.get("source"),
            },
        )
    await _pkg().record_audit_event(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id=PM_AGENT_ID,
        service_name="orchestrator",
        event_type="MISSION_DELIVERED",
        object_type="delivery_summary",
        object_id=mission.mission_id,
        payload_summary={
            "delivery_title": delivery_summary["delivery_title"],
            "artifact_type": delivery_summary.get("primary_artifact_type"),
            "criteria_met_count": len(delivery_summary.get("criteria_met", [])),
            "source": delivery_summary.get("source"),
        },
        content_hash_source=delivery_summary,
    )
    await _sync_delivered_mission_to_neo4j(
        settings=settings,
        mission=mission,
        metadata=metadata,
        generated_output=generated_output,
        delivery_summary=delivery_summary if isinstance(delivery_summary, dict) else {},
        build_tier=build_tier,
        is_degraded=is_degraded,
    )
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission


async def _maybe_run_port_dual_equivalence(
    *,
    mission: Any,
    metadata: dict[str, Any],
    settings: Any,
    behavioural: dict[str, Any] | None,
) -> dict[str, Any] | None:
    is_port_mission = str(metadata.get("mission_type") or "").strip().upper() == "PORT"
    dual_vectors = metadata.get("port_dual_vectors")
    if not (
        is_port_mission
        and (behavioural is None or behavioural.get("status") == "skipped")
        and isinstance(dual_vectors, list)
        and dual_vectors
        and str(metadata.get("source_code") or "").strip()
    ):
        return behavioural
    from ..equivalence_execution import run_port_dual_equivalence

    gen_out = metadata.get("generated_output")
    gen_dict = gen_out if isinstance(gen_out, dict) else {}
    raw_aim = metadata.get("application_intelligence_map")
    aim_dict = raw_aim if isinstance(raw_aim, dict) else {}
    src_lang = str(
        metadata.get("port_source_language") or aim_dict.get("primary_language") or "python"
    )
    src_filename = str(metadata.get("port_source_filename") or "main.py")
    tgt_lang = str(
        metadata.get("port_target_language")
        or gen_dict.get("language")
        or mission.requested_target_language
        or "go"
    )
    tgt_filename = str(gen_dict.get("filename") or "main.go")
    dual_report = await run_port_dual_equivalence(
        mission_id=mission.mission_id,
        source_language=src_lang,
        source_filename=src_filename,
        source_code=str(metadata.get("source_code") or ""),
        target_language=tgt_lang,
        target_filename=tgt_filename,
        target_code=str(gen_dict.get("generated_code") or ""),
        vectors=dual_vectors,
        docker_bin=str(getattr(settings, "docker_bin", "docker") or "docker"),
    )
    return dual_report or behavioural


async def _evaluate_behavioural_equivalence_report(
    *,
    mission: Any,
    metadata: dict[str, Any],
    settings: Any,
    report: dict[str, Any],
) -> dict[str, Any]:
    behavioural: dict[str, Any] | None = None
    if _setting_bool(settings, "mission_equivalence_python_execution_enabled", False):
        behavioural = await _run_behavioural_equivalence(mission, metadata, settings)
    if (behavioural is None or behavioural.get("status") == "skipped") and _setting_bool(
        settings, "mission_equivalence_contract_oracle_enabled", False
    ):
        contract_report = await _run_contract_equivalence(mission, metadata, settings)
        if contract_report:
            if behavioural:
                contract_report["refined_ir_attempt"] = {
                    "status": behavioural.get("status"),
                    "reason": behavioural.get("reason"),
                }
            behavioural = contract_report
    behavioural = await _maybe_run_port_dual_equivalence(
        mission=mission, metadata=metadata, settings=settings, behavioural=behavioural
    )
    if not behavioural:
        return report
    mission_type_upper = str(metadata.get("mission_type") or "").strip().upper()
    b_failed = str(behavioural.get("status") or "").strip().lower() == "failed"
    enforce_behavioural = _setting_bool(
        settings, "mission_behavioural_enforcement_enabled", False
    ) or (mission_type_upper in {"PORT", "IMPORT_MODERNIZE"} and b_failed)
    report = attach_behavioural_report(report, behavioural, enforce=enforce_behavioural)
    if not _chain_event_exists(metadata, "MISSION_BEHAVIOURAL_EQUIVALENCE_RECORDED"):
        append_chain_event(
            metadata,
            event_type="MISSION_BEHAVIOURAL_EQUIVALENCE_RECORDED",
            agent_id="AGENT-10-TESTER",
            details={
                "status": behavioural.get("status"),
                "verification_basis": behavioural.get("verification_basis", "refined_ir"),
                "vectors_total": behavioural.get("equivalence_vectors_total", 0),
                "vectors_passed": behavioural.get("equivalence_vectors_passed", 0),
                "vectors_failed": behavioural.get("equivalence_vectors_failed", 0),
                "reason": behavioural.get("reason"),
            },
        )
    return report


def _refresh_validation_after_recheck(
    mission_id: str, metadata: dict[str, Any], settings: Any,
) -> bool:
    """Reconcile stored receipts when equivalence reruns on repair or resume."""
    if not isinstance(metadata.get("requirement_validation_report"), dict):
        return False
    from ..expanded_roles import run_postbuild_verification_roles
    from .runtime_postbuild_helpers import _apply_validator_postbuild_report

    key = "AGENT-60-VALIDATOR"
    result = run_postbuild_verification_roles(
        mission_id=mission_id,
        role_plan={"selected_roles": [key]},
        generated_output=metadata.get("generated_output"),
        metadata=metadata,
    )[key]
    previous = metadata.get("postbuild_specialty_reports")
    if isinstance(previous, dict):
        previous[key] = result
    return _apply_validator_postbuild_report(
        settings=settings, metadata=metadata, val_report=result,
        build_tier=str(metadata.get("build_tier") or "full_v1").strip().lower(),
    )


async def _prepare_equivalence_report(
    *,
    app: Any,
    settings: Any,
    mission: Any,
) -> tuple[Any, bool, dict[str, Any]]:
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    if not mission_requires_equivalence(metadata):
        return mission, True, {"skipped": True, "reason": "generated output not present"}

    build_artifacts = await asyncio.to_thread(
        _pkg().storage.list_build_artifacts, settings, mission.mission_id, 50
    )
    enforcement_enabled = _setting_bool(
        settings, "mission_equivalence_enforcement_enabled", False
    )
    report = build_equivalence_report(
        mission_id=mission.mission_id,
        requested_target_language=mission.requested_target_language,
        metadata=metadata,
        build_artifacts=build_artifacts,
        enforcement_enabled=enforcement_enabled,
    )
    report = await _evaluate_behavioural_equivalence_report(
        mission=mission, metadata=metadata, settings=settings, report=report
    )
    metadata["equivalence_report"] = report
    if _refresh_validation_after_recheck(mission.mission_id, metadata, settings):
        report.update(blocking=True, passed=False, status="failed", blocked_by="requirement_validation")
    event_type = (
        "MISSION_EQUIVALENCE_BLOCKED"
        if report.get("blocking")
        else "MISSION_EQUIVALENCE_VERIFIED"
    )
    if not _chain_event_exists(metadata, event_type):
        append_chain_event(
            metadata,
            event_type=event_type,
            agent_id="AGENT-10-TESTER",
            details={
                "report_id": report["report_id"],
                "status": report["status"],
                "passed": report["passed"],
                "blocking": report["blocking"],
                "risk_level": report["risk_level"],
                "check_count": len(report.get("checks", [])),
            },
        )
    _record_artifact(
        metadata,
        stage="equivalence",
        event_type=event_type,
        agent_id="AGENT-10-TESTER",
        details={
            "report_id": report["report_id"],
            "status": report["status"],
            "passed": report["passed"],
            "blocking": report["blocking"],
            "risk_level": report["risk_level"],
        },
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id="AGENT-10-TESTER",
        service_name="orchestrator",
        event_type=event_type,
        object_type="equivalence_report",
        object_id=str(report["report_id"]),
        payload_summary={
            "status": report["status"],
            "passed": report["passed"],
            "blocking": report["blocking"],
            "risk_level": report["risk_level"],
            "check_count": len(report.get("checks", [])),
        },
        content_hash_source=report,
    )
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata, settings, mission.mission_id, metadata
    )
    return updated or mission, not bool(report.get("blocking")), report


async def _prepare_security_compliance_report(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    force_refresh: bool = False,
) -> tuple[Any, bool, dict[str, Any]]:
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    if not mission_requires_security_compliance(metadata):
        return mission, True, {"skipped": True, "reason": "no mission artifact to scan"}

    cached_report = metadata.get("security_compliance_report")
    if (
        not force_refresh
        and isinstance(cached_report, dict)
        and not cached_report.get("skipped")
    ):
        # This completion-gate preparer re-runs its entire body on every
        # retry (e.g. an orchestrator restart recovering a mission still
        # blocked by a later gate). Without this guard, the report would be
        # unconditionally rebuilt and re-signed every retry -- overwriting
        # the prior signature_record and, since the record_audit_event call
        # below is not itself deduplicated the way the chain-event append
        # is, emitting a duplicate audit event each time.
        return mission, not bool(cached_report.get("blocking")), cached_report

    enforcement_enabled = _setting_bool(
        settings,
        "mission_security_compliance_enforcement_enabled",
        False,
    )
    report = build_security_compliance_report(
        mission_id=mission.mission_id,
        metadata=metadata,
        enforcement_enabled=enforcement_enabled,
    )
    try:
        from shared_runtime.crypto_keystore import load_or_create_signing_key
        from shared_runtime.crypto_signing import _keystore_path, sign_payload

        report_to_sign = {k: v for k, v in report.items() if k != "signature_record"}
        key = load_or_create_signing_key(_keystore_path())
        signature_record = sign_payload(key, report_to_sign)
        report["signature_record"] = signature_record
    except Exception as exc:
        LOGGER.warning("failed to sign security compliance report: %s", exc)
    metadata["security_compliance_report"] = report
    if report.get("blocking"):
        event_type = "MISSION_SECURITY_COMPLIANCE_BLOCKED"
    elif report.get("status") == "warned":
        event_type = "MISSION_SECURITY_COMPLIANCE_WARNED"
    else:
        event_type = "MISSION_SECURITY_COMPLIANCE_PASSED"

    if not _chain_event_exists(metadata, event_type):
        append_chain_event(
            metadata,
            event_type=event_type,
            agent_id="AGENT-05-SECURITY",
            details={
                "report_id": report["report_id"],
                "status": report["status"],
                "passed": report["passed"],
                "blocking": report["blocking"],
                "risk_level": report["risk_level"],
                "finding_count": len(report.get("findings", [])),
            },
        )
    _record_artifact(
        metadata,
        stage="security_compliance",
        event_type=event_type,
        agent_id="AGENT-05-SECURITY",
        details={
            "report_id": report["report_id"],
            "status": report["status"],
            "passed": report["passed"],
            "blocking": report["blocking"],
            "risk_level": report["risk_level"],
        },
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id="AGENT-05-SECURITY",
        service_name="orchestrator",
        event_type=event_type,
        object_type="security_compliance_report",
        object_id=str(report["report_id"]),
        payload_summary={
            "status": report["status"],
            "passed": report["passed"],
            "blocking": report["blocking"],
            "risk_level": report["risk_level"],
            "finding_count": len(report.get("findings", [])),
        },
        content_hash_source=report,
    )
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission, not bool(report.get("blocking")), report
