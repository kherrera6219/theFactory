from __future__ import annotations

import asyncio
import copy
import importlib
import inspect
import logging
from datetime import UTC, datetime
from typing import Any

from .. import build_artifacts as build_artifact_support
from ..dependency_absorption import (
    build_dependency_absorption_reports,
    build_sbom_delta,
    execute_absorption,
    mission_requires_dependency_absorption,
)
from ..llm_delegation import (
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
from .base import (
    _chain_event_exists,
    _extension_for_language,
    _mission_context,
    _record_artifact,
    _setting_bool,
    _validate_agent_id,
)
from .phases_build import _ensure_verified_build_artifact

LOGGER = logging.getLogger(__name__)


def _report_harness_version(report: dict[str, Any]) -> int:
    try:
        return int(report.get("harness_version") or 1)
    except (TypeError, ValueError):
        return 1


def _tests_were_flattened(integration_tests: Any) -> bool:
    """Generated tests stored before PR #511 had every newline replaced by a
    space, so no test file could be imported. Such tests must be regenerated,
    not re-run."""
    if not isinstance(integration_tests, dict):
        return False
    code = str(integration_tests.get("test_code") or "")
    return len(code) > 80 and "\n" not in code


def _cached_runtime_qc_is_stale(report: dict[str, Any]) -> bool:
    """True when a stored QC report used a verdict this build no longer trusts."""
    if _report_harness_version(report) < RQCA_HARNESS_VERSION:
        # Produced by a harness with since-fixed defects: its verdict -- PASS
        # or FAIL -- says as much about the harness as about the artifact.
        return True
    scope = str(report.get("verified_scope_detail") or "").strip().lower()
    if scope == "started_only":
        return True
    assessment = report.get("qc_assessment")
    qc_verdict = ""
    if isinstance(assessment, dict):
        qc_verdict = str(assessment.get("qc_verdict") or "").strip().upper()
    invocation_args = report.get("invocation_args") or []
    return (
        qc_verdict == "PASS"
        and not invocation_args
        and scope not in {"tests", "executed"}
    )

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


async def _prepare_dependency_absorption_reports(
    *,
    app: Any,
    settings: Any,
    mission: Any,
) -> tuple[Any, bool, dict[str, Any]]:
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
    await _pkg().record_audit_event(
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
        _pkg().storage.update_mission_metadata,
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
    if not bool(getattr(settings, "depabs_execution_enabled", False)):
        return mission
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    source_code = str(metadata.get("source_code") or "")
    absorption_report = metadata.get("dependency_absorption_report")
    if not source_code.strip() or not isinstance(absorption_report, dict):
        return mission
    if isinstance(metadata.get("depabs_execution"), dict):
        return mission
    execution = await execute_absorption(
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
    await _pkg().record_audit_event(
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
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    if updated is not None and absorption_count > 0:
        try:
            updated = await _ensure_verified_build_artifact(
                app=app,
                settings=settings,
                mission=updated,
            )
        except Exception as exc:
            LOGGER.warning("failed to package DEPABS artifact for %s: %s", mission.mission_id, exc)
    return updated or mission

async def _persist_runtime_qc_skip(
    *,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    reason: str,
) -> tuple[Any, bool, dict[str, Any]]:
    runtime_qc_report = {
        "schema_version": "runtime_qc.v1",
        "skipped": True,
        "reason": reason,
        "verdict": "SKIPPED",
        "execution_type": "not_run",
        "deployment_safe": None,
        "source": "settings",
    }
    metadata["runtime_qc_report"] = runtime_qc_report
    skip_event_exists = _chain_event_exists(metadata, "MISSION_RUNTIME_QC_SKIPPED")
    if not skip_event_exists:
        append_chain_event(
            metadata,
            event_type="MISSION_RUNTIME_QC_SKIPPED",
            agent_id="AGENT-41-RQCA",
            details={
                "reason": reason,
                "execution_type": runtime_qc_report["execution_type"],
                "source": runtime_qc_report["source"],
            },
        )
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    if not skip_event_exists:
        try:
            await asyncio.to_thread(
                _pkg().storage.insert_mission_event,
                settings,
                mission.mission_id,
                mission.state,
                mission.state,
                "MISSION_RUNTIME_QC_SKIPPED",
            )
        except Exception as exc:
            LOGGER.warning("failed to persist runtime QC skip event for %s: %s", mission.mission_id, exc)
    # Enforcement requires a QC result. Agent-off is not a result; other skips
    # stay advisory so an unknown language cannot strand a mission.
    ready = not (
        _setting_bool(settings, "rqca_enforcement_enabled", False)
        and reason == "RQCA disabled"
    )
    return updated or mission, ready, runtime_qc_report

def _requalify_runtime_qc(metadata: dict[str, Any], stale: dict[str, Any]) -> None:
    """Discard QC evidence produced by an older harness so it is rebuilt.

    The stale verdict is not erased from history: it is recorded on the chain
    with the harness that produced it, and the manifest (whose run command and
    derived arguments came from the old harness) and any flattened tests are
    dropped so the pipeline regenerates them before QC runs again.
    """
    assessment = stale.get("qc_assessment") if isinstance(stale.get("qc_assessment"), dict) else {}
    flattened = _tests_were_flattened(metadata.get("integration_tests"))
    append_chain_event(
        metadata,
        event_type="MISSION_RUNTIME_QC_REQUALIFIED",
        agent_id="AGENT-41-RQCA",
        details={
            "previous_verdict": assessment.get("qc_verdict") or stale.get("verdict"),
            "previous_harness_version": _report_harness_version(stale),
            "harness_version": RQCA_HARNESS_VERSION,
            "previous_completed_at": stale.get("completed_at"),
            "tests_regenerated": flattened,
        },
    )
    metadata.pop("runtime_qc_report", None)
    metadata.pop("testdata_manifest", None)
    if flattened:
        metadata.pop("integration_tests", None)


def _baseline_policy(metadata: dict[str, Any]) -> str:
    feature = metadata.get("feature_contract") if isinstance(metadata.get("feature_contract"), dict) else {}
    charter = metadata.get("mission_charter") if isinstance(metadata.get("mission_charter"), dict) else {}
    return str(
        feature.get("baseline_policy")
        or charter.get("baseline_policy")
        or metadata.get("baseline_policy")
        or ""
    ).strip().lower()


def _preservation_blocks(report: Any) -> bool:
    return isinstance(report, dict) and str(report.get("verdict") or "").upper() in {
        "REGRESSED", "UNVERIFIABLE",
    }


async def _evaluate_workspace_preservation(
    *,
    metadata: dict[str, Any],
    settings: Any,
    enforcement_enabled: bool,
) -> dict[str, Any] | None:
    """Evaluate preservation for workspaces with existing behavior to preserve."""
    baseline_policy = _baseline_policy(metadata)
    if baseline_policy == "greenfield":
        return None

    from ..baseline_verification import (
        capture_workspace_baseline,
        evaluate_preservation_gate,
        generate_characterisation_tests,
        load_workspace_baseline,
    )
    from ..workspace import workspace_from_mission_metadata

    ws = await asyncio.to_thread(workspace_from_mission_metadata, metadata, settings=settings)
    if ws is None:
        return None

    feature = metadata.get("feature_contract")
    if not isinstance(feature, dict):
        feature = {}
    allowed_list = feature.get("behaviour_change_allowed") or metadata.get("behaviour_change_allowed")
    deps_info = metadata.get("dependency_provisioning")
    deps_dir = deps_info.get("dep_cache_dir") if isinstance(deps_info, dict) else None
    docker_bin = str(getattr(settings, "docker_bin", "docker") or "docker")

    baseline = metadata.get("baseline")
    if not isinstance(baseline, dict):
        baseline = await asyncio.to_thread(load_workspace_baseline, ws)

    explicitly_requested = bool(baseline_policy) or bool(metadata.get("baseline_verification_required"))
    if baseline is None:
        if not explicitly_requested:
            return None
        baseline = await capture_workspace_baseline(
            ws,
            aim=metadata.get("application_intelligence_map")
            if isinstance(metadata.get("application_intelligence_map"), dict)
            else None,
            deps_dir=deps_dir,
            docker_bin=docker_bin,
        )
        metadata["baseline"] = baseline

    if (
        baseline_policy == "characterise_then_preserve"
        and str(baseline.get("characterisation_status") or "") != "committed"
    ):
        baseline = await generate_characterisation_tests(
            ws,
            baseline=baseline,
            language=str(baseline.get("language") or "python"),
            deps_dir=deps_dir,
            docker_bin=docker_bin,
        )
        metadata["baseline"] = baseline

    report = await evaluate_preservation_gate(
        ws,
        baseline=baseline,
        baseline_policy=baseline_policy or "must_pass_existing_tests",
        behaviour_change_allowed=allowed_list if isinstance(allowed_list, list) else None,
        deps_dir=deps_dir,
        docker_bin=docker_bin,
        enforcement_enabled=enforcement_enabled,
    )
    metadata["preservation_report"] = report
    return report


def _has_unconsumed_operator_decision(metadata: dict[str, Any]) -> bool:
    decisions = metadata.get("qc_operator_decisions")
    if not isinstance(decisions, list):
        return False
    return any(isinstance(d, dict) and not d.get("consumed") for d in decisions)


def _mark_operator_decisions_consumed(metadata: dict[str, Any]) -> None:
    decisions = metadata.get("qc_operator_decisions")
    if not isinstance(decisions, list):
        return
    for item in decisions:
        if isinstance(item, dict):
            item["consumed"] = True


async def _retry_with_corrected_tests(
    *,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: Any,
    manifest: dict[str, Any],
    execution: dict[str, Any],
    target_language: str,
    settings: Any,
) -> dict[str, Any]:
    """When generated tests fail, ask whether the tests or the artifact are wrong.

    Self-repair can only change the artifact, so a wrong test used to consume
    every repair attempt and still fail the mission (Dungeon Chomp reruns 3-6).
    A triage that blames ``test`` or ``both`` gets the Tester one corrected
    attempt before/between code repairs; otherwise nothing changes.
    Runs at most once per mission.
    """
    tests = metadata.get("integration_tests")
    if (
        execution.get("verdict") != "FAIL"
        or execution.get("verified_scope_detail") != "tests"
        or metadata.get("runtime_qc_triage")
        or not isinstance(generated_output, dict)
        or not isinstance(tests, dict)
        or tests.get("source") != "llm"
    ):
        return execution
    failure = (
        f"{execution.get('stderr_preview') or ''}\n{execution.get('stdout_preview') or ''}"
    ).strip()
    triage = await triage_test_failure(
        mission_id=mission.mission_id,
        language=target_language,
        test_code=str(tests.get("test_code") or ""),
        failure_output=failure,
        generated_code=str(generated_output.get("generated_code") or ""),
        filename=str(generated_output.get("filename") or ""),
    )
    metadata["runtime_qc_triage"] = triage
    append_chain_event(
        metadata,
        event_type="MISSION_RUNTIME_QC_TRIAGED",
        agent_id="AGENT-10-TESTER",
        details={"fault": triage.get("fault"), "reason": triage.get("reason")},
    )
    fault = str(triage.get("fault") or "").strip().lower()
    if fault not in {"test", "both"}:
        return execution
    corrected = await generate_integration_tests(
        mission_id=mission.mission_id,
        mission_context=_mission_context(mission, metadata),
        generated_output=generated_output,
        mission_contract=metadata.get("mission_contract")
        if isinstance(metadata.get("mission_contract"), dict)
        else {},
        previous_attempt={
            "test_code": tests.get("test_code"),
            "failure": failure,
            "reason": triage.get("reason"),
            "fault_mode": fault,
        },
    )
    if corrected.get("source") != "llm" or not str(corrected.get("test_code") or "").strip():
        return execution
    metadata["integration_tests_superseded"] = tests
    metadata["integration_tests"] = corrected
    append_chain_event(
        metadata,
        event_type="MISSION_INTEGRATION_TESTS_GENERATED",
        agent_id="AGENT-10-TESTER",
        details={
            "test_filename": corrected.get("test_filename"),
            "test_case_count": len(corrected.get("test_cases") or []),
            "framework": corrected.get("framework"),
            "source": corrected.get("source"),
            "when": f"after_triage_blamed_{fault}",
        },
    )
    return await run_runtime_qc(
        mission_id=mission.mission_id,
        generated_output=generated_output,
        testdata_manifest=manifest,
        integration_tests=corrected,
        language=target_language,
        settings=settings,
    )


async def _attach_repair_playbooks(
    codegen_ctx: dict[str, Any],
    *,
    metadata: dict[str, Any],
    target_lang: str,
    error_text: str,
    specialist_agent_id: str | None = None,
) -> None:
    """Attach up to 2 snapshot-pinned repair playbooks without replacing build context."""
    import re

    from ..knowledge_pack_planning import assemble_planning_knowledge_context

    query = f"repair triage {target_lang} {str(error_text or '')[:300]}".strip()
    if not query:
        return
    snap = metadata.get("knowledge_snapshot")
    snap_id = (
        str(snap.get("snapshot_id") or "").strip() or None
        if isinstance(snap, dict)
        else None
    )
    match = re.search(r"AGENT-(\d+)", str(specialist_agent_id or ""), re.IGNORECASE)
    short_agent = match.group(1) if match else "41"
    try:
        ctx = await asyncio.to_thread(
            assemble_planning_knowledge_context,
            query=query,
            provider="gemini",
            model="gemini-4-neon",
            tier="planning",
            operator_cap_tokens=6_000,
            scope=str(metadata.get("knowledge_scope") or "organization"),
            owner=str(metadata.get("knowledge_owner") or "default"),
            language=str(target_lang or "general"),
            agent_id=short_agent,
            snapshot_id=snap_id,
            top_k=2,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("attach_repair_playbooks skipped: %s", exc)
        return
    block = str(ctx.get("prompt_block") or "").strip()
    if not block:
        return
    existing = str(codegen_ctx.get("knowledge_pack_block") or "").strip()
    codegen_ctx["knowledge_pack_block"] = f"{existing}\n\n{block}" if existing else block
    repair_ids = [
        str(s["id"])
        for s in (ctx.get("selected") or [])
        if isinstance(s, dict) and s.get("id")
    ]
    if repair_ids:
        prev = list(metadata.get("knowledge_repair_playbooks") or [])
        metadata["knowledge_repair_playbooks"] = sorted(set(prev + repair_ids))


def _evaluate_runtime_qc_gate(
    *,
    enforcement_enabled: bool,
    qc_verdict: str | None,
    preservation_report: dict[str, Any] | None,
    spend_state: str | None,
    spend_cap_hit: bool = False,
) -> tuple[bool, bool, bool]:
    """Pure runtime-QC + spend gate shared by cached and fresh evaluation paths."""
    qc_or_pres_blocked = bool(
        enforcement_enabled
        and (
            str(qc_verdict or "").strip().upper() == "FAIL"
            or _preservation_blocks(preservation_report)
        )
    )
    spend_paused = bool(spend_cap_hit or str(spend_state or "").strip().lower() == "pause")
    ready = not (qc_or_pres_blocked or spend_paused)
    return ready, qc_or_pres_blocked, spend_paused


def _resolve_effective_spend_cap_usd(
    metadata: dict[str, Any],
    feature: dict[str, Any],
    estimate: dict[str, Any],
    saved_spend: Any,
) -> float | None:
    """Resolve effective spend cap, giving caller-supplied caps precedence over server quote."""
    for raw in (
        metadata.get("spend_cap_usd"),
        metadata.get("max_spend_usd"),
        feature.get("spend_cap_usd"),
    ):
        if raw is None or isinstance(raw, bool):
            continue
        try:
            parsed = float(raw)
        except (TypeError, ValueError):
            continue
        if parsed > 0:
            return parsed
    cap_usd = estimate.get("cap_usd")
    if cap_usd is None and isinstance(saved_spend, dict):
        cap_usd = saved_spend.get("cap_usd")
    if cap_usd is None or isinstance(cap_usd, bool):
        return None
    try:
        return float(cap_usd)
    except (TypeError, ValueError):
        return None


def _resolve_spend_policy(metadata: dict[str, Any], feature: dict[str, Any]) -> str:
    """Resolve spend-cap policy, honoring caller metadata['on_spend_cap'] first."""
    from ..sow_store import SPEND_POLICIES, spend_policy_from_contract

    raw = str(metadata.get("on_spend_cap") or "").strip().lower()
    if raw in SPEND_POLICIES:
        return raw
    return spend_policy_from_contract(feature)


async def _refresh_spend_cap_state(
    *,
    settings: Any,
    mission_id: str,
    metadata: dict[str, Any],
) -> tuple[str, bool]:
    """Evaluate mission spend cap against the live cost ledger (fail closed on strict policy)."""
    from ..llm_cost_ledger import get_mission_token_usage, register_mission_spend_policy
    from ..sow_store import check_mission_spend_cap

    feature = metadata.get("feature_contract") if isinstance(metadata.get("feature_contract"), dict) else {}
    estimate = feature.get("cost_estimate") if isinstance(feature.get("cost_estimate"), dict) else {}
    saved_spend = metadata.get("spend_cap")
    cap_usd = _resolve_effective_spend_cap_usd(metadata, feature, estimate, saved_spend)

    operator_override = (
        isinstance(saved_spend, dict) and saved_spend.get("operator_override") is True
    )
    policy = "continue" if operator_override else _resolve_spend_policy(metadata, feature)

    if cap_usd is None:
        if operator_override:
            return "over_cap_continue", False
        if metadata.get("spend_cap_hit") is True or (
            isinstance(saved_spend, dict) and saved_spend.get("state") == "pause"
        ):
            return "pause", False
        return str(saved_spend.get("state") or "ok") if isinstance(saved_spend, dict) else "ok", False

    cap_val = float(cap_usd)
    register_mission_spend_policy(
        mission_id,
        cap_usd=cap_val,
        policy=policy,
        operator_override=operator_override,
    )
    strict_pause = policy == "pause" and not operator_override
    try:
        if "raise_on_error" in inspect.signature(get_mission_token_usage).parameters:
            usage = await get_mission_token_usage(
                settings=settings,
                mission_id=mission_id,
                raise_on_error=strict_pause,
            )
        else:
            usage = await get_mission_token_usage(settings=settings, mission_id=mission_id)
        actual = usage.get("estimated_cost_usd") if isinstance(usage, dict) else None
        spend_state = check_mission_spend_cap(
            actual_usd=float(actual) if actual is not None else None,
            cap_usd=cap_val,
            policy=policy,
            strict=strict_pause,
        )
        new_spend = {
            "state": spend_state,
            "policy": policy,
            "operator_override": operator_override,
            "quoted_usd": estimate.get("likely_usd"),
            "actual_usd": actual,
            "cap_usd": cap_usd,
        }
    except Exception as exc:
        LOGGER.warning("spend-cap check failed for %s: %s", mission_id, exc)
        if not strict_pause:
            existing_state = (
                str(saved_spend.get("state") or "over_cap_continue")
                if isinstance(saved_spend, dict)
                else "over_cap_continue"
            )
            return existing_state, False
        spend_state = "pause"
        new_spend = {
            **(dict(saved_spend) if isinstance(saved_spend, dict) else {}),
            "state": spend_state,
            "policy": policy,
            "operator_override": operator_override,
            "quoted_usd": estimate.get("likely_usd"),
            "cap_usd": cap_usd,
            "ledger_error": type(exc).__name__,
        }

    changed = (new_spend != saved_spend) or (
        bool(metadata.get("spend_cap_hit")) != (spend_state == "pause")
    )
    metadata["spend_cap"] = new_spend
    metadata["spend_cap_hit"] = spend_state == "pause"
    return spend_state, changed


async def _ensure_workspace_dependencies_provisioned(
    *,
    metadata: dict[str, Any],
    generated_output: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
    mission_id: str,
    target_language: str,
    settings: Any,
) -> dict[str, Any] | None:
    """Ensure ``metadata['dependency_provisioning']`` is populated before QC/preservation."""
    existing = metadata.get("dependency_provisioning")
    prov_manifest: dict[str, Any] | None = (
        dict(existing)
        if isinstance(existing, dict) and str(existing.get("dep_cache_dir") or "").strip()
        else None
    )
    if prov_manifest is None:
        from ..dependency_provisioner import request_workspace_provisioning
        from ..workspace import workspace_from_mission_metadata

        ws = await asyncio.to_thread(workspace_from_mission_metadata, metadata, settings=settings)
        if ws is None:
            return None
        declared_deps = (
            generated_output.get("dependencies")
            if isinstance(generated_output, dict) and isinstance(generated_output.get("dependencies"), list)
            else []
        )
        prov_manifest = await request_workspace_provisioning(
            ws.workspace_dir,
            mission_id=mission_id,
            workspace_id=ws.workspace_id,
            language=target_language,
            data_classification=str(metadata.get("data_classification") or "TIER_1_INTERNAL"),
            declared_dependencies=[str(d) for d in declared_deps if str(d or "").strip()],
            execute_fetch=True,
            settings=settings,
        )

    if isinstance(prov_manifest, dict):
        metadata["dependency_provisioning"] = prov_manifest
        metadata["provisioning_manifest"] = prov_manifest
        if isinstance(manifest, dict):
            manifest["provisioning_manifest"] = prov_manifest
        if isinstance(generated_output, dict):
            generated_output["provisioning_manifest"] = prov_manifest
        return prov_manifest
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
                # Older desktop builds attached an inapplicable baseline to greenfield runs.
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
            # Cached runtime QC must never bypass a blocked security/visual/validation gate.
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
    # Runtime QC used to be gated purely on the testdata agent, which meant it
    # never ran: TESTDATA_AGENT_ENABLED is off by default, so this returned
    # SKIPPED before RQCA_AGENT_ENABLED was ever consulted and no mission has
    # reached the sandbox. The 19-language matrix was proven by calling
    # run_runtime_qc directly, which bypasses this line.
    #
    # RQCA no longer depends on that agent for the ordinary case: rqca_agent's
    # _LANGUAGE_RUNTIMES supplies a base image and run command for every
    # supported language. The testdata agent adds dependencies and fixtures for
    # richer scenarios. So skip only when BOTH are unavailable -- no manifest
    # generator and no known runtime for this language.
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

    _fc = metadata.get("feature_contract") if isinstance(metadata.get("feature_contract"), dict) else {}
    _est = _fc.get("cost_estimate") if isinstance(_fc.get("cost_estimate"), dict) else {}
    _saved = metadata.get("spend_cap")
    _cap = _resolve_effective_spend_cap_usd(metadata, _fc, _est, _saved)
    if _cap is not None:
        _override = isinstance(_saved, dict) and _saved.get("operator_override") is True
        register_mission_spend_policy(
            mission.mission_id,
            cap_usd=float(_cap),
            policy="continue" if _override else _resolve_spend_policy(metadata, _fc),
            operator_override=_override,
        )

    if not bool(getattr(settings, "rqca_agent_enabled", False)):
        # Still record a testdata manifest when the testdata agent is on, so
        # skip reports stay inspectable. Tests are not generated unless QC runs.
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
        from ..file_tree import parse_file_tree
        from ..llm_delegation.config import current_phase_category
        from ..rqca_repair import (
            build_qc_research_dossier,
            build_surgical_repair_context,
            execution_error_count,
            is_duplicate_error_signature,
            merge_repaired_files,
        )

        metadata["runtime_qc_repair_attempted"] = True
        specialist_agent_id = _validate_agent_id(
            metadata.get("assigned_specialist_agent_id"),
            fallback=resolve_specialist_agent_id(target_language),
        )
        max_attempts_raw = metadata.get("runtime_qc_max_attempts_override") or getattr(
            settings, "runtime_qc_max_repair_attempts", 4
        )
        max_attempts = max(1, int(max_attempts_raw or 4))
        previous_errors: list[str] = []
        repair_attempts_run = 0
        repair_stop_reason = ""
        latest_research: dict[str, Any] | None = None
        operator_decisions = (
            metadata.get("qc_operator_decisions")
            if isinstance(metadata.get("qc_operator_decisions"), list)
            else []
        )
        has_fresh_decision = _has_unconsumed_operator_decision(metadata)
        persisted_sigs = [
            str(s) for s in (metadata.get("runtime_qc_seen_signatures") or []) if str(s).strip()
        ]
        seen_signatures: list[str] = [] if has_fresh_decision else list(persisted_sigs)

        _, initial_sig = is_duplicate_error_signature(
            str(execution.get("stderr_preview") or ""),
            str(execution.get("stdout_preview") or ""),
            seen_signatures,
            exit_code=execution.get("exit_code"),
        )
        seen_signatures.append(initial_sig)
        original_generated_output = copy.deepcopy(generated_output)
        original_execution = copy.deepcopy(execution)
        initial_error_count = execution_error_count(original_execution)
        initial_file_count = len(
            parse_file_tree(str(original_generated_output.get("generated_code") or ""))
        )
        best_error_count = initial_error_count
        best_generated_output: dict[str, Any] | None = None
        best_execution: dict[str, Any] | None = None
        research_fn = getattr(_pkg(), "research_qc_blocker", None) or research_qc_blocker

        for attempt in range(1, max_attempts + 1):
            current_code = str(generated_output.get("generated_code") or "")
            dossier = build_qc_research_dossier(
                execution=execution,
                generated_code=current_code,
                triage=metadata.get("runtime_qc_triage")
                if isinstance(metadata.get("runtime_qc_triage"), dict)
                else None,
                preservation_report=preservation_report
                if isinstance(preservation_report, dict)
                else None,
                previous_errors=previous_errors,
                operator_decisions=operator_decisions,
            )
            try:
                _diag_tok = current_phase_category.set("qc_diagnose")
                try:
                    latest_research = await research_fn(
                        mission_id=mission.mission_id,
                        language=target_language,
                        dossier=dossier,
                        feature_contract=metadata.get("feature_contract")
                        if isinstance(metadata.get("feature_contract"), dict)
                        else None,
                        mission_contract=metadata.get("mission_contract")
                        if isinstance(metadata.get("mission_contract"), dict)
                        else None,
                        attempt=attempt,
                        max_attempts=max_attempts,
                        operator_decisions=operator_decisions,
                    )
                finally:
                    current_phase_category.reset(_diag_tok)
            except Exception as exc:
                LOGGER.warning(
                    "runtime QC blocker research failed for %s: %s",
                    mission.mission_id,
                    exc,
                )
                latest_research = None
            if isinstance(latest_research, dict):
                metadata["runtime_qc_research"] = latest_research
                append_chain_event(
                    metadata,
                    event_type="MISSION_QC_BLOCKER_RESEARCHED",
                    agent_id="AGENT-41-RQCA",
                    details={
                        "attempt": attempt,
                        "needs_user_input": bool(latest_research.get("needs_user_input")),
                        "blocker_category": latest_research.get("blocker_category"),
                        "root_causes": (latest_research.get("root_causes") or [])[:4],
                    },
                )
                if latest_research.get("needs_user_input") is True and not has_fresh_decision:
                    repair_stop_reason = "needs_user_input"
                    break

            repair_context = build_surgical_repair_context(
                execution=execution,
                generated_code=current_code,
                attempt=attempt,
                max_attempts=max_attempts,
                previous_errors=previous_errors,
                research_diagnosis=latest_research,
                operator_decisions=operator_decisions,
            )
            previous_errors.append(str(execution.get("stderr_preview") or "")[:300])
            try:
                _repair_ctx_payload: dict[str, Any] = {
                    **_mission_context(mission, metadata),
                    "feature_contract": metadata.get("feature_contract"),
                    "specialist_plan": metadata.get("specialist_plan"),
                    "runtime_qc_repair_context": repair_context,
                }
                for _stable_key in (
                    "standards_dossier",
                    "security_architecture_spec",
                    "visual_design_brief",
                    "audio_design_brief",
                    "specialty_briefs",
                ):
                    if isinstance(metadata.get(_stable_key), dict):
                        _repair_ctx_payload[_stable_key] = metadata[_stable_key]
                await _attach_repair_playbooks(
                    _repair_ctx_payload,
                    metadata=metadata,
                    target_lang=target_language,
                    error_text=str(execution.get("stderr_preview") or repair_context or ""),
                    specialist_agent_id=specialist_agent_id,
                )
                _rep_tok = current_phase_category.set("qc_repair")
                try:
                    repaired_output = await _pkg().generate_code_from_contract(
                        mission_context=_repair_ctx_payload,
                        specialist_agent_id=specialist_agent_id,
                        mission_contract=metadata.get("mission_contract")
                        if isinstance(metadata.get("mission_contract"), dict)
                        else {},
                        logicnodes=[],
                        target_language=target_language,
                    )
                finally:
                    current_phase_category.reset(_rep_tok)
            except Exception as exc:
                LOGGER.warning(
                    "runtime QC self-repair attempt %d failed for %s: %s",
                    attempt,
                    mission.mission_id,
                    exc,
                )
                repaired_output = None

            if not (
                isinstance(repaired_output, dict)
                and str(repaired_output.get("generated_code") or "").strip()
                and repaired_output.get("source") == "llm"
            ):
                repair_stop_reason = "llm_unavailable"
                break

            repair_attempts_run = attempt
            _failing_files = repair_context.get("failing_files") or []
            _fallback_target = (
                str(_failing_files[0]).strip()
                if len(_failing_files) == 1
                else (str(repaired_output.get("filename") or "").strip() or None)
            )
            merged_code = merge_repaired_files(
                current_code,
                str(repaired_output.get("generated_code") or ""),
                original_files=(
                    original_generated_output.get("files")
                    if isinstance(original_generated_output.get("files"), list)
                    else None
                ),
                fallback_target_path=_fallback_target,
            )
            parsed_tree = parse_file_tree(merged_code)
            preserved_filename = str(
                original_generated_output.get("filename") or ""
            ).strip()
            if not preserved_filename:
                for item in parsed_tree:
                    candidate = str(item.get("path") or "").strip()
                    if candidate and not candidate.lower().endswith((".html", ".htm")):
                        preserved_filename = candidate
                        break
            repair_reply = dict(repaired_output)
            repaired_output = dict(original_generated_output)
            for field in (
                "source",
                "model_provider",
                "model",
                "llm_route",
                "generated_at",
                "encoding_trace",
            ):
                if repair_reply.get(field) is not None:
                    repaired_output[field] = repair_reply[field]
            for field in ("dependencies", "usage_example", "provisioning_manifest"):
                if repair_reply.get(field):
                    repaired_output[field] = repair_reply[field]
            if preserved_filename:
                repaired_output["filename"] = preserved_filename
            elif repair_reply.get("filename"):
                repaired_output["filename"] = repair_reply["filename"]
            repaired_output["generated_code"] = merged_code
            repaired_output["code"] = merged_code
            repaired_output["code_length_chars"] = len(merged_code)
            if parsed_tree:
                repaired_output["files"] = [
                    {"path": item["path"], "content": item["content"]}
                    for item in parsed_tree
                ]
                repaired_output["file_count"] = len(parsed_tree)
            generated_output = repaired_output
            metadata["generated_output"] = repaired_output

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
            if (
                execution.get("verdict") == "FAIL"
                and execution.get("verified_scope_detail") == "tests"
                and not metadata.get("runtime_qc_triage")
            ):
                execution = await _retry_with_corrected_tests(
                    mission=mission,
                    metadata=metadata,
                    generated_output=generated_output,
                    manifest=manifest,
                    execution=execution,
                    target_language=target_language,
                    settings=settings,
                )
            if (
                execution.get("verdict") == "PASS"
                and isinstance(preservation_report, dict)
                and preservation_report.get("verdict") == "REGRESSED"
            ):
                from ..workspace import sync_generated_output_to_workspace

                await asyncio.to_thread(
                    sync_generated_output_to_workspace,
                    mission.mission_id,
                    metadata,
                    generated_output,
                    commit_message=f"mission {mission.mission_id}: rqca repair attempt {attempt}",
                    settings=settings,
                )
                preservation_report = await _evaluate_workspace_preservation(
                    metadata=metadata,
                    settings=settings,
                    enforcement_enabled=enforcement_enabled,
                )
                if (
                    isinstance(preservation_report, dict)
                    and preservation_report.get("verdict") == "REGRESSED"
                ):
                    execution = {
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
            if execution.get("verdict") == "PASS":
                repair_stop_reason = "passed"
                break
            if execution.get("verdict") != "FAIL":
                repair_stop_reason = str(execution.get("verdict") or "non_fail").lower()
                break

            attempt_error_count = execution_error_count(execution)
            if (
                parsed_tree
                and len(parsed_tree) >= initial_file_count
                and attempt_error_count < best_error_count
            ):
                best_error_count = attempt_error_count
                best_generated_output = copy.deepcopy(generated_output)
                best_execution = copy.deepcopy(execution)

            is_dup, next_sig = is_duplicate_error_signature(
                str(execution.get("stderr_preview") or ""),
                str(execution.get("stdout_preview") or ""),
                seen_signatures,
                exit_code=execution.get("exit_code"),
            )
            seen_signatures.append(next_sig)
            if is_dup:
                repair_stop_reason = "duplicate_error_signature"
                break

        repair_rolled_back = False
        repair_partial_progress = False
        repair_error_count_after = initial_error_count
        if execution.get("verdict") != "PASS":
            if best_generated_output is not None and best_error_count < initial_error_count:
                # Retain monotonic error-reducing repairs so subsequent resumes build
                # on progress instead of restarting from the original unpatched code.
                generated_output = best_generated_output
                metadata["generated_output"] = generated_output
                execution = best_execution or execution
                repair_rolled_back = False
                repair_partial_progress = True
                repair_error_count_after = best_error_count
                metadata.pop("equivalence_report", None)
                metadata.pop("security_compliance_report", None)
                from ..workspace import sync_generated_output_to_workspace

                await asyncio.to_thread(
                    sync_generated_output_to_workspace,
                    mission.mission_id,
                    metadata,
                    generated_output,
                    commit_message=(
                        f"mission {mission.mission_id}: rqca partial repair "
                        f"({initial_error_count}->{best_error_count} errors)"
                    ),
                    settings=settings,
                )
                if callable(getattr(_pkg().storage, "upsert_build_artifact", None)):
                    try:
                        mission_for_export = await asyncio.to_thread(
                            _pkg().storage.update_mission_metadata,
                            settings,
                            mission.mission_id,
                            metadata,
                        ) or mission
                        mission_for_export.metadata = metadata
                        refreshed_mission = await _ensure_verified_build_artifact(
                            app=app,
                            settings=settings,
                            mission=mission_for_export,
                        )
                        if isinstance(getattr(refreshed_mission, "metadata", None), dict):
                            metadata = with_chain_defaults(
                                refreshed_mission.metadata, mission.requested_target_language
                            )
                    except Exception as exc:
                        LOGGER.warning(
                            "failed to re-export partially repaired artifact for %s: %s",
                            mission.mission_id,
                            exc,
                        )
            else:
                generated_output = copy.deepcopy(original_generated_output)
                metadata["generated_output"] = generated_output
                execution = copy.deepcopy(original_execution)
                repair_rolled_back = repair_attempts_run > 0
        elif repair_attempts_run > 0:
            repair_error_count_after = 0
            _mark_operator_decisions_consumed(metadata)
            metadata.pop("runtime_qc_max_attempts_override", None)
            existing_resolution = metadata.get("qc_blocker_resolution")
            if isinstance(existing_resolution, dict):
                metadata["qc_blocker_resolution"] = {
                    **existing_resolution,
                    "status": "resolved",
                    "awaiting_user_decision": False,
                    "resolved_at": datetime.now(UTC).isoformat(),
                }
            # Invalidate pre-repair equivalence / compliance digests so lifecycle refreshes them.
            metadata.pop("equivalence_report", None)
            metadata.pop("security_compliance_report", None)

            from ..workspace import sync_generated_output_to_workspace

            await asyncio.to_thread(
                sync_generated_output_to_workspace,
                mission.mission_id,
                metadata,
                generated_output,
                commit_message=f"mission {mission.mission_id}: rqca surgical repair",
                settings=settings,
            )
            if callable(getattr(_pkg().storage, "upsert_build_artifact", None)):
                try:
                    mission_for_export = await asyncio.to_thread(
                        _pkg().storage.update_mission_metadata,
                        settings,
                        mission.mission_id,
                        metadata,
                    ) or mission
                    mission_for_export.metadata = metadata
                    refreshed_mission = await _ensure_verified_build_artifact(
                        app=app,
                        settings=settings,
                        mission=mission_for_export,
                    )
                    if isinstance(getattr(refreshed_mission, "metadata", None), dict):
                        metadata = with_chain_defaults(
                            refreshed_mission.metadata, mission.requested_target_language
                        )
                except Exception as exc:
                    LOGGER.warning(
                        "failed to re-export repaired artifact for %s: %s",
                        mission.mission_id,
                        exc,
                    )
            preservation_report = await _evaluate_workspace_preservation(
                metadata=metadata,
                settings=settings,
                enforcement_enabled=enforcement_enabled,
            )

        metadata["runtime_qc_seen_signatures"] = list(
            dict.fromkeys([*persisted_sigs, *seen_signatures])
        )[-20:]
        metadata["runtime_qc_repair_attempts"] = repair_attempts_run
        if repair_attempts_run > 0:
            execution = {
                **execution,
                "repair_attempted": True,
                "repair_attempts": repair_attempts_run,
                "repair_succeeded": execution.get("verdict") == "PASS",
                "repair_rolled_back": repair_rolled_back,
                "repair_partial_progress": repair_partial_progress,
                "repair_error_count_before": initial_error_count,
                "repair_error_count_after": repair_error_count_after,
                "repair_stop_reason": repair_stop_reason or "max_attempts_reached",
            }
            append_chain_event(
                metadata,
                event_type="MISSION_RUNTIME_QC_REPAIRED",
                agent_id=specialist_agent_id,
                details={
                    "repair_succeeded": execution.get("verdict") == "PASS",
                    "repair_rolled_back": repair_rolled_back,
                    "repair_attempts": repair_attempts_run,
                    "repair_stop_reason": execution.get("repair_stop_reason"),
                    "execution_verdict": execution.get("verdict"),
                },
            )
        else:
            execution = {
                **execution,
                "repair_attempted": True,
                "repair_attempts": 0,
                "repair_succeeded": False,
                "repair_stop_reason": repair_stop_reason or "llm_unavailable",
            }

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
        enforcement_enabled
        and _preservation_blocks(preservation_report)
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
        from ..rqca_repair import build_qc_research_dossier

        feature = metadata.get("feature_contract") if isinstance(metadata.get("feature_contract"), dict) else {}
        escalation_fn = getattr(_pkg(), "build_pm_qc_escalation", None) or build_pm_qc_escalation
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
            from ..llm_delegation.config import current_phase_category

            _esc_tok = current_phase_category.set("qc_escalation")
            try:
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
                current_phase_category.reset(_esc_tok)
        except Exception as exc:
            LOGGER.warning("PM QC escalation generation failed for %s: %s", mission.mission_id, exc)
            escalation = None
        if isinstance(escalation, dict):
            metadata["qc_blocker_resolution"] = escalation
            _mark_operator_decisions_consumed(metadata)
            updated = await asyncio.to_thread(
                _pkg().storage.update_mission_metadata,
                settings,
                mission.mission_id,
                metadata,
            ) or updated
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

    _vis_qc_report = metadata.get("visual_qc_report") if isinstance(metadata.get("visual_qc_report"), dict) else None
    if isinstance(_vis_qc_report, dict) and _vis_qc_report.get("capture_mode") == "chromium_live":
        _vis_metrics = _vis_qc_report.get("metrics") if isinstance(_vis_qc_report.get("metrics"), dict) else {}
        metadata["error_sweep_report"] = {
            "schema_version": "error_sweep_report.v1",
            "agent_id": "AGENT-41-RQCA",
            "verdict": str(_vis_metrics.get("errorSweepVerdict") or "PASS").upper(),
            "pageErrors": list(_vis_metrics.get("pageErrors") or [])[:10],
            "consoleErrors": list(_vis_metrics.get("consoleErrors") or [])[:10],
            "deadClicks": list(_vis_metrics.get("deadClicks") or [])[:6],
            "failedRequests": list(_vis_metrics.get("failedRequests") or [])[:10],
            "interactionSweep": list(_vis_metrics.get("interactionSweep") or [])[:6],
            "journeyChanged": bool(_vis_metrics.get("journeyChanged")),
        }

    try:
        from ..entrypoint_sweep import run_non_ui_entrypoint_sweep
        from ..visual_qc import _find_browser_page_in_output

        if (
            execution.get("verdict") == "PASS"
            and isinstance(generated_output, dict)
            and _find_browser_page_in_output(generated_output) is None
            and _setting_bool(settings, "entrypoint_sweep_enabled", True)
        ):
            _entry_sweep = await run_non_ui_entrypoint_sweep(
                mission_id=mission.mission_id,
                generated_output=generated_output,
                language=target_language,
                settings=settings,
            )
            if isinstance(_entry_sweep, dict) and str(_entry_sweep.get("verdict") or "").upper() != "SKIPPED":
                metadata["entrypoint_sweep_report"] = _entry_sweep
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("non-UI entrypoint sweep failed for %s: %s", mission.mission_id, exc)

    try:
        from ..file_tree import parse_file_tree
        from ..gap_analysis import run_post_build_gap_analysis
        from ..llm_delegation.config import current_phase_category
        from ..rqca_repair import merge_repaired_files

        _gap_report = run_post_build_gap_analysis(
            mission_id=mission.mission_id,
            generated_output=generated_output if isinstance(generated_output, dict) else None,
            feature_contract=(
                metadata.get("feature_contract")
                if isinstance(metadata.get("feature_contract"), dict)
                else None
            ),
            mission_contract=(
                metadata.get("mission_contract")
                if isinstance(metadata.get("mission_contract"), dict)
                else None
            ),
            runtime_qc_report=execution if isinstance(execution, dict) else None,
            visual_qc_report=_vis_qc_report,
            error_sweep_report=(
                metadata.get("error_sweep_report")
                if isinstance(metadata.get("error_sweep_report"), dict)
                else None
            ),
            entrypoint_sweep_report=(
                metadata.get("entrypoint_sweep_report")
                if isinstance(metadata.get("entrypoint_sweep_report"), dict)
                else None
            ),
        )
        metadata["gap_analysis_report"] = _gap_report

        if (
            not _gap_report.get("passed")
            and not metadata.get("gap_sweep_repair_attempted")
            and isinstance(generated_output, dict)
            and str(generated_output.get("generated_code") or "").strip()
            and execution.get("verdict") == "PASS"
        ):
            metadata["gap_sweep_repair_attempted"] = True
            _gap_orig_output = copy.deepcopy(generated_output)
            _gap_current_code = str(generated_output.get("generated_code") or "")
            _gap_specialist = _validate_agent_id(
                metadata.get("assigned_specialist_agent_id"),
                fallback=resolve_specialist_agent_id(target_language),
            )
            _gap_targets = list(_gap_report.get("repair_target_files") or [])
            _gap_fallback = _gap_targets[0] if len(_gap_targets) == 1 else None
            _gap_tok = current_phase_category.set("gap_sweep_repair")
            try:
                _gap_repaired = await _pkg().generate_code_from_contract(
                    mission_context={
                        **_mission_context(mission, metadata),
                        "feature_contract": metadata.get("feature_contract"),
                        "specialist_plan": metadata.get("specialist_plan"),
                        "gap_sweep_repair_context": {
                            "blocking_gaps": list(_gap_report.get("blocking_gaps") or [])[:12],
                            "repair_target_files": _gap_targets[:12],
                            "error_sweep_report": metadata.get("error_sweep_report"),
                            "entrypoint_sweep_report": metadata.get("entrypoint_sweep_report"),
                        },
                    },
                    specialist_agent_id=_gap_specialist,
                    mission_contract=(
                        metadata.get("mission_contract")
                        if isinstance(metadata.get("mission_contract"), dict)
                        else {}
                    ),
                    logicnodes=[],
                    target_language=target_language,
                )
            except Exception as exc:  # noqa: BLE001
                LOGGER.warning("gap/sweep repair failed for %s: %s", mission.mission_id, exc)
                _gap_repaired = None
            finally:
                current_phase_category.reset(_gap_tok)

            if isinstance(_gap_repaired, dict) and str(_gap_repaired.get("generated_code") or "").strip():
                _gap_merged = merge_repaired_files(
                    _gap_current_code,
                    str(_gap_repaired.get("generated_code") or ""),
                    original_files=(
                        _gap_orig_output.get("files")
                        if isinstance(_gap_orig_output.get("files"), list)
                        else None
                    ),
                    fallback_target_path=_gap_fallback,
                )
                _gap_candidate = dict(_gap_orig_output)
                _gap_candidate["generated_code"] = _gap_merged
                _gap_candidate["code"] = _gap_merged
                _gap_candidate["code_length_chars"] = len(_gap_merged)
                _gap_tree = parse_file_tree(_gap_merged)
                if _gap_tree:
                    _gap_candidate["files"] = [
                        {"path": item["path"], "content": item["content"]}
                        for item in _gap_tree
                    ]
                    _gap_candidate["file_count"] = len(_gap_tree)
                _gap_recheck = await run_runtime_qc(
                    mission_id=mission.mission_id,
                    generated_output=_gap_candidate,
                    testdata_manifest=manifest,
                    integration_tests=(
                        metadata.get("integration_tests")
                        if isinstance(metadata.get("integration_tests"), dict)
                        else None
                    ),
                    language=target_language,
                    settings=settings,
                )
                if _gap_recheck.get("verdict") == "FAIL":
                    generated_output = _gap_orig_output
                    metadata["generated_output"] = _gap_orig_output
                    metadata["gap_sweep_repair_rolled_back"] = True
                else:
                    generated_output = _gap_candidate
                    metadata["generated_output"] = _gap_candidate
                    metadata["gap_sweep_repair_rolled_back"] = False
                    execution = _gap_recheck
                    _gap_report = run_post_build_gap_analysis(
                        mission_id=mission.mission_id,
                        generated_output=_gap_candidate,
                        feature_contract=(
                            metadata.get("feature_contract")
                            if isinstance(metadata.get("feature_contract"), dict)
                            else None
                        ),
                        mission_contract=(
                            metadata.get("mission_contract")
                            if isinstance(metadata.get("mission_contract"), dict)
                            else None
                        ),
                        runtime_qc_report=execution if isinstance(execution, dict) else None,
                        visual_qc_report=_vis_qc_report,
                        error_sweep_report=(
                            metadata.get("error_sweep_report")
                            if isinstance(metadata.get("error_sweep_report"), dict)
                            else None
                        ),
                        entrypoint_sweep_report=(
                            metadata.get("entrypoint_sweep_report")
                            if isinstance(metadata.get("entrypoint_sweep_report"), dict)
                            else None
                        ),
                    )
                    metadata["gap_analysis_report"] = _gap_report
                    append_chain_event(
                        metadata,
                        event_type="MISSION_GAP_SWEEP_REPAIRED",
                        agent_id="AGENT-41-RQCA",
                        details={
                            "verdict_after": _gap_report.get("verdict"),
                            "blocking_after": (_gap_report.get("counts") or {}).get("blocking", 0),
                            "rolled_back": False,
                        },
                    )

        append_chain_event(
            metadata,
            event_type="MISSION_GAP_ANALYSIS_COMPLETED",
            agent_id="AGENT-59-INTEGRATION",
            details={
                "verdict": _gap_report.get("verdict"),
                "blocking_count": (_gap_report.get("counts") or {}).get("blocking", 0),
                "warning_count": (_gap_report.get("counts") or {}).get("warnings", 0),
                "truncation_count": (_gap_report.get("counts") or {}).get("truncation", 0),
                "cross_slice_count": (_gap_report.get("counts") or {}).get("cross_slice_wiring", 0),
            },
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("post-build gap analysis failed for %s: %s", mission.mission_id, exc)

    validation_blocked = False
    _expanded_plan = metadata.get("expanded_role_plan")
    if isinstance(_expanded_plan, dict) and _expanded_plan.get("selected_roles"):
        from ..expanded_roles import run_postbuild_verification_roles

        _post_reports = run_postbuild_verification_roles(
            mission_id=mission.mission_id,
            role_plan=_expanded_plan,
            generated_output=generated_output if isinstance(generated_output, dict) else None,
            metadata=metadata,
        )
        if _post_reports:
            metadata["postbuild_specialty_reports"] = _post_reports
            _val_report = _post_reports.get("AGENT-60-VALIDATOR")
            if isinstance(_val_report, dict):
                metadata["requirement_validation_report"] = _val_report
                _val_verdict = str(_val_report.get("verdict") or "WARN").upper()
                validation_blocked = bool(
                    (_val_report.get("blocking") is True or _val_verdict == "FAIL")
                    and (
                        build_tier == "enterprise_grade"
                        or _setting_bool(settings, "requirement_validation_enforcement_enabled", False)
                    )
                )
                _val_report["blocking"] = validation_blocked
                metadata["requirement_validation_blocked"] = validation_blocked
                _val_event = (
                    "MISSION_REQUIREMENT_VALIDATION_PASSED"
                    if _val_verdict == "PASS"
                    else (
                        "MISSION_REQUIREMENT_VALIDATION_BLOCKED"
                        if _val_verdict == "FAIL"
                        else "MISSION_REQUIREMENT_VALIDATION_WARNED"
                    )
                )
                append_chain_event(
                    metadata,
                    event_type=_val_event,
                    agent_id="AGENT-60-VALIDATOR",
                    details={
                        "verdict": _val_verdict,
                        "verified_count": _val_report.get("verified_count"),
                        "total_requirements": _val_report.get("total_requirements"),
                        "stale_evidence_invalidated": bool(_val_report.get("stale_evidence_invalidated")),
                    },
                )
            try:
                from ..audit_events import record_support_agent_action as _record_post_action

                for _post_aid, _post_doc in sorted(_post_reports.items()):
                    if not isinstance(_post_doc, dict):
                        continue
                    _p_status_raw = str(_post_doc.get("verdict") or _post_doc.get("status") or "ADVISORY").upper()
                    _p_status = "SUCCESS" if _p_status_raw == "PASS" else ("FAILED" if _p_status_raw == "FAIL" else "WARNING")
                    await _record_post_action(
                        app,
                        mission_id=mission.mission_id,
                        mission=mission,
                        agent_id=_post_aid,
                        event_type="MISSION_POSTBUILD_SPECIALTY_CHECK",
                        status=_p_status,
                        payload_summary={
                            "verdict": _p_status_raw,
                            "artifact_digest": str(_post_doc.get("artifact_digest") or "")[:16],
                        },
                    )
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("Postbuild audit writes skipped for %s: %s", mission.mission_id, type(exc).__name__)
            if isinstance(_val_report, dict):
                try:
                    from ..protocol_bus_producer import send_delta_audit

                    _v_total = int(_val_report.get("total_requirements") or 0)
                    _v_ok = int(_val_report.get("verified_count") or 0)
                    _v_verdict = str(_val_report.get("verdict") or "WARN").lower()
                    await asyncio.to_thread(
                        send_delta_audit,
                        settings=settings,
                        sender="AGENT-60-VALIDATOR",
                        recipient="broadcast",
                        audit_result=_v_verdict,
                        verification_method="requirement_validation",
                        tolerance_score=(_v_ok / _v_total) if _v_total > 0 else 1.0,
                        findings={
                            "mission_id": mission.mission_id,
                            "verified_count": _v_ok,
                            "total_requirements": _v_total,
                            "stale_evidence_invalidated": bool(_val_report.get("stale_evidence_invalidated")),
                        },
                        correlation_id=f"delta-{mission.mission_id}-requirement-validation",
                    )
                except Exception as exc:  # noqa: BLE001
                    LOGGER.debug("Delta requirement validation dispatch skipped for %s: %s", mission.mission_id, type(exc).__name__)
                if _val_report.get("unverified_mandatory"):
                    try:
                        from .. import knowledge_lake

                        await asyncio.to_thread(
                            knowledge_lake.index_mission_lesson,
                            settings=settings,
                            mission_id=mission.mission_id,
                            category="requirement_validation",
                            topic="unverified-mandatory-criteria",
                            language=target_language,
                            summary=(
                                f"AGENT-60-VALIDATOR flagged {len(_val_report['unverified_mandatory'])} "
                                "unverified mandatory criterion/criteria."
                            ),
                            details={
                                "verdict": _val_report.get("verdict"),
                                "unverified_count": len(_val_report["unverified_mandatory"]),
                            },
                        )
                    except Exception as exc:  # noqa: BLE001
                        LOGGER.debug("Knowledge Lake validation lesson skipped for %s: %s", mission.mission_id, type(exc).__name__)
            _rev_report = _post_reports.get("AGENT-50-REVIEWER")
            if isinstance(_rev_report, dict):
                try:
                    from ..protocol_bus_producer import send_delta_audit

                    _r_status = str(_rev_report.get("status") or "PASS").lower()
                    await asyncio.to_thread(
                        send_delta_audit,
                        settings=settings,
                        sender="AGENT-50-REVIEWER",
                        recipient="broadcast",
                        audit_result=_r_status,
                        verification_method="code_review",
                        tolerance_score=1.0 if _r_status == "pass" else 0.7,
                        findings={
                            "mission_id": mission.mission_id,
                            "deduplicated_against_pod_audit_count": _rev_report.get("deduplicated_against_pod_audit_count", 0),
                            "finding_count": len(_rev_report.get("findings") or []),
                        },
                        correlation_id=f"delta-{mission.mission_id}-code-review",
                    )
                except Exception as exc:  # noqa: BLE001
                    LOGGER.debug("Delta code review dispatch skipped for %s: %s", mission.mission_id, type(exc).__name__)
            updated = await asyncio.to_thread(
                _pkg().storage.update_mission_metadata,
                settings,
                mission.mission_id,
                metadata,
            ) or updated

    return updated or mission, not (blocked or security_blocked or visual_blocked or validation_blocked), runtime_qc_report


async def _maybe_run_security_qc_and_repair(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    manifest: dict[str, Any],
    target_language: str,
) -> tuple[Any, bool]:
    """Run AGENT-05-SECURITY static/crypto + LLM audit with 1 bounded repair pass."""
    from ..file_tree import parse_file_tree
    from ..rqca_repair import merge_repaired_files
    from ..security_engineering import run_security_qc_audit

    security_spec = (
        metadata.get("security_architecture_spec")
        if isinstance(metadata.get("security_architecture_spec"), dict)
        else None
    )
    standards_dossier = (
        metadata.get("standards_dossier")
        if isinstance(metadata.get("standards_dossier"), dict)
        else None
    )
    build_tier = str(metadata.get("build_tier") or "full_v1").strip().lower()
    from ..llm_delegation.config import current_phase_category

    sec_phase_tok = current_phase_category.set("security_audit")
    try:
        report = await run_security_qc_audit(
            mission_id=mission.mission_id,
            generated_output=generated_output,
            language=target_language,
            security_spec=security_spec,
            standards_dossier=standards_dossier,
            mission_context=_mission_context(mission, metadata),
            mission_contract=(
                metadata.get("mission_contract")
                if isinstance(metadata.get("mission_contract"), dict)
                else {}
            ),
        )
    except Exception as exc:
        enforced = build_tier == "enterprise_grade" or _setting_bool(
            settings, "security_qc_enforcement_enabled", False
        )
        if enforced:
            LOGGER.error("security/crypto QC failed closed for %s: %s", mission.mission_id, exc)
            metadata["security_qc_blocked"] = True
            return mission, True
        LOGGER.warning("security/crypto QC skipped for %s: %s", mission.mission_id, exc)
        return mission, False
    finally:
        current_phase_category.reset(sec_phase_tok)

    if (
        report.get("needs_security_repair")
        and not metadata.get("security_qc_repair_attempted")
        and str(generated_output.get("generated_code") or "").strip()
    ):
        metadata["security_qc_repair_attempted"] = True
        original_output = copy.deepcopy(generated_output)
        current_code = str(generated_output.get("generated_code") or "")
        specialist_agent_id = _validate_agent_id(
            metadata.get("assigned_specialist_agent_id"),
            fallback=resolve_specialist_agent_id(target_language),
        )
        target_sec_files = sorted(
            {
                str(f.get("file")).strip()
                for f in (report.get("findings") or [])
                if isinstance(f, dict) and str(f.get("file") or "").strip()
            }
        )
        _sec_ctx_payload = {
            **_mission_context(mission, metadata),
            "feature_contract": metadata.get("feature_contract"),
            "specialist_plan": metadata.get("specialist_plan"),
            "standards_dossier": standards_dossier,
            "security_architecture_spec": security_spec,
            "security_qc_feedback": {
                "verdict": report.get("verdict"),
                "high_critical_count": report.get("high_critical_count", 0),
                "target_files": target_sec_files,
                "findings": report.get("findings") or [],
                "remediation_actions": report.get("remediation_actions") or [],
                "previous_code": current_code[:80000],
            },
        }
        await _attach_repair_playbooks(
            _sec_ctx_payload,
            metadata=metadata,
            target_lang=target_language,
            error_text="security vulnerability remediation " + " ".join(str(f)[:120] for f in (report.get("findings") or [])[:3]),
            specialist_agent_id="AGENT-05-SECURITY",
        )
        sec_repair_tok = current_phase_category.set("security_repair")
        try:
            repaired = await _pkg().generate_code_from_contract(
                mission_context=_sec_ctx_payload,
                specialist_agent_id=specialist_agent_id,
                mission_contract=(
                    metadata.get("mission_contract")
                    if isinstance(metadata.get("mission_contract"), dict)
                    else {}
                ),
                logicnodes=[],
                target_language=target_language,
            )
        except Exception as exc:
            LOGGER.warning("security bug repair failed for %s: %s", mission.mission_id, exc)
            repaired = None
        finally:
            current_phase_category.reset(sec_repair_tok)

        if isinstance(repaired, dict) and str(repaired.get("generated_code") or "").strip():
            merged_code = merge_repaired_files(
                current_code,
                str(repaired.get("generated_code") or ""),
                original_files=(
                    original_output.get("files")
                    if isinstance(original_output.get("files"), list)
                    else None
                ),
            )
            candidate = dict(original_output)
            candidate["generated_code"] = merged_code
            candidate["code"] = merged_code
            candidate["code_length_chars"] = len(merged_code)
            parsed_tree = parse_file_tree(merged_code)
            if parsed_tree:
                candidate["files"] = [
                    {"path": item["path"], "content": item["content"]}
                    for item in parsed_tree
                ]
                candidate["file_count"] = len(parsed_tree)
            recheck = await run_runtime_qc(
                mission_id=mission.mission_id,
                generated_output=candidate,
                testdata_manifest=manifest,
                integration_tests=(
                    metadata.get("integration_tests")
                    if isinstance(metadata.get("integration_tests"), dict)
                    else None
                ),
                language=target_language,
                settings=settings,
            )
            if recheck.get("verdict") == "FAIL":
                LOGGER.warning(
                    "security bug repair regressed functional QC for %s; rolling back",
                    mission.mission_id,
                )
                metadata["security_qc_repair_rolled_back"] = True
                metadata["generated_output"] = original_output
            else:
                generated_output = candidate
                metadata["generated_output"] = candidate
                metadata["security_qc_repair_rolled_back"] = False
                try:
                    from ..workspace import sync_generated_output_to_workspace

                    await asyncio.to_thread(
                        sync_generated_output_to_workspace,
                        mission.mission_id,
                        metadata,
                        candidate,
                        commit_message=f"mission {mission.mission_id}: security/crypto hardening",
                        settings=settings,
                    )
                    mission_for_export = await asyncio.to_thread(
                        _pkg().storage.update_mission_metadata,
                        settings,
                        mission.mission_id,
                        metadata,
                    ) or mission
                    mission_for_export.metadata = metadata
                    refreshed = await _ensure_verified_build_artifact(
                        app=app,
                        settings=settings,
                        mission=mission_for_export,
                    )
                    if isinstance(getattr(refreshed, "metadata", None), dict):
                        metadata = with_chain_defaults(
                            refreshed.metadata,
                            getattr(mission, "requested_target_language", target_language),
                        )
                except Exception as exc:
                    LOGGER.warning("post-security-repair workspace sync failed for %s: %s", mission.mission_id, exc)
                report = await run_security_qc_audit(
                    mission_id=mission.mission_id,
                    generated_output=candidate,
                    language=target_language,
                    security_spec=security_spec,
                    standards_dossier=standards_dossier,
                    mission_context=_mission_context(mission, metadata),
                    mission_contract=(
                        metadata.get("mission_contract")
                        if isinstance(metadata.get("mission_contract"), dict)
                        else {}
                    ),
                )

    s_verdict = str(report.get("verdict") or "WARN").upper()
    should_block = bool(
        s_verdict == "FAIL"
        and (
            _setting_bool(settings, "security_qc_enforcement_enabled", False)
            or build_tier == "enterprise_grade"
        )
    )
    report["blocking"] = should_block
    metadata["security_qc_report"] = report
    metadata["security_qc_blocked"] = should_block
    event_type = (
        "MISSION_SECURITY_QC_PASSED"
        if s_verdict == "PASS"
        else "MISSION_SECURITY_QC_BLOCKED"
        if s_verdict == "FAIL"
        else "MISSION_SECURITY_QC_WARNED"
    )
    append_chain_event(
        metadata,
        event_type=event_type,
        agent_id="AGENT-05-SECURITY",
        details={
            "verdict": s_verdict,
            "high_critical_count": report.get("high_critical_count", 0),
            "source": report.get("source"),
            "build_tier": build_tier,
        },
    )
    from ..audit_events import record_support_agent_action

    await record_support_agent_action(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id="AGENT-05-SECURITY",
        event_type=event_type,
        status="SUCCESS" if s_verdict == "PASS" else ("FAILED" if s_verdict == "FAIL" else "WARNING"),
        payload_summary={
            "verdict": s_verdict,
            "high_critical_count": report.get("high_critical_count", 0),
            "build_tier": build_tier,
        },
    )
    try:
        from ..protocol_bus_producer import send_delta_audit

        await asyncio.to_thread(
            send_delta_audit,
            settings=settings,
            sender="AGENT-05-SECURITY",
            recipient="broadcast",
            audit_result=s_verdict.lower(),
            verification_method="security_qc",
            tolerance_score=1.0 if s_verdict == "PASS" else (0.5 if s_verdict == "WARN" else 0.0),
            findings={
                "mission_id": mission.mission_id,
                "high_critical_count": report.get("high_critical_count", 0),
                "build_tier": build_tier,
            },
            correlation_id=f"delta-{mission.mission_id}-security-qc",
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("Delta security QC dispatch skipped for %s: %s", mission.mission_id, type(exc).__name__)
    if metadata.get("security_qc_repair_attempted") and not metadata.get("security_qc_repair_rolled_back") and s_verdict == "PASS":
        try:
            from .. import knowledge_lake

            await asyncio.to_thread(
                knowledge_lake.index_mission_lesson,
                settings=settings,
                mission_id=mission.mission_id,
                category="qc_repair_lesson",
                topic="security-repair",
                language=target_language,
                summary=f"Resolved security QC findings on {target_language} ({build_tier}) via bounded repair.",
                details={"verdict": s_verdict, "build_tier": build_tier},
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Knowledge Lake security repair lesson skipped for %s: %s", mission.mission_id, type(exc).__name__)
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission, should_block


async def _maybe_run_visual_audio_qc_and_polish(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    manifest: dict[str, Any],
    execution: dict[str, Any],
    target_language: str,
) -> tuple[Any, bool]:
    """Run AGENT-42-DESIGNER / AGENT-43-AUDIO visual, UX journey, and audio QC with 1 polish pass."""
    from pathlib import Path

    from ..file_tree import parse_file_tree
    from ..rqca_repair import merge_repaired_files
    from ..visual_qc import _find_browser_page_in_output, run_visual_audio_qc

    visual_brief = (
        metadata.get("visual_design_brief")
        if isinstance(metadata.get("visual_design_brief"), dict)
        else None
    )
    audio_brief = (
        metadata.get("audio_design_brief")
        if isinstance(metadata.get("audio_design_brief"), dict)
        else None
    )
    if not visual_brief and not audio_brief and _find_browser_page_in_output(generated_output) is None:
        return mission, False

    browser_smoke_audio = (
        (execution.get("browser_smoke") or {}).get("audio")
        if isinstance(execution.get("browser_smoke"), dict)
        else None
    )
    from ..llm_delegation.config import current_phase_category

    delivery_root = Path(getattr(settings, "delivery_dir", "output"))
    vis_phase_tok = current_phase_category.set("visual_qc")
    try:
        report = await run_visual_audio_qc(
            mission_id=mission.mission_id,
            generated_output=generated_output,
            language=target_language,
            settings=settings,
            visual_brief=visual_brief,
            audio_brief=audio_brief,
            browser_smoke_audio=browser_smoke_audio if isinstance(browser_smoke_audio, dict) else None,
            output_dir=delivery_root,
        )
    except Exception as exc:
        LOGGER.warning("visual/audio QC skipped for %s: %s", mission.mission_id, exc)
        return mission, False
    finally:
        current_phase_category.reset(vis_phase_tok)

    # Bounded 1-pass visual, UX journey, and audio polish repair when functional QC is already green.
    # For missions without an experience design brief, only auto-repair hard rendering defects
    # (blank canvas, severe overflow, or page errors) so simple HTML snippets do not pay extra codegen turns.
    metrics = report.get("metrics") if isinstance(report.get("metrics"), dict) else {}
    has_experience_brief = bool(visual_brief or audio_brief)
    has_hard_render_defect = bool(
        (report.get("capture_mode") == "chromium_live" and int(metrics.get("canvasCount") or 0) > 0 and not metrics.get("canvasNonBlank"))
        or int(metrics.get("overflowPx") or 0) > 32
        or bool(metrics.get("pageErrors"))
    )
    if (
        report.get("needs_visual_repair")
        and (has_experience_brief or has_hard_render_defect)
        and not metadata.get("visual_qc_repair_attempted")
        and str(generated_output.get("generated_code") or "").strip()
    ):
        metadata["visual_qc_repair_attempted"] = True
        original_output = copy.deepcopy(generated_output)
        current_code = str(generated_output.get("generated_code") or "")
        specialist_agent_id = _validate_agent_id(
            metadata.get("assigned_specialist_agent_id"),
            fallback=resolve_specialist_agent_id(target_language),
        )
        ui_target_files = sorted(
            {
                str(f.get("path")).strip()
                for f in (generated_output.get("files") or [])
                if isinstance(f, dict)
                and any(
                    str(f.get("path") or "").lower().endswith(ext)
                    for ext in (".css", ".scss", ".html")
                )
                or any(
                    tok in str((f.get("path") if isinstance(f, dict) else "") or "").lower()
                    for tok in ("ui/", "view", "audio", "style")
                )
            }
        )
        vis_repair_tok = current_phase_category.set("visual_repair")
        try:
            repaired = await _pkg().generate_code_from_contract(
                mission_context={
                    **_mission_context(mission, metadata),
                    "feature_contract": metadata.get("feature_contract"),
                    "specialist_plan": metadata.get("specialist_plan"),
                    "visual_design_brief": visual_brief,
                    "audio_design_brief": audio_brief,
                    "visual_qc_feedback": {
                        "visual_score": report.get("visual_score"),
                        "ux_journey_score": report.get("ux_journey_score"),
                        "modernity_grade": report.get("modernity_grade"),
                        "audio_verdict": report.get("audio_verdict"),
                        "target_files": ui_target_files,
                        "layout_defects": report.get("layout_defects") or [],
                        "journey_findings": report.get("journey_findings") or [],
                        "visual_upgrade_actions": report.get("visual_upgrade_actions") or [],
                        "audio_findings": report.get("audio_findings") or [],
                        "previous_code": current_code[:80000],
                    },
                },
                specialist_agent_id=specialist_agent_id,
                mission_contract=(
                    metadata.get("mission_contract")
                    if isinstance(metadata.get("mission_contract"), dict)
                    else {}
                ),
                logicnodes=[],
                target_language=target_language,
            )
        except Exception as exc:
            LOGGER.warning("visual polish repair failed for %s: %s", mission.mission_id, exc)
            repaired = None
        finally:
            current_phase_category.reset(vis_repair_tok)

        if isinstance(repaired, dict) and str(repaired.get("generated_code") or "").strip():
            merged_code = merge_repaired_files(
                current_code,
                str(repaired.get("generated_code") or ""),
                original_files=(
                    original_output.get("files")
                    if isinstance(original_output.get("files"), list)
                    else None
                ),
            )
            candidate = dict(original_output)
            candidate["generated_code"] = merged_code
            candidate["code"] = merged_code
            candidate["code_length_chars"] = len(merged_code)
            parsed_tree = parse_file_tree(merged_code)
            if parsed_tree:
                candidate["files"] = [
                    {"path": item["path"], "content": item["content"]}
                    for item in parsed_tree
                ]
                candidate["file_count"] = len(parsed_tree)
            # Re-verify functional Runtime QC so visual polish cannot regress working behavior.
            recheck = await run_runtime_qc(
                mission_id=mission.mission_id,
                generated_output=candidate,
                testdata_manifest=manifest,
                integration_tests=(
                    metadata.get("integration_tests")
                    if isinstance(metadata.get("integration_tests"), dict)
                    else None
                ),
                language=target_language,
                settings=settings,
            )
            if recheck.get("verdict") == "FAIL":
                LOGGER.warning(
                    "visual polish repair regressed functional QC for %s; rolling back",
                    mission.mission_id,
                )
                metadata["visual_qc_repair_rolled_back"] = True
                metadata["generated_output"] = original_output
            else:
                generated_output = candidate
                metadata["generated_output"] = candidate
                metadata["visual_qc_repair_rolled_back"] = False
                try:
                    from ..workspace import sync_generated_output_to_workspace

                    await asyncio.to_thread(
                        sync_generated_output_to_workspace,
                        mission.mission_id,
                        metadata,
                        candidate,
                        commit_message=f"mission {mission.mission_id}: visual/ux/audio polish",
                        settings=settings,
                    )
                    mission_for_export = await asyncio.to_thread(
                        _pkg().storage.update_mission_metadata,
                        settings,
                        mission.mission_id,
                        metadata,
                    ) or mission
                    mission_for_export.metadata = metadata
                    refreshed = await _ensure_verified_build_artifact(
                        app=app,
                        settings=settings,
                        mission=mission_for_export,
                    )
                    if isinstance(getattr(refreshed, "metadata", None), dict):
                        metadata = with_chain_defaults(
                            refreshed.metadata,
                            getattr(mission, "requested_target_language", target_language),
                        )
                except Exception as exc:
                    LOGGER.warning("post-polish workspace sync failed for %s: %s", mission.mission_id, exc)
                report = await run_visual_audio_qc(
                    mission_id=mission.mission_id,
                    generated_output=candidate,
                    language=target_language,
                    settings=settings,
                    visual_brief=visual_brief,
                    audio_brief=audio_brief,
                    browser_smoke_audio=(
                        (recheck.get("browser_smoke") or {}).get("audio")
                        if isinstance(recheck.get("browser_smoke"), dict)
                        else None
                    ),
                    output_dir=delivery_root,
                )

    metadata["visual_qc_report"] = report
    v_verdict = str(report.get("verdict") or "WARN").upper()
    event_type = (
        "MISSION_VISUAL_QC_PASSED"
        if v_verdict == "PASS"
        else "MISSION_VISUAL_QC_BLOCKED"
        if v_verdict == "FAIL"
        else "MISSION_VISUAL_QC_WARNED"
    )
    append_chain_event(
        metadata,
        event_type=event_type,
        agent_id="AGENT-42-DESIGNER",
        details={
            "verdict": v_verdict,
            "visual_score": report.get("visual_score"),
            "ux_journey_score": report.get("ux_journey_score"),
            "modernity_grade": report.get("modernity_grade"),
            "capture_mode": report.get("capture_mode"),
            "audio_verdict": report.get("audio_verdict"),
        },
    )
    from ..audit_events import record_support_agent_action

    await record_support_agent_action(
        app,
        mission_id=mission.mission_id,
        mission=mission,
        agent_id="AGENT-42-DESIGNER",
        event_type=event_type,
        status="SUCCESS" if v_verdict == "PASS" else ("FAILED" if v_verdict == "FAIL" else "WARNING"),
        payload_summary={
            "verdict": v_verdict,
            "visual_score": report.get("visual_score"),
            "ux_journey_score": report.get("ux_journey_score"),
            "capture_mode": report.get("capture_mode"),
        },
    )
    try:
        from ..protocol_bus_producer import send_delta_audit

        _v_score = float(report.get("visual_score") or (100 if v_verdict == "PASS" else 50)) / 100.0
        await asyncio.to_thread(
            send_delta_audit,
            settings=settings,
            sender="AGENT-42-DESIGNER",
            recipient="broadcast",
            audit_result=v_verdict.lower(),
            verification_method="visual_qc",
            tolerance_score=max(0.0, min(1.0, _v_score)),
            findings={
                "mission_id": mission.mission_id,
                "visual_score": report.get("visual_score"),
                "ux_journey_score": report.get("ux_journey_score"),
                "audio_verdict": report.get("audio_verdict"),
            },
            correlation_id=f"delta-{mission.mission_id}-visual-qc",
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("Delta visual QC dispatch skipped for %s: %s", mission.mission_id, type(exc).__name__)
    if audio_brief:
        append_chain_event(
            metadata,
            event_type="MISSION_AUDIO_QC_VERIFIED",
            agent_id="AGENT-43-AUDIO",
            details={
                "audio_verdict": report.get("audio_verdict"),
                "mute_control_detected": bool(report.get("mute_control_detected")),
            },
        )
        await record_support_agent_action(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id="AGENT-43-AUDIO",
            event_type="MISSION_AUDIO_QC_VERIFIED",
            status="SUCCESS" if str(report.get("audio_verdict") or "").upper() in {"PASS", "VERIFIED", ""} else "WARNING",
            payload_summary={
                "audio_verdict": report.get("audio_verdict"),
                "mute_control_detected": bool(report.get("mute_control_detected")),
            },
        )
    should_block = bool(
        _setting_bool(settings, "visual_qc_enforcement_enabled", False)
        and v_verdict == "FAIL"
    )
    report["blocking"] = should_block
    metadata["visual_qc_blocked"] = should_block
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission, should_block


def _verify_rir_module_signatures(mission_id: str) -> None:
    """Best-effort ECDSA signature check on persisted RIR modules for *mission_id*.

    No-op unless REFINED_IR_STORE_PATH is configured. Never raises and never
    blocks fusion — an invalid or missing signature is logged as a warning so
    operators can investigate while the mission proceeds.
    """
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
    """Send the specialist's fused codegen result on the Protocol Beta lane (PBLA-03).

    Non-blocking: failures are swallowed by the producer and by this wrapper so
    mission progression is never affected by a bus outage. Beta is directed to the
    pod manager (not broadcast); ``confidence_score`` is clamped to ``[0.0, 1.0]``
    so ``BetaPayload`` can never reject it. Stamps the PBLA telemetry discriminator
    (``protocol_bus_emissions``) for symmetry with the broadcast lanes.
    """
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
    """Phase 9: CEO Logic Folding — fuse pod Group Standards into Master Logic Stream.

    Runs after transitioning into FUSION. If pod_group_standards is empty the
    mission still proceeds; the master_logic_stream will be empty and
    ready_for_codegen will be False.
    """
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)

    pod_group_standards = metadata.get("pod_group_standards") or {}
    mission_contract = metadata.get("mission_contract") or {}

    # Verify ECDSA signatures on any persisted RIR modules before fusing them.
    # Warn-only by design — a missing/invalid signature must not block the
    # mission (signing is best-effort on the pod-worker side and the feature is
    # opt-in via REFINED_IR_STORE_PATH).
    _verify_rir_module_signatures(mission.mission_id)

    # ── Neo4j dependency-depth sort (S4-04) ──────────────────────────────────
    # When Neo4j is enabled, reorder pod_group_standards keys so that nodes
    # with deeper dependency chains (i.e. more things depend on them) are
    # processed first by generate_master_logic_stream. This avoids producing
    # a master stream that references unresolved dependencies.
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
                # Build an ordered node_id list from deepest → shallowest
                depth_order = [n["node_id"] for n in graph_nodes]
                ordered: dict[str, Any] = {}
                # First insert nodes in depth order (they exist in pod_group_standards)
                for nid in depth_order:
                    if nid in pod_group_standards:
                        ordered[nid] = pod_group_standards[nid]
                # Append any remaining nodes not yet in the ordered dict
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
            # PBLA-03: emit the specialist result on the Beta lane (fire-and-forget).
            # Only runs on a successful codegen (inside the try, after the output is
            # stored). logicnode_id is synthesized. confidence_score is 0.0
            # until a real score exists — a hardcoded 0.85 used to look like a
            # specialist self-check.
            _beta_pod_manager = _validate_agent_id(
                metadata.get("assigned_pod_manager_agent_id"),
                fallback=resolve_pod_manager_agent_id(mission.requested_target_language),
            )
            _beta_confidence = 0.0
            await _send_beta_production_result(
                settings=settings,
                mission_id=mission.mission_id,
                specialist_agent_id=generated_output.get(
                    "specialist_agent_id", specialist_agent_id
                ),
                pod_manager_agent_id=_beta_pod_manager,
                logicnode_id=f"ln-{mission.mission_id}-fused",
                confidence_score=_beta_confidence,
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


# ------------------------------------------------------------------
# V2 transition table (ordered)
# ------------------------------------------------------------------

