"""Mission Flow v2 runtime-QC, dependency-absorption, and fusion phase drivers.

Cohesive helper submodules:
- ``runtime_qc_helpers``       : staleness/harness checks, skip persistence,
                                 preservation & spend-cap gates, dependency
                                 provisioning, and post-QC error/gap sweeps.
- ``runtime_repair_helpers``   : test-failure triage retry, repair playbooks,
                                 multi-turn surgical repair loop, and PM
                                 blocker escalation.
- ``runtime_polish_helpers``   : security/crypto QC + bounded repair and
                                 visual/UX/audio QC + bounded polish.
- ``runtime_postbuild_helpers``: dependency-absorption preparation/execution and
                                 post-build expanded-role verification.

All previously exported symbols and test monkeypatch targets remain available
on this module and are resolved dynamically by the helper submodules.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
from typing import Any

from .. import build_artifacts as build_artifact_support
from ..dependency_absorption import (  # noqa: F401
    build_dependency_absorption_reports,
    build_sbom_delta,
    execute_absorption,
    mission_requires_dependency_absorption,
)
from ..llm_delegation import (  # noqa: F401
    build_pm_qc_escalation,
    generate_integration_tests,
    generate_rqca_assessment,
    research_qc_blocker,
    triage_test_failure,
)
from ..mission_flow import (
    CEO_AGENT_ID,
    append_chain_event,
    resolve_pod_manager_agent_id,
    resolve_specialist_agent_id,
    with_chain_defaults,
)
from ..protocol_bus_emissions import EMISSION_KEY, PBLA_SPECIALIST_RESULT
from ..rqca_agent import RQCA_HARNESS_VERSION, run_runtime_qc
from ..testdata_agent import generate_testdata_manifest
from .base import (  # noqa: F401
    _chain_event_exists,
    _extension_for_language,
    _mission_context,
    _record_artifact,
    _setting_bool,
    _validate_agent_id,
)
from .phases_build import _ensure_verified_build_artifact  # noqa: F401
from .runtime_polish_helpers import (  # noqa: F401
    _maybe_run_security_qc_and_repair,
    _maybe_run_visual_audio_qc_and_polish,
)
from .runtime_postbuild_helpers import (  # noqa: F401
    _build_and_persist_qc_escalation,
    _prepare_depabs_execution,
    _prepare_dependency_absorption_reports,
    _run_postbuild_expanded_roles,
)
from .runtime_qc_helpers import (  # noqa: F401
    _baseline_policy,
    _cached_runtime_qc_is_stale,
    _ensure_workspace_dependencies_provisioned,
    _evaluate_runtime_qc_gate,
    _evaluate_workspace_preservation,
    _has_unconsumed_operator_decision,
    _mark_operator_decisions_consumed,
    _persist_runtime_qc_skip,
    _preservation_blocks,
    _refresh_spend_cap_state,
    _report_harness_version,
    _requalify_runtime_qc,
    _resolve_effective_spend_cap_usd,
    _resolve_spend_policy,
    _run_post_qc_sweeps_and_gap_analysis,
    _tests_were_flattened,
)
from .runtime_repair_helpers import (  # noqa: F401
    _attach_repair_playbooks,
    _retry_with_corrected_tests,
    _run_runtime_qc_repair_loop,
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
    return importlib.import_module(__package__)


async def _prepare_runtime_qc(
    *,
    app: Any,
    settings: Any,
    mission: Any,
) -> tuple[Any, bool, dict[str, Any]]:
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)

    cached_report = metadata.get("runtime_qc_report")
    if isinstance(cached_report, dict) and not cached_report.get("skipped"):
        # Reuse a real QC report on completion retries so the sandbox is not
        # re-run. Re-assess dishonest started_only PASS reports from older builds.
        if _cached_runtime_qc_is_stale(cached_report) and (
            _report_harness_version(cached_report) < RQCA_HARNESS_VERSION
        ):
            _requalify_runtime_qc(metadata, cached_report)
        elif not _cached_runtime_qc_is_stale(cached_report):
            cached_qc_assessment = cached_report.get("qc_assessment")
            if not isinstance(cached_qc_assessment, dict):
                cached_qc_assessment = {}
            preservation = cached_report.get("preservation_report")
            if _baseline_policy(metadata) == "greenfield" and isinstance(preservation, dict):
                cached_report = {k: v for k, v in cached_report.items() if k != "preservation_report"}
                metadata["runtime_qc_report"] = cached_report
                mission = await asyncio.to_thread(
                    _pkg().storage.update_mission_metadata, settings, mission.mission_id, metadata
                ) or mission
                preservation = None
            spend_state, spend_changed = await _refresh_spend_cap_state(
                settings=settings,
                mission_id=mission.mission_id,
                metadata=metadata,
            )
            if spend_changed:
                mission = await asyncio.to_thread(
                    _pkg().storage.update_mission_metadata, settings, mission.mission_id, metadata
                ) or mission
            ready, _blocked, _paused = _evaluate_runtime_qc_gate(
                enforcement_enabled=_setting_bool(settings, "rqca_enforcement_enabled", False),
                qc_verdict=cached_qc_assessment.get("qc_verdict"),
                preservation_report=preservation,
                spend_state=spend_state,
                spend_cap_hit=metadata.get("spend_cap_hit") is True,
            )
            if (
                metadata.get("security_qc_blocked") is True
                or metadata.get("visual_qc_blocked") is True
                or metadata.get("requirement_validation_blocked") is True
            ):
                ready = False
            return mission, ready, cached_report

    generated_output = metadata.get("generated_output")
    if not isinstance(generated_output, dict):
        return await _persist_runtime_qc_skip(
            settings=settings,
            mission=mission,
            metadata=metadata,
            reason="no generated output",
        )
    # RQCA carries its own runtimes in _LANGUAGE_RUNTIMES; skip only when both
    # testdata and a known runtime are unavailable and RQCA is disabled.
    from ..rqca_agent import _LANGUAGE_RUNTIMES  # noqa: PLC0415

    qc_language = str(
        mission.requested_target_language or generated_output.get("language") or ""
    ).strip().lower()
    if (
        not bool(getattr(settings, "testdata_agent_enabled", False))
        and qc_language not in _LANGUAGE_RUNTIMES
        and not bool(getattr(settings, "rqca_agent_enabled", False))
    ):
        return await _persist_runtime_qc_skip(
            settings=settings,
            mission=mission,
            metadata=metadata,
            reason=f"TESTDATA disabled and no known runtime for {qc_language or 'unknown'}",
        )
    target_language = mission.requested_target_language or str(
        generated_output.get("language") or "python"
    )
    from ..llm_cost_ledger import register_mission_spend_policy

    fc = metadata.get("feature_contract") if isinstance(metadata.get("feature_contract"), dict) else {}
    est = fc.get("cost_estimate") if isinstance(fc.get("cost_estimate"), dict) else {}
    saved = metadata.get("spend_cap")
    cap = _resolve_effective_spend_cap_usd(metadata, fc, est, saved)
    if cap is not None:
        override = isinstance(saved, dict) and saved.get("operator_override") is True
        register_mission_spend_policy(
            mission.mission_id,
            cap_usd=float(cap),
            policy="continue" if override else _resolve_spend_policy(metadata, fc),
            operator_override=override,
        )

    if not bool(getattr(settings, "rqca_agent_enabled", False)):
        manifest = metadata.get("testdata_manifest")
        if not isinstance(manifest, dict) and bool(
            getattr(settings, "testdata_agent_enabled", False)
        ):
            manifest = await generate_testdata_manifest(
                mission_id=mission.mission_id,
                generated_output=generated_output,
                integration_tests=metadata.get("integration_tests")
                if isinstance(metadata.get("integration_tests"), dict)
                else None,
                mission_contract=metadata.get("mission_contract")
                if isinstance(metadata.get("mission_contract"), dict)
                else {},
                language=target_language,
                settings=settings,
            )
            metadata["testdata_manifest"] = manifest
            append_chain_event(
                metadata,
                event_type="MISSION_TESTDATA_MANIFEST_READY",
                agent_id="AGENT-40-TESTDATA",
                details={
                    "base_image": manifest.get("base_image"),
                    "timeout_seconds": manifest.get("timeout_seconds"),
                    "synthetic_input_count": len(manifest.get("synthetic_inputs") or []),
                    "source": manifest.get("source"),
                },
            )
            try:
                await asyncio.to_thread(
                    _pkg().storage.insert_testdata_manifest,
                    settings,
                    mission.mission_id,
                    manifest,
                )
            except Exception as exc:
                LOGGER.warning(
                    "failed to persist testdata manifest for %s: %s",
                    mission.mission_id,
                    exc,
                )
        return await _persist_runtime_qc_skip(
            settings=settings,
            mission=mission,
            metadata=metadata,
            reason="RQCA disabled",
        )

    # Generate tests before the testdata manifest so the QC command can name them.
    if not isinstance(metadata.get("integration_tests"), dict):
        integration_tests = await generate_integration_tests(
            mission_id=mission.mission_id,
            mission_context=_mission_context(mission, metadata),
            generated_output=generated_output
            if isinstance(generated_output, dict)
            else None,
            mission_contract=metadata.get("mission_contract")
            if isinstance(metadata.get("mission_contract"), dict)
            else {},
        )
        metadata["integration_tests"] = integration_tests
        if not _chain_event_exists(metadata, "MISSION_INTEGRATION_TESTS_GENERATED"):
            append_chain_event(
                metadata,
                event_type="MISSION_INTEGRATION_TESTS_GENERATED",
                agent_id="AGENT-10-TESTER",
                details={
                    "test_filename": integration_tests.get("test_filename"),
                    "test_case_count": len(integration_tests.get("test_cases") or []),
                    "framework": integration_tests.get("framework"),
                    "source": integration_tests.get("source"),
                    "when": "before_runtime_qc",
                },
            )

    manifest = metadata.get("testdata_manifest")
    if not isinstance(manifest, dict):
        manifest = await generate_testdata_manifest(
            mission_id=mission.mission_id,
            generated_output=generated_output,
            integration_tests=metadata.get("integration_tests")
            if isinstance(metadata.get("integration_tests"), dict)
            else None,
            mission_contract=metadata.get("mission_contract")
            if isinstance(metadata.get("mission_contract"), dict)
            else {},
            language=target_language,
            settings=settings,
        )
        metadata["testdata_manifest"] = manifest
        append_chain_event(
            metadata,
            event_type="MISSION_TESTDATA_MANIFEST_READY",
            agent_id="AGENT-40-TESTDATA",
            details={
                "base_image": manifest.get("base_image"),
                "timeout_seconds": manifest.get("timeout_seconds"),
                "synthetic_input_count": len(manifest.get("synthetic_inputs") or []),
                "source": manifest.get("source"),
            },
        )
        try:
            await asyncio.to_thread(
                _pkg().storage.insert_testdata_manifest,
                settings,
                mission.mission_id,
                manifest,
            )
        except Exception as exc:
            LOGGER.warning(
                "failed to persist testdata manifest for %s: %s",
                mission.mission_id,
                exc,
            )

    await _ensure_workspace_dependencies_provisioned(
        metadata=metadata,
        generated_output=generated_output,
        manifest=manifest,
        mission_id=mission.mission_id,
        target_language=target_language,
        settings=settings,
    )

    execution = await run_runtime_qc(
        mission_id=mission.mission_id,
        generated_output=generated_output,
        testdata_manifest=manifest,
        integration_tests=metadata.get("integration_tests")
        if isinstance(metadata.get("integration_tests"), dict)
        else None,
        language=target_language,
        settings=settings,
    )
    execution = await _retry_with_corrected_tests(
        mission=mission,
        metadata=metadata,
        generated_output=generated_output,
        manifest=manifest,
        execution=execution,
        target_language=target_language,
        settings=settings,
    )
    enforcement_enabled = _setting_bool(settings, "rqca_enforcement_enabled", False)
    preservation_report = await _evaluate_workspace_preservation(
        metadata=metadata,
        settings=settings,
        enforcement_enabled=enforcement_enabled,
    )
    if (
        isinstance(preservation_report, dict)
        and preservation_report.get("verdict") == "REGRESSED"
        and execution.get("verdict") != "FAIL"
    ):
        execution = {
            **execution,
            "verdict": "FAIL",
            "exit_code": preservation_report.get("exit_code") or 1,
            "stderr_preview": (
                f"Baseline regression in: {', '.join(preservation_report.get('regressed_tests') or [])}\n"
                + str(preservation_report.get("stderr_preview") or preservation_report.get("stdout_preview") or "")
            )[:4000],
        }
    if (
        execution.get("verdict") == "FAIL"
        and not metadata.get("runtime_qc_repair_attempted")
        and isinstance(generated_output, dict)
        and str(generated_output.get("generated_code") or "").strip()
    ):
        metadata, generated_output, execution, preservation_report = (
            await _run_runtime_qc_repair_loop(
                app=app,
                settings=settings,
                mission=mission,
                metadata=metadata,
                generated_output=generated_output,
                manifest=manifest,
                execution=execution,
                preservation_report=preservation_report,
                target_language=target_language,
                enforcement_enabled=enforcement_enabled,
            )
        )

    qc_assessment = await generate_rqca_assessment(
        mission_id=mission.mission_id,
        execution_result=execution,
        mission_contract=metadata.get("mission_contract")
        if isinstance(metadata.get("mission_contract"), dict)
        else {},
        language=target_language,
        integration_tests=metadata.get("integration_tests")
        if isinstance(metadata.get("integration_tests"), dict)
        else None,
    )
    runtime_qc_report = {
        **execution,
        "qc_assessment": qc_assessment,
        "harness_version": RQCA_HARNESS_VERSION,
        **(
            {"preservation_report": preservation_report}
            if isinstance(preservation_report, dict)
            else {}
        ),
    }
    metadata["runtime_qc_report"] = runtime_qc_report
    if isinstance(preservation_report, dict):
        pres_verdict = str(preservation_report.get("verdict") or "UNVERIFIABLE").upper()
        pres_event = (
            "MISSION_PRESERVATION_VERIFIED"
            if pres_verdict == "PRESERVED"
            else (
                "MISSION_PRESERVATION_REGRESSED"
                if pres_verdict == "REGRESSED"
                else "MISSION_PRESERVATION_UNVERIFIABLE"
            )
        )
        append_chain_event(
            metadata,
            event_type=pres_event,
            agent_id="AGENT-10-TESTER",
            details={
                "verdict": pres_verdict,
                "regressed_tests": preservation_report.get("regressed_tests") or [],
                "reason": preservation_report.get("reason") or "",
            },
        )
    append_chain_event(
        metadata,
        event_type="MISSION_RUNTIME_QC_COMPLETE",
        agent_id="AGENT-41-RQCA",
        details={
            "execution_verdict": execution.get("verdict"),
            "qc_verdict": qc_assessment.get("qc_verdict"),
            "execution_type": execution.get("execution_type"),
            "deployment_safe": qc_assessment.get("deployment_safe"),
            "source": execution.get("source"),
        },
    )
    try:
        await asyncio.to_thread(
            _pkg().storage.insert_runtime_qc_report,
            settings,
            mission.mission_id,
            execution,
            qc_assessment,
        )
    except Exception as exc:
        LOGGER.warning("failed to persist runtime QC report for %s: %s", mission.mission_id, exc)
    await _pkg().record_audit_event(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id="AGENT-41-RQCA",
        service_name="orchestrator",
        event_type="MISSION_RUNTIME_QC_COMPLETE",
        object_type="runtime_qc_report",
        object_id=mission.mission_id,
        payload_summary={
            "execution_verdict": execution.get("verdict"),
            "qc_verdict": qc_assessment.get("qc_verdict"),
            "execution_type": execution.get("execution_type"),
        },
        content_hash_source=runtime_qc_report,
    )
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    preservation_blocked = bool(
        enforcement_enabled and _preservation_blocks(preservation_report)
    )
    spend_state, spend_changed = await _refresh_spend_cap_state(
        settings=settings,
        mission_id=mission.mission_id,
        metadata=metadata,
    )
    if spend_changed:
        updated = await asyncio.to_thread(
            _pkg().storage.update_mission_metadata,
            settings,
            mission.mission_id,
            metadata,
        )
    _ready, blocked, spend_paused = _evaluate_runtime_qc_gate(
        enforcement_enabled=enforcement_enabled,
        qc_verdict=qc_assessment.get("qc_verdict"),
        preservation_report=preservation_report,
        spend_state=spend_state,
        spend_cap_hit=metadata.get("spend_cap_hit") is True,
    )
    if spend_paused:
        return updated or mission, False, runtime_qc_report
    if blocked:
        updated = await _build_and_persist_qc_escalation(
            settings=settings,
            mission=mission,
            updated=updated,
            metadata=metadata,
            generated_output=generated_output,
            execution=execution,
            preservation_report=preservation_report,
            preservation_blocked=preservation_blocked,
        )
    security_blocked = False
    build_tier = str(metadata.get("build_tier") or "full_v1").strip().lower()
    if (
        not blocked
        and _setting_bool(settings, "security_engineering_enabled", True)
        and isinstance(generated_output, dict)
        and (
            isinstance(metadata.get("security_architecture_spec"), dict)
            or build_tier in {"full_v1", "enterprise_grade"}
            or str(metadata.get("mission_type") or "").strip().upper() == "SECURITY_HARDEN"
        )
    ):
        updated, security_blocked = await _maybe_run_security_qc_and_repair(
            app=app,
            settings=settings,
            mission=updated or mission,
            metadata=metadata,
            generated_output=generated_output,
            manifest=manifest,
            target_language=target_language,
        )
        if isinstance(metadata.get("generated_output"), dict):
            generated_output = metadata["generated_output"]

    visual_blocked = False
    if (
        not blocked
        and not security_blocked
        and _setting_bool(settings, "visual_qc_enabled", True)
        and isinstance(generated_output, dict)
        and (
            isinstance(metadata.get("visual_design_brief"), dict)
            or isinstance(metadata.get("audio_design_brief"), dict)
            or str(target_language or "").lower() in {"javascript", "typescript"}
        )
    ):
        updated, visual_blocked = await _maybe_run_visual_audio_qc_and_polish(
            app=app,
            settings=settings,
            mission=updated or mission,
            metadata=metadata,
            generated_output=generated_output,
            manifest=manifest,
            execution=execution,
            target_language=target_language,
        )
        if isinstance(metadata.get("generated_output"), dict):
            generated_output = metadata["generated_output"]

    generated_output, execution = await _run_post_qc_sweeps_and_gap_analysis(
        settings=settings,
        mission=mission,
        metadata=metadata,
        generated_output=generated_output,
        manifest=manifest,
        execution=execution,
        target_language=target_language,
    )

    updated, validation_blocked = await _run_postbuild_expanded_roles(
        app=app,
        settings=settings,
        mission=mission,
        updated=updated,
        metadata=metadata,
        generated_output=generated_output,
        build_tier=build_tier,
        target_language=target_language,
    )

    return (
        updated or mission,
        not (blocked or security_blocked or visual_blocked or validation_blocked),
        runtime_qc_report,
    )


def _verify_rir_module_signatures(mission_id: str) -> None:
    """Best-effort ECDSA signature check on persisted RIR modules for *mission_id*."""
    import os

    store_path = os.getenv("REFINED_IR_STORE_PATH", "").strip()
    if not store_path:
        return
    try:
        from pathlib import Path

        from shared_runtime.crypto_signing import verify_artifact

        mission_dir = Path(store_path) / "missions" / mission_id
        if not mission_dir.is_dir():
            return
        for module_path in sorted(mission_dir.glob("*.rir.module.json")):
            if verify_artifact(module_path):
                LOGGER.info("RIR module signature verified: %s", module_path)
            else:
                LOGGER.warning(
                    "RIR module signature missing or invalid (non-fatal): %s",
                    module_path,
                )
    except Exception as exc:
        LOGGER.warning(
            "RIR module signature verification skipped for %s: %s",
            mission_id,
            type(exc).__name__,
        )


async def _send_beta_production_result(
    *,
    settings: Any,
    mission_id: str,
    specialist_agent_id: str,
    pod_manager_agent_id: str,
    logicnode_id: str,
    confidence_score: float,
    source_language: str,
    payload: dict[str, Any] | None = None,
) -> None:
    """Send the specialist's fused codegen result on the Protocol Beta lane (PBLA-03)."""
    from ..protocol_bus_producer import send_beta_result  # noqa: PLC0415

    try:
        await asyncio.to_thread(
            send_beta_result,
            settings=settings,
            sender=specialist_agent_id,
            recipient=pod_manager_agent_id,
            logicnode_id=logicnode_id,
            confidence_score=max(0.0, min(1.0, float(confidence_score))),
            source_language=source_language,
            payload={
                EMISSION_KEY: PBLA_SPECIALIST_RESULT,
                **(payload or {}),
            },
            correlation_id=f"beta-{mission_id}-{logicnode_id}",
        )
    except Exception:
        LOGGER.warning(
            "Beta result dispatch failed for mission %s (non-blocking)",
            mission_id,
        )


async def _prepare_fusion(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission: Any,
) -> Any:
    """Phase 9: CEO Logic Folding — fuse pod Group Standards into Master Logic Stream."""
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)

    pod_group_standards = metadata.get("pod_group_standards") or {}
    mission_contract = metadata.get("mission_contract") or {}

    _verify_rir_module_signatures(mission.mission_id)

    if settings.neo4j_enabled and pod_group_standards:
        try:
            from .. import neo4j_store as _neo4j

            graph_nodes = await asyncio.to_thread(
                _neo4j.list_logicnodes_by_depth,
                settings,
                mission.mission_id,
                2000,
            )
            if graph_nodes:
                depth_order = [n["node_id"] for n in graph_nodes]
                ordered: dict[str, Any] = {}
                for nid in depth_order:
                    if nid in pod_group_standards:
                        ordered[nid] = pod_group_standards[nid]
                for nid, val in pod_group_standards.items():
                    if nid not in ordered:
                        ordered[nid] = val
                pod_group_standards = ordered
        except Exception as neo_exc:
            LOGGER.warning(
                "v2: neo4j depth sort skipped for %s: %s", mission.mission_id, neo_exc
            )

    try:
        master_stream = await _pkg().generate_master_logic_stream(
            pod_group_standards=pod_group_standards,
            mission_contract=mission_contract,
            mission_context=_mission_context(mission, metadata),
        )
    except Exception as exc:
        LOGGER.warning("v2: fusion failed for mission %s: %s", mission.mission_id, exc)
        master_stream = {
            "master_logic_stream": [],
            "total_unified_nodes": 0,
            "eliminated_across_pods": 0,
            "ready_for_codegen": False,
            "source": "error",
        }

    metadata["master_logic_stream"] = master_stream

    output_mode = str(metadata.get("output_mode") or "FULL_BUILD").strip().upper()
    if (
        output_mode != "ANALYZE_ONLY"
        and master_stream.get("ready_for_codegen")
        and not build_artifact_support.mission_has_generated_output(metadata)
    ):
        specialist_agent_id = _validate_agent_id(
            metadata.get("assigned_specialist_agent_id"),
            fallback=resolve_specialist_agent_id(mission.requested_target_language),
        )
        try:
            generated_output = await _pkg().generate_code_from_contract(
                mission_context={
                    **_mission_context(mission, metadata),
                    "mission_contract": mission_contract,
                    "specialist_plan": metadata.get("specialist_plan") or {},
                    "master_logic_stream": master_stream,
                },
                specialist_agent_id=specialist_agent_id,
                mission_contract=mission_contract,
                logicnodes=master_stream.get("master_logic_stream") or [],
                target_language=mission.requested_target_language or "python",
            )
            metadata["generated_output"] = generated_output
            from ..workspace import sync_generated_output_to_workspace

            await asyncio.to_thread(
                sync_generated_output_to_workspace,
                mission.mission_id,
                metadata,
                generated_output,
                commit_message=f"mission {mission.mission_id}: fusion codegen",
                settings=settings,
            )
            beta_pod_manager = _validate_agent_id(
                metadata.get("assigned_pod_manager_agent_id"),
                fallback=resolve_pod_manager_agent_id(mission.requested_target_language),
            )
            await _send_beta_production_result(
                settings=settings,
                mission_id=mission.mission_id,
                specialist_agent_id=generated_output.get(
                    "specialist_agent_id", specialist_agent_id
                ),
                pod_manager_agent_id=beta_pod_manager,
                logicnode_id=f"ln-{mission.mission_id}-fused",
                confidence_score=0.0,
                source_language=str(generated_output.get("language") or "python"),
                payload={"unified_node_count": master_stream.get("total_unified_nodes")},
            )
        except Exception as exc:
            LOGGER.warning("v2: fusion codegen failed for mission %s: %s", mission.mission_id, exc)

    if not _chain_event_exists(metadata, "MISSION_LOGIC_FOLDED"):
        append_chain_event(
            metadata,
            event_type="MISSION_LOGIC_FOLDED",
            agent_id=CEO_AGENT_ID,
            details={
                "unified_nodes": master_stream["total_unified_nodes"],
                "eliminated": master_stream["eliminated_across_pods"],
                "ready_for_codegen": master_stream["ready_for_codegen"],
                "source": master_stream.get("source"),
            },
        )

    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission
