"""Runtime QC policy, preservation, spend-cap, skip, provisioning, and gap-sweep helpers."""

from __future__ import annotations

import asyncio
import copy
import importlib
import inspect
import logging
from typing import Any

from ..mission_flow import append_chain_event, resolve_specialist_agent_id
from ..rqca_agent import RQCA_HARNESS_VERSION
from .base import _chain_event_exists, _setting_bool, _validate_agent_id

LOGGER = logging.getLogger(__name__)


def _rt() -> Any:
    """Resolve the live ``phases_runtime`` module so test monkeypatches apply."""
    return importlib.import_module(f"{__package__}.phases_runtime")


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
    updated = await asyncio.to_thread(
        rt._pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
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
    ready = not (
        _setting_bool(settings, "rqca_enforcement_enabled", False)
        and reason == "RQCA disabled"
    )
    return updated or mission, ready, runtime_qc_report


def _requalify_runtime_qc(metadata: dict[str, Any], stale: dict[str, Any]) -> None:
    """Discard QC evidence produced by an older harness so it is rebuilt."""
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
    vis_qc_report = (
        metadata.get("visual_qc_report")
        if isinstance(metadata.get("visual_qc_report"), dict)
        else None
    )
    if isinstance(vis_qc_report, dict) and vis_qc_report.get("capture_mode") == "chromium_live":
        vis_metrics = (
            vis_qc_report.get("metrics")
            if isinstance(vis_qc_report.get("metrics"), dict)
            else {}
        )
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

    try:
        from ..entrypoint_sweep import run_non_ui_entrypoint_sweep
        from ..visual_qc import _find_browser_page_in_output

        if (
            execution.get("verdict") == "PASS"
            and isinstance(generated_output, dict)
            and _find_browser_page_in_output(generated_output) is None
            and _setting_bool(settings, "entrypoint_sweep_enabled", True)
        ):
            entry_sweep = await run_non_ui_entrypoint_sweep(
                mission_id=mission.mission_id,
                generated_output=generated_output,
                language=target_language,
                settings=settings,
            )
            if isinstance(entry_sweep, dict) and str(entry_sweep.get("verdict") or "").upper() != "SKIPPED":
                metadata["entrypoint_sweep_report"] = entry_sweep
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "non-UI entrypoint sweep failed for %s: %s",
            mission.mission_id,
            exc,
            exc_info=True,
        )

    try:
        from ..file_tree import parse_file_tree
        from ..gap_analysis import run_post_build_gap_analysis
        from ..llm_delegation.config import current_phase_category
        from ..rqca_repair import merge_repaired_files

        gap_report = run_post_build_gap_analysis(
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
            visual_qc_report=vis_qc_report,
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
        metadata["gap_analysis_report"] = gap_report

        if (
            not gap_report.get("passed")
            and not metadata.get("gap_sweep_repair_attempted")
            and isinstance(generated_output, dict)
            and str(generated_output.get("generated_code") or "").strip()
            and execution.get("verdict") == "PASS"
        ):
            metadata["gap_sweep_repair_attempted"] = True
            gap_orig_output = copy.deepcopy(generated_output)
            gap_current_code = str(generated_output.get("generated_code") or "")
            gap_specialist = _validate_agent_id(
                metadata.get("assigned_specialist_agent_id"),
                fallback=resolve_specialist_agent_id(target_language),
            )
            gap_targets = list(gap_report.get("repair_target_files") or [])
            gap_fallback = gap_targets[0] if len(gap_targets) == 1 else None
            gap_tok = current_phase_category.set("gap_sweep_repair")
            try:
                gap_repaired = await rt._pkg().generate_code_from_contract(
                    mission_context={
                        **rt._mission_context(mission, metadata),
                        "feature_contract": metadata.get("feature_contract"),
                        "specialist_plan": metadata.get("specialist_plan"),
                        "gap_sweep_repair_context": {
                            "blocking_gaps": list(gap_report.get("blocking_gaps") or [])[:12],
                            "repair_target_files": gap_targets[:12],
                            "error_sweep_report": metadata.get("error_sweep_report"),
                            "entrypoint_sweep_report": metadata.get("entrypoint_sweep_report"),
                        },
                    },
                    specialist_agent_id=gap_specialist,
                    mission_contract=(
                        metadata.get("mission_contract")
                        if isinstance(metadata.get("mission_contract"), dict)
                        else {}
                    ),
                    logicnodes=[],
                    target_language=target_language,
                )
            except Exception as exc:  # noqa: BLE001
                LOGGER.warning(
                    "gap/sweep repair failed for %s: %s",
                    mission.mission_id,
                    exc,
                    exc_info=True,
                )
                gap_repaired = None
            finally:
                current_phase_category.reset(gap_tok)

            if isinstance(gap_repaired, dict) and str(gap_repaired.get("generated_code") or "").strip():
                gap_merged = merge_repaired_files(
                    gap_current_code,
                    str(gap_repaired.get("generated_code") or ""),
                    original_files=(
                        gap_orig_output.get("files")
                        if isinstance(gap_orig_output.get("files"), list)
                        else None
                    ),
                    fallback_target_path=gap_fallback,
                )
                gap_candidate = dict(gap_orig_output)
                gap_candidate["generated_code"] = gap_merged
                gap_candidate["code"] = gap_merged
                gap_candidate["code_length_chars"] = len(gap_merged)
                gap_tree = parse_file_tree(gap_merged)
                if gap_tree:
                    gap_candidate["files"] = [
                        {"path": item["path"], "content": item["content"]}
                        for item in gap_tree
                    ]
                    gap_candidate["file_count"] = len(gap_tree)
                gap_recheck = await rt.run_runtime_qc(
                    mission_id=mission.mission_id,
                    generated_output=gap_candidate,
                    testdata_manifest=manifest,
                    integration_tests=(
                        metadata.get("integration_tests")
                        if isinstance(metadata.get("integration_tests"), dict)
                        else None
                    ),
                    language=target_language,
                    settings=settings,
                )
                if gap_recheck.get("verdict") == "FAIL":
                    generated_output = gap_orig_output
                    metadata["generated_output"] = gap_orig_output
                    metadata["gap_sweep_repair_rolled_back"] = True
                else:
                    generated_output = gap_candidate
                    metadata["generated_output"] = gap_candidate
                    metadata["gap_sweep_repair_rolled_back"] = False
                    execution = gap_recheck
                    gap_report = run_post_build_gap_analysis(
                        mission_id=mission.mission_id,
                        generated_output=gap_candidate,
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
                        visual_qc_report=vis_qc_report,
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
                    metadata["gap_analysis_report"] = gap_report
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

        append_chain_event(
            metadata,
            event_type="MISSION_GAP_ANALYSIS_COMPLETED",
            agent_id="AGENT-59-INTEGRATION",
            details={
                "verdict": gap_report.get("verdict"),
                "blocking_count": (gap_report.get("counts") or {}).get("blocking", 0),
                "warning_count": (gap_report.get("counts") or {}).get("warnings", 0),
                "truncation_count": (gap_report.get("counts") or {}).get("truncation", 0),
                "cross_slice_count": (gap_report.get("counts") or {}).get("cross_slice_wiring", 0),
            },
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "post-build gap analysis failed for %s: %s",
            mission.mission_id,
            exc,
            exc_info=True,
        )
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
