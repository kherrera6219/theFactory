"""Dependency-absorption preparation and post-build expanded-role verification helpers."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..dependency_absorption import (
    build_dependency_absorption_reports,
    build_sbom_delta,
    mission_requires_dependency_absorption,
)
from ..mission_flow import append_chain_event, with_chain_defaults
from .base import (
    _chain_event_exists,
    _data_classification_scope,
    _extension_for_language,
    _merge_or_update_metadata,
    _record_artifact,
    _resolve_data_classification,
    _setting_bool,
)
from .runtime_qc_helpers import _mark_operator_decisions_consumed

LOGGER = logging.getLogger(__name__)


def _rt() -> Any:
    """Resolve the live ``phases_runtime`` module so test monkeypatches apply."""
    from . import phases_runtime as mod

    return mod


async def _prepare_dependency_absorption_reports(
    *,
    app: Any,
    settings: Any,
    mission: Any,
) -> tuple[Any, bool, dict[str, Any]]:
    rt = _rt()
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    if not mission_requires_dependency_absorption(metadata):
        return mission, True, {"skipped": True, "reason": "no dependency evidence"}

    reports = build_dependency_absorption_reports(
        mission_id=mission.mission_id,
        metadata=metadata,
    )
    inventory = reports["dependency_inventory"]
    classification_report = reports["dependency_classification_report"]
    absorption_report = reports["dependency_absorption_report"]
    metadata["dependency_inventory"] = inventory
    metadata["dependency_classification_report"] = classification_report
    metadata["dependency_absorption_report"] = absorption_report
    metadata["dependency_survival_justifications"] = reports[
        "dependency_survival_justifications"
    ]

    event_type = (
        "MISSION_DEPENDENCY_ABSORPTION_BLOCKED"
        if absorption_report.get("blocking")
        else "MISSION_DEPENDENCY_ABSORPTION_PLANNED"
        if absorption_report.get("planned_replacements")
        else "MISSION_DEPENDENCY_CLASSIFIED"
    )
    if not _chain_event_exists(metadata, "MISSION_DEPENDENCY_INVENTORY_CREATED"):
        append_chain_event(
            metadata,
            event_type="MISSION_DEPENDENCY_INVENTORY_CREATED",
            agent_id="AGENT-39-DEPABS",
            details={
                "inventory_id": inventory["inventory_id"],
                "dependency_count": inventory["dependency_count"],
                "sources": inventory.get("sources", []),
            },
        )
    if not _chain_event_exists(metadata, event_type):
        append_chain_event(
            metadata,
            event_type=event_type,
            agent_id="AGENT-39-DEPABS",
            details={
                "report_id": absorption_report["report_id"],
                "classification_report_id": classification_report["report_id"],
                "status": absorption_report["status"],
                "blocking": absorption_report["blocking"],
                "planned_replacement_count": len(
                    absorption_report.get("planned_replacements", [])
                ),
                "safety_block_count": absorption_report.get("safety_block_count", 0),
            },
        )
    _record_artifact(
        metadata,
        stage="dependency_absorption",
        event_type=event_type,
        agent_id="AGENT-39-DEPABS",
        details={
            "inventory_id": inventory["inventory_id"],
            "report_id": absorption_report["report_id"],
            "status": absorption_report["status"],
            "blocking": absorption_report["blocking"],
            "dependency_count": inventory["dependency_count"],
        },
    )
    await rt._pkg().record_audit_event(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id="AGENT-39-DEPABS",
        service_name="orchestrator",
        event_type=event_type,
        object_type="dependency_absorption_report",
        object_id=str(absorption_report["report_id"]),
        payload_summary={
            "status": absorption_report["status"],
            "blocking": absorption_report["blocking"],
            "dependency_count": inventory["dependency_count"],
            "planned_replacement_count": len(
                absorption_report.get("planned_replacements", [])
            ),
            "safety_block_count": absorption_report.get("safety_block_count", 0),
        },
        content_hash_source=reports,
    )
    updated = await asyncio.to_thread(
        rt._pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission, not bool(absorption_report.get("blocking")), absorption_report


async def _prepare_depabs_execution(
    *,
    app: Any,
    settings: Any,
    mission: Any,
) -> Any:
    rt = _rt()
    if not bool(getattr(settings, "depabs_execution_enabled", False)):
        return mission
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    source_code = str(metadata.get("source_code") or "")
    absorption_report = metadata.get("dependency_absorption_report")
    if not source_code.strip() or not isinstance(absorption_report, dict):
        return mission
    if isinstance(metadata.get("depabs_execution"), dict):
        return mission
    execution = await rt.execute_absorption(
        mission_id=mission.mission_id,
        source_code=source_code,
        language=mission.requested_target_language or "python",
        absorption_report=absorption_report,
        settings=settings,
    )
    metadata["depabs_execution"] = execution
    inventory = metadata.get("dependency_inventory")
    survival = metadata.get("dependency_survival_justifications")
    sbom_delta = build_sbom_delta(
        original_dependencies=(
            inventory.get("dependencies", []) if isinstance(inventory, dict) else []
        ),
        absorption_result=execution,
        survival_justifications=survival if isinstance(survival, list) else [],
    )
    metadata["sbom_delta"] = sbom_delta
    absorption_count = int(execution.get("absorption_count") or 0)
    if absorption_count > 0:
        language = mission.requested_target_language or "python"
        metadata["generated_output"] = {
            "schema_version": "generated_output.v1",
            "generated_code": execution.get("modified_source") or source_code,
            "filename": f"absorbed_{mission.mission_id}.{_extension_for_language(language)}",
            "language": language,
            "description": (
                f"Source with {absorption_count} dependencies absorbed into first-party code."
            ),
            "dependencies": sbom_delta.get("remaining", []),
            "source": "depabs_execution",
            "code_length_chars": len(str(execution.get("modified_source") or "")),
        }
        from ..workspace import sync_generated_output_to_workspace

        await asyncio.to_thread(
            sync_generated_output_to_workspace,
            mission.mission_id,
            metadata,
            metadata["generated_output"],
            commit_message=f"mission {mission.mission_id}: depabs absorption",
            settings=settings,
        )
    append_chain_event(
        metadata,
        event_type="MISSION_DEPABS_EXECUTED",
        agent_id="AGENT-39-DEPABS",
        details={
            "status": execution.get("status"),
            "absorption_count": absorption_count,
            "reduction_percent": sbom_delta.get("reduction_percent"),
        },
    )
    await rt._pkg().record_audit_event(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id="AGENT-39-DEPABS",
        service_name="orchestrator",
        event_type="MISSION_DEPABS_EXECUTED",
        object_type="depabs_execution",
        object_id=mission.mission_id,
        payload_summary={
            "status": execution.get("status"),
            "absorption_count": absorption_count,
            "reduction_percent": sbom_delta.get("reduction_percent"),
        },
        content_hash_source={"depabs_execution": execution, "sbom_delta": sbom_delta},
    )
    updated = await asyncio.to_thread(
        rt._pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    if updated is not None and absorption_count > 0:
        try:
            updated = await rt._ensure_verified_build_artifact(
                app=app,
                settings=settings,
                mission=updated,
            )
        except Exception as exc:
            LOGGER.warning("failed to package DEPABS artifact for %s: %s", mission.mission_id, exc)
    return updated or mission


def _apply_validator_postbuild_report(
    *,
    settings: Any,
    metadata: dict[str, Any],
    val_report: dict[str, Any],
    build_tier: str,
) -> bool:
    strict_enforced = bool(
        str(build_tier or "").strip().lower() == "enterprise_grade"
        or _setting_bool(settings, "requirement_validation_enforcement_enabled", False)
    )
    unverified_mandatory = val_report.get("unverified_mandatory") or []
    if strict_enforced and unverified_mandatory:
        val_report["verdict"] = "FAIL"
        val_report["passed"] = False
        val_report["blocking"] = True
    metadata["requirement_validation_report"] = val_report
    val_verdict = str(val_report.get("verdict") or "WARN").upper()
    validation_blocked = bool(
        (val_report.get("blocking") is True or val_verdict == "FAIL")
        and strict_enforced
    )
    val_report["blocking"] = validation_blocked
    metadata["requirement_validation_blocked"] = validation_blocked
    val_event = (
        "MISSION_REQUIREMENT_VALIDATION_PASSED"
        if val_verdict == "PASS"
        else (
            "MISSION_REQUIREMENT_VALIDATION_BLOCKED"
            if val_verdict == "FAIL"
            else "MISSION_REQUIREMENT_VALIDATION_WARNED"
        )
    )
    append_chain_event(
        metadata,
        event_type=val_event,
        agent_id="AGENT-60-VALIDATOR",
        details={
            "verdict": val_verdict,
            "verified_count": val_report.get("verified_count"),
            "total_requirements": val_report.get("total_requirements"),
            "stale_evidence_invalidated": bool(val_report.get("stale_evidence_invalidated")),
        },
    )
    return validation_blocked


async def _record_postbuild_audit_actions(
    app: Any, mission: Any, post_reports: dict[str, Any]
) -> None:
    try:
        from ..audit_events import record_support_agent_action as record_post_action

        for post_aid, post_doc in sorted(post_reports.items()):
            if not isinstance(post_doc, dict):
                continue
            p_status_raw = str(
                post_doc.get("verdict") or post_doc.get("status") or "ADVISORY"
            ).upper()
            p_status = (
                "SUCCESS"
                if p_status_raw == "PASS"
                else ("FAILED" if p_status_raw == "FAIL" else "WARNING")
            )
            await record_post_action(
                app,
                mission_id=mission.mission_id,
                mission=mission,
                agent_id=post_aid,
                event_type="MISSION_POSTBUILD_SPECIALTY_CHECK",
                status=p_status,
                payload_summary={
                    "verdict": p_status_raw,
                    "artifact_digest": str(post_doc.get("artifact_digest") or "")[:16],
                },
            )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug(
            "Postbuild audit writes skipped for %s: %s",
            mission.mission_id,
            type(exc).__name__,
        )


async def _dispatch_postbuild_delta_audits(
    *,
    settings: Any,
    mission_id: str,
    target_language: str,
    val_report: Any,
    rev_report: Any,
) -> None:
    if isinstance(val_report, dict):
        try:
            from ..protocol_bus_producer import send_delta_audit
            from .build_planning_helpers import _map_verdict_to_audit_result

            v_total = int(val_report.get("total_requirements") or 0)
            v_ok = int(val_report.get("verified_count") or 0)
            await asyncio.to_thread(
                send_delta_audit,
                settings=settings,
                sender="AGENT-60-VALIDATOR",
                recipient="broadcast",
                audit_result=_map_verdict_to_audit_result(val_report.get("verdict") or "WARN"),
                verification_method="requirement_validation",
                tolerance_score=(v_ok / v_total) if v_total > 0 else 1.0,
                findings={
                    "mission_id": mission_id,
                    "verified_count": v_ok,
                    "total_requirements": v_total,
                    "stale_evidence_invalidated": bool(
                        val_report.get("stale_evidence_invalidated")
                    ),
                },
                correlation_id=f"delta-{mission_id}-requirement-validation",
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug(
                "Delta requirement validation dispatch skipped for %s: %s",
                mission_id,
                type(exc).__name__,
            )
        if val_report.get("unverified_mandatory"):
            try:
                from .. import knowledge_lake

                await asyncio.to_thread(
                    knowledge_lake.index_mission_lesson,
                    settings=settings,
                    mission_id=mission_id,
                    category="requirement_validation",
                    topic="unverified-mandatory-criteria",
                    language=target_language,
                    summary=(
                        f"AGENT-60-VALIDATOR flagged {len(val_report['unverified_mandatory'])} "
                        "unverified mandatory criterion/criteria."
                    ),
                    details={
                        "verdict": val_report.get("verdict"),
                        "unverified_count": len(val_report["unverified_mandatory"]),
                    },
                )
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug(
                    "Knowledge Lake validation lesson skipped for %s: %s",
                    mission_id,
                    type(exc).__name__,
                )
    if isinstance(rev_report, dict):
        try:
            from ..protocol_bus_producer import send_delta_audit

            r_status = str(rev_report.get("status") or "PASS").lower()
            await asyncio.to_thread(
                send_delta_audit,
                settings=settings,
                sender="AGENT-50-REVIEWER",
                recipient="broadcast",
                audit_result=r_status,
                verification_method="code_review",
                tolerance_score=1.0 if r_status == "pass" else 0.7,
                findings={
                    "mission_id": mission_id,
                    "deduplicated_against_pod_audit_count": rev_report.get(
                        "deduplicated_against_pod_audit_count", 0
                    ),
                    "finding_count": len(rev_report.get("findings") or []),
                },
                correlation_id=f"delta-{mission_id}-code-review",
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug(
                "Delta code review dispatch skipped for %s: %s",
                mission_id,
                type(exc).__name__,
            )


async def _run_postbuild_expanded_roles(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    updated: Any,
    metadata: dict[str, Any],
    generated_output: Any,
    build_tier: str,
    target_language: str,
) -> tuple[Any, bool]:
    """Run deterministic post-build verification roles (AGENT-60-VALIDATOR, AGENT-50-REVIEWER)."""
    rt = _rt()
    expanded_plan = metadata.get("expanded_role_plan")
    if not (isinstance(expanded_plan, dict) and expanded_plan.get("selected_roles")):
        return updated, False

    from ..expanded_roles import run_postbuild_verification_roles

    post_reports = run_postbuild_verification_roles(
        mission_id=mission.mission_id,
        role_plan=expanded_plan,
        generated_output=generated_output if isinstance(generated_output, dict) else None,
        metadata=metadata,
        build_tier=build_tier,
        enforcement_enabled=_setting_bool(
            settings, "requirement_validation_enforcement_enabled", False
        ),
    )
    if not post_reports:
        return updated, False

    metadata["postbuild_specialty_reports"] = post_reports
    val_report = post_reports.get("AGENT-60-VALIDATOR")
    validation_blocked = (
        _apply_validator_postbuild_report(
            settings=settings,
            metadata=metadata,
            val_report=val_report,
            build_tier=build_tier,
        )
        if isinstance(val_report, dict)
        else False
    )
    await _record_postbuild_audit_actions(app, mission, post_reports)
    await _dispatch_postbuild_delta_audits(
        settings=settings,
        mission_id=mission.mission_id,
        target_language=target_language,
        val_report=val_report,
        rev_report=post_reports.get("AGENT-50-REVIEWER"),
    )
    updated = await asyncio.to_thread(
        rt._pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    ) or updated
    return updated, validation_blocked


async def _build_and_persist_qc_escalation(
    *,
    settings: Any,
    mission: Any,
    updated: Any,
    metadata: dict[str, Any],
    generated_output: Any,
    execution: dict[str, Any],
    preservation_report: dict[str, Any] | None,
    preservation_blocked: bool,
) -> Any:
    """Build and persist PM blocker escalation dossier when runtime QC or preservation blocks."""
    from ..llm_delegation.config import current_phase_category
    from ..rqca_repair import build_qc_research_dossier

    rt = _rt()
    feature = (
        metadata.get("feature_contract")
        if isinstance(metadata.get("feature_contract"), dict)
        else {}
    )
    escalation_fn = getattr(rt._pkg(), "build_pm_qc_escalation", None) or rt.build_pm_qc_escalation
    escalation_gate = "preservation" if preservation_blocked else "runtime_qc"
    code_for_dossier = (
        str(generated_output.get("generated_code") or "")
        if isinstance(generated_output, dict)
        else ""
    )
    escalation_dossier = build_qc_research_dossier(
        execution=execution,
        generated_code=code_for_dossier,
        triage=metadata.get("runtime_qc_triage")
        if isinstance(metadata.get("runtime_qc_triage"), dict)
        else None,
        preservation_report=preservation_report
        if isinstance(preservation_report, dict)
        else None,
        operator_decisions=metadata.get("qc_operator_decisions")
        if isinstance(metadata.get("qc_operator_decisions"), list)
        else None,
    )
    try:
        esc_tok = current_phase_category.set("qc_escalation")
        try:
            with _data_classification_scope(_resolve_data_classification(mission, metadata)):
                escalation = await escalation_fn(
                    mission_id=mission.mission_id,
                    gate=escalation_gate,
                    dossier=escalation_dossier,
                    research=metadata.get("runtime_qc_research")
                    if isinstance(metadata.get("runtime_qc_research"), dict)
                    else None,
                    feature_contract=feature,
                    attempts_run=int(execution.get("repair_attempts") or 0),
                )
        finally:
            current_phase_category.reset(esc_tok)
    except Exception as exc:
        LOGGER.warning("PM QC escalation generation failed for %s: %s", mission.mission_id, exc)
        escalation = None
    if isinstance(escalation, dict):
        metadata["qc_blocker_resolution"] = escalation
        _mark_operator_decisions_consumed(metadata)
        updated = await asyncio.to_thread(
            _merge_or_update_metadata,
            rt._pkg().storage,
            settings,
            mission.mission_id,
            {
                "qc_blocker_resolution": escalation,
                "qc_operator_decisions": metadata.get("qc_operator_decisions"),
            },
            metadata,
        ) or updated
    return updated
