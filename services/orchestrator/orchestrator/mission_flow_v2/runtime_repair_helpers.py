"""Runtime QC test-triage, surgical self-repair loop, and PM blocker escalation helpers."""

from __future__ import annotations

import asyncio
import copy
import importlib
import logging
import re
from datetime import UTC, datetime
from typing import Any

from ..mission_flow import (
    append_chain_event,
    resolve_specialist_agent_id,
    with_chain_defaults,
)
from .base import _validate_agent_id
from .runtime_qc_helpers import (
    _has_unconsumed_operator_decision,
    _mark_operator_decisions_consumed,
)

LOGGER = logging.getLogger(__name__)


def _rt() -> Any:
    """Resolve the live ``phases_runtime`` module so test monkeypatches apply."""
    return importlib.import_module(f"{__package__}.phases_runtime")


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

    A triage that blames ``test`` or ``both`` gets the Tester one corrected
    attempt before/between code repairs; otherwise nothing changes.
    Runs at most once per mission.
    """
    rt = _rt()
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
    triage = await rt.triage_test_failure(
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
    corrected = await rt.generate_integration_tests(
        mission_id=mission.mission_id,
        mission_context=rt._mission_context(mission, metadata),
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
    return await rt.run_runtime_qc(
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


async def _run_runtime_qc_repair_loop(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    generated_output: dict[str, Any],
    manifest: dict[str, Any],
    execution: dict[str, Any],
    preservation_report: dict[str, Any] | None,
    target_language: str,
    enforcement_enabled: bool,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any] | None]:
    """Run bounded multi-turn surgical repair with blocker research and monotonic retention."""
    from ..file_tree import parse_file_tree
    from ..llm_delegation.config import current_phase_category
    from ..rqca_repair import (
        build_qc_research_dossier,
        build_surgical_repair_context,
        execution_error_count,
        is_duplicate_error_signature,
        merge_repaired_files,
    )

    rt = _rt()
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
    research_fn = getattr(rt._pkg(), "research_qc_blocker", None) or rt.research_qc_blocker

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
            diag_tok = current_phase_category.set("qc_diagnose")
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
                current_phase_category.reset(diag_tok)
        except Exception as exc:
            LOGGER.warning(
                "runtime QC blocker research failed for %s: %s",
                mission.mission_id,
                exc,
                exc_info=True,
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
            repair_ctx_payload: dict[str, Any] = {
                **rt._mission_context(mission, metadata),
                "feature_contract": metadata.get("feature_contract"),
                "specialist_plan": metadata.get("specialist_plan"),
                "runtime_qc_repair_context": repair_context,
            }
            for stable_key in (
                "standards_dossier",
                "security_architecture_spec",
                "visual_design_brief",
                "audio_design_brief",
                "specialty_briefs",
            ):
                if isinstance(metadata.get(stable_key), dict):
                    repair_ctx_payload[stable_key] = metadata[stable_key]
            await rt._attach_repair_playbooks(
                repair_ctx_payload,
                metadata=metadata,
                target_lang=target_language,
                error_text=str(execution.get("stderr_preview") or repair_context or ""),
                specialist_agent_id=specialist_agent_id,
            )
            rep_tok = current_phase_category.set("qc_repair")
            try:
                repaired_output = await rt._pkg().generate_code_from_contract(
                    mission_context=repair_ctx_payload,
                    specialist_agent_id=specialist_agent_id,
                    mission_contract=metadata.get("mission_contract")
                    if isinstance(metadata.get("mission_contract"), dict)
                    else {},
                    logicnodes=[],
                    target_language=target_language,
                )
            finally:
                current_phase_category.reset(rep_tok)
        except Exception as exc:
            LOGGER.warning(
                "runtime QC self-repair attempt %d failed for %s: %s",
                attempt,
                mission.mission_id,
                exc,
                exc_info=True,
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
        failing_files = repair_context.get("failing_files") or []
        fallback_target = (
            str(failing_files[0]).strip()
            if len(failing_files) == 1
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
            fallback_target_path=fallback_target,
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

        await rt._ensure_workspace_dependencies_provisioned(
            metadata=metadata,
            generated_output=generated_output,
            manifest=manifest,
            mission_id=mission.mission_id,
            target_language=target_language,
            settings=settings,
        )

        execution = await rt.run_runtime_qc(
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
            execution = await rt._retry_with_corrected_tests(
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
            preservation_report = await rt._evaluate_workspace_preservation(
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
            if callable(getattr(rt._pkg().storage, "upsert_build_artifact", None)):
                try:
                    mission_for_export = await asyncio.to_thread(
                        rt._pkg().storage.update_mission_metadata,
                        settings,
                        mission.mission_id,
                        metadata,
                    ) or mission
                    mission_for_export.metadata = metadata
                    refreshed_mission = await rt._ensure_verified_build_artifact(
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
        if callable(getattr(rt._pkg().storage, "upsert_build_artifact", None)):
            try:
                mission_for_export = await asyncio.to_thread(
                    rt._pkg().storage.update_mission_metadata,
                    settings,
                    mission.mission_id,
                    metadata,
                ) or mission
                mission_for_export.metadata = metadata
                refreshed_mission = await rt._ensure_verified_build_artifact(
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
        preservation_report = await rt._evaluate_workspace_preservation(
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
    return metadata, generated_output, execution, preservation_report

