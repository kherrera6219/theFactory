"""Runtime QC policy, preservation, spend-cap, skip, provisioning, and gap-sweep helpers."""

from __future__ import annotations

import asyncio
import inspect
import logging
from typing import Any

from ..expanded_roles import compute_artifact_digest
from ..mission_flow import append_chain_event, resolve_specialist_agent_id
from ..rqca_agent import RQCA_HARNESS_VERSION
from .base import (
    _chain_event_exists,
    _data_classification_scope,
    _merge_or_update_metadata,
    _resolve_data_classification,
    _setting_bool,
    _validate_agent_id,
)
from .runtime_gap import (
    gap_blocks,
    gap_repair_context,
    passed_execution,
    refresh_entrypoint,
    repeat_candidate_checks,
    stale_revision,
)

LOGGER = logging.getLogger(__name__)


def _rt() -> Any:
    """Resolve the live ``phases_runtime`` module so test monkeypatches apply."""
    from . import phases_runtime as mod

    return mod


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


async def _persist_runtime_qc_skip(
    *,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    reason: str,
) -> tuple[Any, bool, dict[str, Any]]:
    rt = _rt()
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
    patch: dict[str, Any] = {
        "runtime_qc_report": runtime_qc_report,
        "chain_trace": metadata.get("chain_trace"),
        "last_chain_event_type": metadata.get("last_chain_event_type"),
        "last_chain_event_at": metadata.get("last_chain_event_at"),
    }
    if "testdata_manifest" in metadata:
        patch["testdata_manifest"] = metadata["testdata_manifest"]
    updated = await asyncio.to_thread(
        _merge_or_update_metadata,
        rt._pkg().storage,
        settings,
        mission.mission_id,
        patch,
        metadata,
    )
    if not skip_event_exists:
        try:
            await asyncio.to_thread(
                rt._pkg().storage.insert_mission_event,
                settings,
                mission.mission_id,
                mission.state,
                mission.state,
                "MISSION_RUNTIME_QC_SKIPPED",
            )
        except Exception as exc:
            LOGGER.warning("failed to persist runtime QC skip event for %s: %s", mission.mission_id, exc)
    ready = not gap_blocks(metadata) and not (
        _setting_bool(settings, "rqca_enforcement_enabled", False)
        and reason == "RQCA disabled"
    )
    return updated or mission, ready, runtime_qc_report


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _requalify_runtime_qc(metadata: dict[str, Any], stale: dict[str, Any]) -> None:
    """Discard QC evidence produced by an older harness so it is rebuilt."""
    assessment = _dict_or_empty(stale.get("qc_assessment"))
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
    for key in (
        "gap_analysis_report",
        "error_sweep_report",
        "entrypoint_sweep_report",
        "visual_qc_report",
        "preservation_report",
    ):
        metadata.pop(key, None)


async def _handle_cached_runtime_qc(
    *,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    cached_report: dict[str, Any],
) -> tuple[Any, bool, dict[str, Any]] | None:
    rt = _rt()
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
            _merge_or_update_metadata,
            rt._pkg().storage,
            settings,
            mission.mission_id,
            {"runtime_qc_report": cached_report},
            metadata,
        ) or mission
        preservation = None
    spend_state, spend_changed = await _refresh_spend_cap_state(
        settings=settings, mission_id=mission.mission_id, metadata=metadata
    )
    if spend_changed:
        mission = await asyncio.to_thread(
            _merge_or_update_metadata,
            rt._pkg().storage,
            settings,
            mission.mission_id,
            {
                "spend_cap": metadata.get("spend_cap"),
                "spend_cap_hit": metadata.get("spend_cap_hit"),
            },
            metadata,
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
    if ready and (
        not cached_report.get("artifact_digest")
        or not _dict_or_empty(metadata.get("gap_analysis_report")).get("artifact_digest")
    ):
        _invalidate_runtime_revision(metadata, cached_report)
        return None
    return mission, ready, cached_report


def _baseline_policy(metadata: dict[str, Any]) -> str:
    feature = _dict_or_empty(metadata.get("feature_contract"))
    charter = _dict_or_empty(metadata.get("mission_charter"))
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
    return report if isinstance(report, dict) else None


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
    return str(spend_policy_from_contract(feature))


async def _refresh_spend_cap_state(
    *,
    settings: Any,
    mission_id: str,
    metadata: dict[str, Any],
) -> tuple[str, bool]:
    """Evaluate mission spend cap against the live cost ledger (fail closed on strict policy)."""
    from ..llm_cost_ledger import get_mission_token_usage, register_mission_spend_policy
    from ..sow_store import check_mission_spend_cap

    feature = _dict_or_empty(metadata.get("feature_contract"))
    estimate = _dict_or_empty(feature.get("cost_estimate"))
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
        raw_deps = generated_output.get("dependencies") if isinstance(generated_output, dict) else None
        declared_deps: list[Any] = raw_deps if isinstance(raw_deps, list) else []
        prov_manifest = await request_workspace_provisioning(
            ws.workspace_dir,
            mission_id=mission_id,
            workspace_id=ws.workspace_id,
            language=target_language,
            data_classification=str(
                metadata.get("__data_classification__")
                or metadata.get("data_classification")
                or "TIER_1_INTERNAL"
            ),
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


def _record_chromium_error_sweep(metadata: dict[str, Any], vis_qc_report: dict[str, Any] | None) -> None:
    if not (isinstance(vis_qc_report, dict) and vis_qc_report.get("capture_mode") == "chromium_live"):
        return
    vis_metrics = _dict_or_empty(vis_qc_report.get("metrics"))
    metadata["error_sweep_report"] = {
        "schema_version": "error_sweep_report.v1",
        "agent_id": "AGENT-41-RQCA",
        "verdict": str(vis_metrics.get("errorSweepVerdict") or "PASS").upper(),
        "pageErrors": list(vis_metrics.get("pageErrors") or [])[:10],
        "consoleErrors": list(vis_metrics.get("consoleErrors") or [])[:10],
        "deadClicks": list(vis_metrics.get("deadClicks") or [])[:6],
        "failedRequests": list(vis_metrics.get("failedRequests") or [])[:10],
        "interactionSweep": list(vis_metrics.get("interactionSweep") or [])[:6],
        "journeyChanged": bool(vis_metrics.get("journeyChanged")),
    }


def _run_gap_analysis_snapshot(
    *,
    mission_id: str,
    generated_output: Any,
    metadata: dict[str, Any],
    execution: dict[str, Any],
    vis_qc_report: dict[str, Any] | None,
) -> dict[str, Any]:
    from ..gap_analysis import run_post_build_gap_analysis

    raw_fc = metadata.get("feature_contract")
    raw_mc = metadata.get("mission_contract")
    raw_err = metadata.get("error_sweep_report")
    raw_ent = metadata.get("entrypoint_sweep_report")
    report = dict(
        run_post_build_gap_analysis(
            mission_id=mission_id,
            generated_output=generated_output if isinstance(generated_output, dict) else None,
            feature_contract=raw_fc if isinstance(raw_fc, dict) else None,
            mission_contract=raw_mc if isinstance(raw_mc, dict) else None,
            runtime_qc_report=execution if isinstance(execution, dict) else None,
            visual_qc_report=vis_qc_report,
            error_sweep_report=raw_err if isinstance(raw_err, dict) else None,
            entrypoint_sweep_report=raw_ent if isinstance(raw_ent, dict) else None,
        )
    )
    report["artifact_digest"] = compute_artifact_digest(generated_output)
    return report


async def _maybe_run_gap_sweep_repair(
    *,
    rt: Any,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    manifest: dict[str, Any],
    execution: dict[str, Any],
    gap_report: dict[str, Any],
    vis_qc_report: dict[str, Any] | None,
    target_language: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    from ..llm_delegation.config import current_phase_category
    from ..rqca_repair import merge_repaired_files
    from .runtime_polish_helpers import _build_repair_candidate

    metadata["gap_sweep_repair_attempted"] = True
    metadata["gap_sweep_repair_rolled_back"] = True
    gap_current_code = str(generated_output.get("generated_code") or "")
    gap_specialist = _validate_agent_id(
        metadata.get("assigned_specialist_agent_id"),
        fallback=resolve_specialist_agent_id(target_language),
    )
    gap_targets = list(gap_report.get("repair_target_files") or [])
    gap_fallback = gap_targets[0] if len(gap_targets) == 1 else None
    gap_tok = current_phase_category.set("gap_sweep_repair")
    try:
        with _data_classification_scope(_resolve_data_classification(mission, metadata)):
            gap_repaired = await rt._pkg().generate_code_from_contract(
                mission_context={
                    **rt._mission_context(mission, metadata),
                    "feature_contract": metadata.get("feature_contract"),
                    "specialist_plan": metadata.get("specialist_plan"),
                    "runtime_qc_repair_context": gap_repair_context(
                        gap_report, generated_output, gap_targets
                    ),
                },
                specialist_agent_id=gap_specialist,
                mission_contract=_dict_or_empty(metadata.get("mission_contract")),
                logicnodes=[],
                target_language=target_language,
            )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("gap/sweep repair failed for %s: %s", mission.mission_id, exc, exc_info=True)
        gap_repaired = None
    finally:
        current_phase_category.reset(gap_tok)

    if not (isinstance(gap_repaired, dict) and str(gap_repaired.get("generated_code") or "").strip()):
        return generated_output, execution, gap_report

    orig_files = generated_output.get("files")
    gap_merged = merge_repaired_files(
        gap_current_code,
        str(gap_repaired.get("generated_code") or ""),
        original_files=orig_files if isinstance(orig_files, list) else None,
        fallback_target_path=gap_fallback,
    )
    if gap_merged == gap_current_code:
        return generated_output, execution, gap_report
    gap_candidate = _build_repair_candidate(generated_output, gap_merged)
    raw_tests = metadata.get("integration_tests")
    gap_recheck = await rt.run_runtime_qc(
        mission_id=mission.mission_id,
        generated_output=gap_candidate,
        testdata_manifest=manifest,
        integration_tests=raw_tests if isinstance(raw_tests, dict) else None,
        language=target_language,
        settings=settings,
    )
    if not passed_execution(gap_recheck):
        return generated_output, execution, gap_report

    candidate_meta = {**metadata, "generated_output": gap_candidate}
    if not await repeat_candidate_checks(
        rt=rt, settings=settings, mission=mission, metadata=candidate_meta,
        output=gap_candidate, execution=gap_recheck, visual=vis_qc_report,
        language=target_language,
    ):
        return generated_output, execution, gap_report
    fresh_visual = candidate_meta.get("visual_qc_report")
    _record_chromium_error_sweep(candidate_meta, fresh_visual)
    gap_recheck = {
        **gap_recheck,
        "artifact_digest": compute_artifact_digest(gap_candidate),
        "repair_succeeded": True,
        "gap_sweep_repaired": True,
    }
    refreshed = _run_gap_analysis_snapshot(
        mission_id=mission.mission_id,
        generated_output=gap_candidate,
        metadata=candidate_meta,
        execution=gap_recheck,
        vis_qc_report=fresh_visual,
    )
    candidate_meta["gap_analysis_report"] = refreshed
    if gap_blocks(candidate_meta):
        return generated_output, execution, gap_report
    metadata.update(candidate_meta)
    metadata["gap_sweep_repair_rolled_back"] = False
    gap_report = refreshed
    append_chain_event(
        metadata,
        event_type="MISSION_GAP_SWEEP_REPAIRED",
        agent_id="AGENT-41-RQCA",
        details={
            "verdict_after": gap_report.get("verdict"),
            "blocking_after": (gap_report.get("counts") or {}).get("blocking", 0),
            "rolled_back": False,
        },
    )
    return gap_candidate, gap_recheck, gap_report


async def _run_post_qc_sweeps_and_gap_analysis(
    *,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: Any,
    manifest: dict[str, Any],
    execution: dict[str, Any],
    target_language: str,
) -> tuple[Any, dict[str, Any]]:
    """Run live error sweep aggregation, non-UI entrypoint sweep, and post-build gap analysis + repair."""
    rt = _rt()
    raw_vis = metadata.get("visual_qc_report")
    vis_qc_report = raw_vis if isinstance(raw_vis, dict) else None
    try:
        metadata.pop("error_sweep_report", None)
        _record_chromium_error_sweep(metadata, vis_qc_report)
        if execution.get("verdict") == "PASS" and isinstance(generated_output, dict):
            await refresh_entrypoint(
                settings=settings, mission_id=mission.mission_id, metadata=metadata,
                output=generated_output, language=target_language,
            )
        gap_report = _run_gap_analysis_snapshot(
            mission_id=mission.mission_id,
            generated_output=generated_output,
            metadata=metadata,
            execution=execution,
            vis_qc_report=vis_qc_report,
        )
        metadata["gap_analysis_report"] = gap_report
        if (
            gap_report.get("verdict") == "FAIL"
            and not gap_report.get("passed")
            and not metadata.get("gap_sweep_repair_attempted")
            and isinstance(generated_output, dict)
            and str(generated_output.get("generated_code") or "").strip()
            and passed_execution(execution)
        ):
            generated_output, execution, gap_report = await _maybe_run_gap_sweep_repair(
                rt=rt,
                settings=settings,
                mission=mission,
                metadata=metadata,
                generated_output=generated_output,
                manifest=manifest,
                execution=execution,
                gap_report=gap_report,
                vis_qc_report=vis_qc_report,
                target_language=target_language,
            )
        counts = _dict_or_empty(gap_report.get("counts"))
        append_chain_event(
            metadata,
            event_type="MISSION_GAP_ANALYSIS_COMPLETED",
            agent_id="AGENT-59-INTEGRATION",
            details={
                "verdict": gap_report.get("verdict"),
                "blocking_count": counts.get("blocking", 0),
                "warning_count": counts.get("warnings", 0),
                "truncation_count": counts.get("truncation", 0),
                "cross_slice_count": counts.get("cross_slice_wiring", 0),
            },
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("post-build gap analysis failed for %s: %s", mission.mission_id, exc, exc_info=True)
        metadata["gap_analysis_report"] = {
            "schema_version": "gap_analysis_report.v1",
            "mission_id": mission.mission_id,
            "verdict": "ERROR",
            "passed": False,
            "error": f"{type(exc).__name__}: {exc}",
            "counts": {
                "blocking": 0,
                "warnings": 0,
                "truncation": 0,
                "cross_slice_wiring": 0,
            },
            "blocking_gaps": [],
            "repair_target_files": [],
        }

    return generated_output, execution
