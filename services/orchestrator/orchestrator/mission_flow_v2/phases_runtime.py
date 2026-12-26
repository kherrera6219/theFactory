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
import logging
from typing import Any

from .. import build_artifacts as build_artifact_support
from ..dependency_absorption import (  # noqa: F401
    build_dependency_absorption_reports,
    build_sbom_delta,
    execute_absorption,
    mission_requires_dependency_absorption,
)
from ..expanded_roles import compute_artifact_digest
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
from .runtime_gap import gap_blocks, passed_execution, stale_revision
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
    from .. import mission_flow_v2 as pkg

    return pkg


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _register_runtime_spend_policy(mission_id: str, metadata: dict[str, Any]) -> None:
    from ..llm_cost_ledger import register_mission_spend_policy

    fc = _dict_or_empty(metadata.get("feature_contract"))
    est = _dict_or_empty(fc.get("cost_estimate"))
    saved = metadata.get("spend_cap")
    cap = _resolve_effective_spend_cap_usd(metadata, fc, est, saved)
    if cap is None:
        return
    override = isinstance(saved, dict) and saved.get("operator_override") is True
    register_mission_spend_policy(
        mission_id,
        cap_usd=float(cap),
        policy="continue" if override else _resolve_spend_policy(metadata, fc),
        operator_override=override,
    )


def _invalidate_runtime_revision(metadata: dict[str, Any], cached: dict[str, Any]) -> None:
    _requalify_runtime_qc(metadata, cached)
    for key in ("gap_analysis_report", "error_sweep_report", "entrypoint_sweep_report",
                "visual_qc_report", "preservation_report"):
        metadata.pop(key, None)


async def _handle_cached_runtime_qc(
    *,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    cached_report: dict[str, Any],
) -> tuple[Any, bool, dict[str, Any]] | None:
    if stale_revision(metadata, cached_report):
        _invalidate_runtime_revision(metadata, cached_report)
        return None
    if _cached_runtime_qc_is_stale(cached_report):
        if _report_harness_version(cached_report) < RQCA_HARNESS_VERSION:
            _requalify_runtime_qc(metadata, cached_report)
        return None
    cached_qc_assessment = _dict_or_empty(cached_report.get("qc_assessment"))
    preservation = cached_report.get("preservation_report")
    if _baseline_policy(metadata) == "greenfield" and isinstance(preservation, dict):
        cached_report = {k: v for k, v in cached_report.items() if k != "preservation_report"}
        metadata["runtime_qc_report"] = cached_report
        mission = await asyncio.to_thread(
            _pkg().storage.update_mission_metadata, settings, mission.mission_id, metadata
        ) or mission
        preservation = None
    spend_state, spend_changed = await _refresh_spend_cap_state(
        settings=settings, mission_id=mission.mission_id, metadata=metadata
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
        gap_blocks(metadata)
        or metadata.get("post_repair_qc_blocked") is True
        or metadata.get("security_qc_blocked") is True
        or metadata.get("visual_qc_blocked") is True
        or metadata.get("requirement_validation_blocked") is True
    ):
        ready = False
    # Older installations saved successful results without identifying the code
    # they tested. Recheck those once before delivery, but preserve existing holds.
    if ready and (
        not cached_report.get("artifact_digest")
        or not _dict_or_empty(metadata.get("gap_analysis_report")).get("artifact_digest")
    ):
        _invalidate_runtime_revision(metadata, cached_report)
        return None
    return mission, ready, cached_report


async def _ensure_testdata_manifest(
    *,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    target_language: str,
) -> dict[str, Any]:
    existing = metadata.get("testdata_manifest")
    if isinstance(existing, dict):
        return existing
    raw_tests = metadata.get("integration_tests")
    manifest = await generate_testdata_manifest(
        mission_id=mission.mission_id,
        generated_output=generated_output,
        integration_tests=raw_tests if isinstance(raw_tests, dict) else None,
        mission_contract=_dict_or_empty(metadata.get("mission_contract")),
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
            _pkg().storage.insert_testdata_manifest, settings, mission.mission_id, manifest
        )
    except Exception as exc:
        LOGGER.warning(
            "failed to persist testdata manifest for %s: %s",
            mission.mission_id,
            exc,
            exc_info=True,
        )
    return dict(manifest) if isinstance(manifest, dict) else {}


async def _persist_runtime_qc_report_and_audit(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    execution: dict[str, Any],
    qc_assessment: dict[str, Any],
    preservation_report: dict[str, Any] | None,
) -> dict[str, Any]:
    runtime_qc_report: dict[str, Any] = {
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
        LOGGER.warning(
            "failed to persist runtime QC report for %s: %s",
            mission.mission_id,
            exc,
            exc_info=True,
        )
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
    return runtime_qc_report


async def _run_post_runtime_qc_subgates(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    updated: Any,
    metadata: dict[str, Any],
    generated_output: Any,
    manifest: dict[str, Any],
    execution: dict[str, Any],
    target_language: str,
    blocked: bool,
) -> tuple[Any, bool, bool, bool]:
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

    # A security/visual polish may have changed the bundle since runtime QC.
    if execution.get("artifact_digest") != compute_artifact_digest(generated_output):
        execution = await run_runtime_qc(
            mission_id=mission.mission_id, generated_output=generated_output,
            testdata_manifest=manifest, integration_tests=metadata.get("integration_tests"),
            language=target_language, settings=settings,
        )
        execution["artifact_digest"] = compute_artifact_digest(generated_output)
    generated_output, execution = await _run_post_qc_sweeps_and_gap_analysis(
        settings=settings,
        mission=mission,
        metadata=metadata,
        generated_output=generated_output,
        manifest=manifest,
        execution=execution,
        target_language=target_language,
    )
    if metadata["runtime_qc_report"].get("artifact_digest") != execution.get("artifact_digest"):
        updated, recheck_blocked = await _refresh_repaired_runtime_qc(
            app=app, settings=settings, mission=updated or mission, metadata=metadata,
            execution=execution, target_language=target_language,
        )
        blocked = blocked or recheck_blocked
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
    metadata.pop("post_qc_pending", None)
    # Expanded roles are optional. Always persist the final sweeps and gate
    # decision, including failures, even when no postbuild role was selected.
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata, settings, mission.mission_id, metadata
    ) or updated
    return updated, security_blocked, visual_blocked, validation_blocked or blocked or gap_blocks(metadata)


async def _refresh_repaired_runtime_qc(
    *, app: Any, settings: Any, mission: Any, metadata: dict[str, Any],
    execution: dict[str, Any], target_language: str,
) -> tuple[Any, bool]:
    """Verify the accepted revision against the original workspace baseline."""
    from ..workspace import sync_generated_output_to_workspace

    await asyncio.to_thread(
        sync_generated_output_to_workspace, mission.mission_id, metadata,
        metadata["generated_output"], settings=settings,
        commit_message=f"mission {mission.mission_id}: post-build repair",
    )
    previous = metadata.pop("preservation_report", None)
    preservation = await _evaluate_workspace_preservation(
        metadata=metadata, settings=settings, enforcement_enabled=True,
    )
    if previous and not preservation:
        preservation = {"verdict": "UNVERIFIABLE", "reason": "Post-repair baseline unavailable"}
        metadata["preservation_report"] = preservation
    execution = _apply_preservation_regression(execution, preservation)
    execution["repair_succeeded"] = passed_execution(execution) and not _preservation_blocks(preservation)
    assessment = await generate_rqca_assessment(
        mission_id=mission.mission_id, execution_result=execution,
        mission_contract=_dict_or_empty(metadata.get("mission_contract")),
        language=target_language, integration_tests=metadata.get("integration_tests"),
    )
    await _persist_runtime_qc_report_and_audit(
        app=app, settings=settings, mission=mission, metadata=metadata,
        execution=execution, qc_assessment=assessment, preservation_report=preservation,
    )
    spend_state, _ = await _refresh_spend_cap_state(
        settings=settings, mission_id=mission.mission_id, metadata=metadata,
    )
    ready, _, _ = _evaluate_runtime_qc_gate(
        enforcement_enabled=True, qc_verdict=assessment.get("qc_verdict"),
        preservation_report=preservation, spend_state=spend_state,
        spend_cap_hit=metadata.get("spend_cap_hit") is True,
    )
    metadata["post_repair_qc_blocked"] = (
        not execution["repair_succeeded"] or assessment.get("qc_verdict") == "FAIL"
    )
    if not ready or metadata["post_repair_qc_blocked"]:
        return mission, True
    mission = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata, settings, mission.mission_id, metadata
    ) or mission
    refreshed = await _ensure_verified_build_artifact(app=app, settings=settings, mission=mission)
    if isinstance(getattr(refreshed, "metadata", None), dict):
        metadata.update(refreshed.metadata)
    return refreshed or mission, False


async def _ensure_integration_tests_before_qc(
    *,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
) -> None:
    if isinstance(metadata.get("integration_tests"), dict):
        return
    integration_tests = await generate_integration_tests(
        mission_id=mission.mission_id,
        mission_context=_mission_context(mission, metadata),
        generated_output=generated_output,
        mission_contract=_dict_or_empty(metadata.get("mission_contract")),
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


def _runtime_qc_unavailable_reason(
    settings: Any, mission: Any, generated_output: dict[str, Any]
) -> str | None:
    from ..rqca_agent import _LANGUAGE_RUNTIMES  # noqa: PLC0415

    qc_language = str(
        mission.requested_target_language or generated_output.get("language") or ""
    ).strip().lower()
    if (
        not bool(getattr(settings, "testdata_agent_enabled", False))
        and qc_language not in _LANGUAGE_RUNTIMES
        and not bool(getattr(settings, "rqca_agent_enabled", False))
    ):
        return f"TESTDATA disabled and no known runtime for {qc_language or 'unknown'}"
    return None


async def _prepare_runtime_qc(
    *,
    app: Any,
    settings: Any,
    mission: Any,
) -> tuple[Any, bool, dict[str, Any]]:
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    cached_report = metadata.get("runtime_qc_report")
    if isinstance(cached_report, dict) and not cached_report.get("skipped"):
        cached_result = await _handle_cached_runtime_qc(
            settings=settings, mission=mission, metadata=metadata, cached_report=cached_report
        )
        if cached_result is not None:
            return cached_result

    generated_output = metadata.get("generated_output")
    if not isinstance(generated_output, dict):
        return await _persist_runtime_qc_skip(
            settings=settings, mission=mission, metadata=metadata, reason="no generated output"
        )
    skip_reason = _runtime_qc_unavailable_reason(settings, mission, generated_output)
    if skip_reason is not None:
        return await _persist_runtime_qc_skip(
            settings=settings, mission=mission, metadata=metadata, reason=skip_reason
        )
    target_language = mission.requested_target_language or str(
        generated_output.get("language") or "python"
    )
    _register_runtime_spend_policy(mission.mission_id, metadata)

    if not bool(getattr(settings, "rqca_agent_enabled", False)):
        if bool(getattr(settings, "testdata_agent_enabled", False)):
            await _ensure_testdata_manifest(
                settings=settings,
                mission=mission,
                metadata=metadata,
                generated_output=generated_output,
                target_language=target_language,
            )
        return await _persist_runtime_qc_skip(
            settings=settings, mission=mission, metadata=metadata, reason="RQCA disabled"
        )

    await _ensure_integration_tests_before_qc(
        mission=mission, metadata=metadata, generated_output=generated_output
    )
    manifest = await _ensure_testdata_manifest(
        settings=settings,
        mission=mission,
        metadata=metadata,
        generated_output=generated_output,
        target_language=target_language,
    )
    await _ensure_workspace_dependencies_provisioned(
        metadata=metadata,
        generated_output=generated_output,
        manifest=manifest,
        mission_id=mission.mission_id,
        target_language=target_language,
        settings=settings,
    )
    raw_tests = metadata.get("integration_tests")
    execution = await run_runtime_qc(
        mission_id=mission.mission_id,
        generated_output=generated_output,
        testdata_manifest=manifest,
        integration_tests=raw_tests if isinstance(raw_tests, dict) else None,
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
        metadata=metadata, settings=settings, enforcement_enabled=enforcement_enabled
    )
    execution = _apply_preservation_regression(execution, preservation_report)
    if (
        execution.get("verdict") == "FAIL"
        and not metadata.get("runtime_qc_repair_attempted")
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

    return await _finalize_runtime_qc_evaluation(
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


async def _finalize_runtime_qc_evaluation(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: Any,
    manifest: dict[str, Any],
    execution: dict[str, Any],
    preservation_report: dict[str, Any] | None,
    target_language: str,
    enforcement_enabled: bool,
) -> tuple[Any, bool, dict[str, Any]]:
    execution["artifact_digest"] = compute_artifact_digest(generated_output)
    metadata.pop("post_repair_qc_blocked", None)
    metadata["post_qc_pending"] = True
    raw_tests_after = metadata.get("integration_tests")
    qc_assessment = await generate_rqca_assessment(
        mission_id=mission.mission_id,
        execution_result=execution,
        mission_contract=_dict_or_empty(metadata.get("mission_contract")),
        language=target_language,
        integration_tests=raw_tests_after if isinstance(raw_tests_after, dict) else None,
    )
    runtime_qc_report = await _persist_runtime_qc_report_and_audit(
        app=app,
        settings=settings,
        mission=mission,
        metadata=metadata,
        execution=execution,
        qc_assessment=qc_assessment,
        preservation_report=preservation_report,
    )
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata, settings, mission.mission_id, metadata
    )
    preservation_blocked = bool(enforcement_enabled and _preservation_blocks(preservation_report))
    spend_state, spend_changed = await _refresh_spend_cap_state(
        settings=settings, mission_id=mission.mission_id, metadata=metadata
    )
    if spend_changed:
        updated = await asyncio.to_thread(
            _pkg().storage.update_mission_metadata, settings, mission.mission_id, metadata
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
    updated, security_blocked, visual_blocked, validation_blocked = (
        await _run_post_runtime_qc_subgates(
            app=app,
            settings=settings,
            mission=mission,
            updated=updated,
            metadata=metadata,
            generated_output=generated_output,
            manifest=manifest,
            execution=execution,
            target_language=target_language,
            blocked=blocked,
        )
    )
    return (
        updated or mission,
        not (blocked or security_blocked or visual_blocked or validation_blocked),
        metadata["runtime_qc_report"],
    )


def _apply_preservation_regression(
    execution: dict[str, Any],
    preservation_report: dict[str, Any] | None,
) -> dict[str, Any]:
    if not (
        isinstance(preservation_report, dict)
        and preservation_report.get("verdict") == "REGRESSED"
        and execution.get("verdict") != "FAIL"
    ):
        return execution
    return {
        **execution,
        "verdict": "FAIL",
        "exit_code": preservation_report.get("exit_code") or 1,
        "stderr_preview": (
            f"Baseline regression in: {', '.join(preservation_report.get('regressed_tests') or [])}\n"
            + str(
                preservation_report.get("stderr_preview")
                or preservation_report.get("stdout_preview")
                or ""
            )
        )[:4000],
    }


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
            exc,
            exc_info=True,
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
    except Exception as exc:
        LOGGER.warning(
            "Beta result dispatch failed for mission %s (non-blocking): %s",
            mission_id,
            exc,
            exc_info=True,
        )


async def _sort_pod_standards_by_neo4j(
    settings: Any, mission_id: str, pod_group_standards: dict[str, Any]
) -> dict[str, Any]:
    if not (settings.neo4j_enabled and pod_group_standards):
        return pod_group_standards
    try:
        from .. import neo4j_store as _neo4j

        graph_nodes = await asyncio.to_thread(
            _neo4j.list_logicnodes_by_depth, settings, mission_id, 2000
        )
        if not graph_nodes:
            return pod_group_standards
        ordered: dict[str, Any] = {}
        for node in graph_nodes:
            nid = node["node_id"]
            if nid in pod_group_standards:
                ordered[nid] = pod_group_standards[nid]
        for nid, val in pod_group_standards.items():
            ordered.setdefault(nid, val)
        return ordered
    except Exception as neo_exc:
        LOGGER.warning(
            "v2: neo4j depth sort skipped for %s: %s",
            mission_id,
            neo_exc,
            exc_info=True,
        )
        return pod_group_standards


async def _maybe_run_fusion_codegen(
    *,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    mission_contract: dict[str, Any],
    master_stream: dict[str, Any],
) -> None:
    output_mode = str(metadata.get("output_mode") or "FULL_BUILD").strip().upper()
    if not (
        output_mode != "ANALYZE_ONLY"
        and master_stream.get("ready_for_codegen")
        and not build_artifact_support.mission_has_generated_output(metadata)
    ):
        return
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
            specialist_agent_id=generated_output.get("specialist_agent_id", specialist_agent_id),
            pod_manager_agent_id=beta_pod_manager,
            logicnode_id=f"ln-{mission.mission_id}-fused",
            confidence_score=0.0,
            source_language=str(generated_output.get("language") or "python"),
            payload={"unified_node_count": master_stream.get("total_unified_nodes")},
        )
    except Exception as exc:
        LOGGER.warning(
            "v2: fusion codegen failed for mission %s: %s",
            mission.mission_id,
            exc,
            exc_info=True,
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
    del app, validator, emit_state_event_fn
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    pod_group_standards = metadata.get("pod_group_standards") or {}
    mission_contract = metadata.get("mission_contract") or {}
    _verify_rir_module_signatures(mission.mission_id)
    pod_group_standards = await _sort_pod_standards_by_neo4j(
        settings, mission.mission_id, pod_group_standards
    )
    try:
        master_stream = await _pkg().generate_master_logic_stream(
            pod_group_standards=pod_group_standards,
            mission_contract=mission_contract,
            mission_context=_mission_context(mission, metadata),
        )
    except Exception as exc:
        LOGGER.warning(
            "v2: fusion failed for mission %s: %s",
            mission.mission_id,
            exc,
            exc_info=True,
        )
        master_stream = {
            "master_logic_stream": [],
            "total_unified_nodes": 0,
            "eliminated_across_pods": 0,
            "ready_for_codegen": False,
            "source": "error",
        }

    metadata["master_logic_stream"] = master_stream
    await _maybe_run_fusion_codegen(
        settings=settings,
        mission=mission,
        metadata=metadata,
        mission_contract=mission_contract,
        master_stream=master_stream,
    )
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
        _pkg().storage.update_mission_metadata, settings, mission.mission_id, metadata
    )
    return updated or mission
