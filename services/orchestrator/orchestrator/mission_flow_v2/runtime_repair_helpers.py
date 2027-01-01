"""Runtime QC test-triage, surgical self-repair loop, and PM blocker escalation helpers."""

from __future__ import annotations

import asyncio
import copy
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ..mission_flow import (
    append_chain_event,
    resolve_specialist_agent_id,
    with_chain_defaults,
)
from .base import (
    _data_classification_scope,
    _resolve_data_classification,
    _validate_agent_id,
)
from .runtime_qc_helpers import (
    _has_unconsumed_operator_decision,
    _mark_operator_decisions_consumed,
)

LOGGER = logging.getLogger(__name__)

_REPAIR_STABLE_KEYS: tuple[str, ...] = (
    "standards_dossier",
    "security_architecture_spec",
    "visual_design_brief",
    "audio_design_brief",
    "specialty_briefs",
)


def _rt() -> Any:
    """Resolve the live ``phases_runtime`` module so test monkeypatches apply."""
    from . import phases_runtime as mod

    return mod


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
    raw_contract = metadata.get("mission_contract")
    corrected = await rt.generate_integration_tests(
        mission_id=mission.mission_id,
        mission_context=rt._mission_context(mission, metadata),
        generated_output=generated_output,
        mission_contract=raw_contract if isinstance(raw_contract, dict) else {},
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
    res = await rt.run_runtime_qc(
        mission_id=mission.mission_id,
        generated_output=generated_output,
        testdata_manifest=manifest,
        integration_tests=corrected,
        language=target_language,
        settings=settings,
    )
    return dict(res) if isinstance(res, dict) else {}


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
            project_id=str(metadata.get("project_id") or "").strip() or None,
            tenant_id=str(metadata.get("tenant_id") or "").strip(),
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


@dataclass
class _RepairLoopState:
    rt: Any
    app: Any
    settings: Any
    mission: Any
    metadata: dict[str, Any]
    generated_output: dict[str, Any]
    manifest: dict[str, Any]
    execution: dict[str, Any]
    preservation_report: dict[str, Any] | None
    target_language: str
    enforcement_enabled: bool
    specialist_agent_id: str
    max_attempts: int
    operator_decisions: list[Any]
    has_fresh_decision: bool
    original_generated_output: dict[str, Any]
    original_execution: dict[str, Any]
    initial_error_count: int
    initial_file_count: int
    seen_signatures: list[str]
    persisted_sigs: list[str]
    previous_errors: list[str]
    best_error_count: int
    best_generated_output: dict[str, Any] | None = None
    best_execution: dict[str, Any] | None = None
    repair_attempts_run: int = 0
    repair_stop_reason: str = ""
    latest_research: dict[str, Any] | None = None


async def _research_qc_attempt(state: _RepairLoopState, attempt: int) -> bool:
    """Run blocker research for *attempt*; return False to stop loop for user input."""
    from ..llm_delegation.config import current_phase_category
    from ..rqca_repair import build_qc_research_dossier

    raw_triage = state.metadata.get("runtime_qc_triage")
    dossier = build_qc_research_dossier(
        execution=state.execution,
        generated_code=str(state.generated_output.get("generated_code") or ""),
        triage=raw_triage if isinstance(raw_triage, dict) else None,
        preservation_report=(
            state.preservation_report if isinstance(state.preservation_report, dict) else None
        ),
        previous_errors=state.previous_errors,
        operator_decisions=state.operator_decisions,
    )
    research_fn = getattr(state.rt._pkg(), "research_qc_blocker", None) or state.rt.research_qc_blocker
    raw_fc = state.metadata.get("feature_contract")
    raw_mc = state.metadata.get("mission_contract")
    try:
        diag_tok = current_phase_category.set("qc_diagnose")
        try:
            with _data_classification_scope(
                _resolve_data_classification(state.mission, state.metadata)
            ):
                state.latest_research = await research_fn(
                    mission_id=state.mission.mission_id,
                    language=state.target_language,
                    dossier=dossier,
                    feature_contract=raw_fc if isinstance(raw_fc, dict) else None,
                    mission_contract=raw_mc if isinstance(raw_mc, dict) else None,
                    attempt=attempt,
                    max_attempts=state.max_attempts,
                    operator_decisions=state.operator_decisions,
                )
        finally:
            current_phase_category.reset(diag_tok)
    except Exception as exc:
        LOGGER.warning(
            "runtime QC blocker research failed for %s: %s",
            state.mission.mission_id,
            exc,
            exc_info=True,
        )
        state.latest_research = None
    if not isinstance(state.latest_research, dict):
        return True
    state.metadata["runtime_qc_research"] = state.latest_research
    append_chain_event(
        state.metadata,
        event_type="MISSION_QC_BLOCKER_RESEARCHED",
        agent_id="AGENT-41-RQCA",
        details={
            "attempt": attempt,
            "needs_user_input": bool(state.latest_research.get("needs_user_input")),
            "blocker_category": state.latest_research.get("blocker_category"),
            "root_causes": (state.latest_research.get("root_causes") or [])[:4],
        },
    )
    if state.latest_research.get("needs_user_input") is True and not state.has_fresh_decision:
        state.repair_stop_reason = "needs_user_input"
        return False
    return True


async def _invoke_repair_codegen(
    state: _RepairLoopState, attempt: int, repair_context: dict[str, Any]
) -> dict[str, Any] | None:
    from ..llm_delegation.config import current_phase_category

    repair_ctx_payload: dict[str, Any] = {
        **state.rt._mission_context(state.mission, state.metadata),
        "feature_contract": state.metadata.get("feature_contract"),
        "specialist_plan": state.metadata.get("specialist_plan"),
        "runtime_qc_repair_context": repair_context,
    }
    for stable_key in _REPAIR_STABLE_KEYS:
        if isinstance(state.metadata.get(stable_key), dict):
            repair_ctx_payload[stable_key] = state.metadata[stable_key]
    await state.rt._attach_repair_playbooks(
        repair_ctx_payload,
        metadata=state.metadata,
        target_lang=state.target_language,
        error_text=str(state.execution.get("stderr_preview") or repair_context or ""),
        specialist_agent_id=state.specialist_agent_id,
    )
    raw_mc = state.metadata.get("mission_contract")
    try:
        rep_tok = current_phase_category.set("qc_repair")
        try:
            with _data_classification_scope(
                _resolve_data_classification(state.mission, state.metadata)
            ):
                repaired_output = await state.rt._pkg().generate_code_from_contract(
                    mission_context=repair_ctx_payload,
                    specialist_agent_id=state.specialist_agent_id,
                    mission_contract=raw_mc if isinstance(raw_mc, dict) else {},
                    logicnodes=[],
                    target_language=state.target_language,
                )
        finally:
            current_phase_category.reset(rep_tok)
    except Exception as exc:
        LOGGER.warning(
            "runtime QC self-repair attempt %d failed for %s: %s",
            attempt,
            state.mission.mission_id,
            exc,
            exc_info=True,
        )
        return None
    if not (
        isinstance(repaired_output, dict)
        and str(repaired_output.get("generated_code") or "").strip()
        and repaired_output.get("source") == "llm"
    ):
        return None
    return repaired_output


def _pick_preserved_filename(
    original_output: dict[str, Any], parsed_tree: list[dict[str, Any]]
) -> str:
    preserved = str(original_output.get("filename") or "").strip()
    if preserved:
        return preserved
    for item in parsed_tree:
        candidate = str(item.get("path") or "").strip()
        if candidate and not candidate.lower().endswith((".html", ".htm")):
            return candidate
    return ""


def _merge_repair_reply(
    original_output: dict[str, Any],
    current_code: str,
    repair_reply: dict[str, Any],
    repair_context: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from ..file_tree import parse_file_tree
    from ..rqca_repair import merge_repaired_files

    failing_files = repair_context.get("failing_files") or []
    fallback_target = (
        str(failing_files[0]).strip()
        if len(failing_files) == 1
        else (str(repair_reply.get("filename") or "").strip() or None)
    )
    orig_files = original_output.get("files")
    merged_code = merge_repaired_files(
        current_code,
        str(repair_reply.get("generated_code") or ""),
        original_files=orig_files if isinstance(orig_files, list) else None,
        fallback_target_path=fallback_target,
    )
    parsed_tree = parse_file_tree(merged_code)
    merged_output = dict(original_output)
    for field in ("source", "model_provider", "model", "llm_route", "generated_at", "encoding_trace"):
        if repair_reply.get(field) is not None:
            merged_output[field] = repair_reply[field]
    for field in ("dependencies", "usage_example", "provisioning_manifest"):
        if repair_reply.get(field):
            merged_output[field] = repair_reply[field]
    filename = _pick_preserved_filename(original_output, parsed_tree) or str(
        repair_reply.get("filename") or ""
    )
    if filename:
        merged_output["filename"] = filename
    merged_output["generated_code"] = merged_code
    merged_output["code"] = merged_code
    merged_output["code_length_chars"] = len(merged_code)
    if parsed_tree:
        merged_output["files"] = [
            {"path": item["path"], "content": item["content"]} for item in parsed_tree
        ]
        merged_output["file_count"] = len(parsed_tree)
    return merged_output, parsed_tree


async def _sync_and_reexport_repaired_artifact(
    state: _RepairLoopState, commit_message: str, error_label: str
) -> None:
    from ..workspace import sync_generated_output_to_workspace

    await asyncio.to_thread(
        sync_generated_output_to_workspace,
        state.mission.mission_id,
        state.metadata,
        state.generated_output,
        commit_message=commit_message,
        settings=state.settings,
    )
    if not callable(getattr(state.rt._pkg().storage, "upsert_build_artifact", None)):
        return
    try:
        mission_for_export = await asyncio.to_thread(
            state.rt._pkg().storage.update_mission_metadata,
            state.settings,
            state.mission.mission_id,
            state.metadata,
        ) or state.mission
        mission_for_export.metadata = state.metadata
        refreshed_mission = await state.rt._ensure_verified_build_artifact(
            app=state.app, settings=state.settings, mission=mission_for_export
        )
        if isinstance(getattr(refreshed_mission, "metadata", None), dict):
            state.metadata = with_chain_defaults(
                refreshed_mission.metadata, state.mission.requested_target_language
            )
    except Exception as exc:
        LOGGER.warning("%s for %s: %s", error_label, state.mission.mission_id, exc)


def _summarize_execution_error(execution: dict[str, Any] | None) -> str:
    if not isinstance(execution, dict):
        return ""
    for key in ("stderr_preview", "stdout_preview", "reason"):
        raw = str(execution.get(key) or "").strip()
        if raw:
            for line in raw.splitlines():
                cleaned = " ".join(line.strip().split())
                if cleaned:
                    return cleaned[:200]
    return ""


async def _emit_runtime_qc_live_milestone(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    metadata: dict[str, Any],
    event_type: str,
    agent_id: str,
    status: str = "RUNNING",
    mode: str = "runtime_qc",
    summary: str = "",
    target_files: list[str] | None = None,
    attempt: int | None = None,
    max_attempts: int | None = None,
    error_count: int | None = None,
    extra_details: dict[str, Any] | None = None,
) -> None:
    """Persist live Runtime QC progress across chain_trace, live_execution, and audit events."""
    files = [str(f) for f in (target_files or []) if str(f).strip()]
    details: dict[str, Any] = {
        "phase": "runtime_qc",
        "mode": mode,
        "status": status,
        **({"message": summary[:240]} if summary else {}),
        **({"attempt": attempt} if attempt is not None else {}),
        **({"max_attempts": max_attempts} if max_attempts is not None else {}),
        **({"error_count": error_count} if error_count is not None else {}),
        **({"target_files": files[:8]} if files else {}),
        **(extra_details or {}),
    }
    append_chain_event(metadata, event_type=event_type, agent_id=agent_id, details=details)
    files_total = len(files) if files else 1
    files_completed = files_total if status in {"SUCCESS", "PASS", "PASSED", "COMPLETED"} else 0
    slice_label = (
        f"Runtime QC repair {attempt}/{max_attempts}"
        if attempt is not None and max_attempts is not None
        else (summary[:80] if summary else "Runtime QC verification")
    )
    live_exec: dict[str, Any] = {
        "phase": "runtime_qc",
        "slice_id": "runtime-qc" if attempt is None else f"runtime-qc-repair-{attempt}",
        "slice_title": slice_label,
        "files_total": files_total,
        "files_completed": files_completed,
        "files_remaining": max(0, files_total - files_completed),
        "current_files": files[:6],
        "mode": mode,
        "status": status,
        "active_workers": 1 if status in {"RUNNING", "STARTED", "IN_PROGRESS"} else 0,
        "max_workers": 1,
        "active_agents": [agent_id],
        "agent_id": agent_id,
        "retry_count": int(attempt or 0),
        "attempt": attempt,
        "max_attempts": max_attempts,
        "error_count": error_count,
        "summary": summary[:240],
        "last_activity_at": datetime.now(UTC).isoformat(),
    }
    metadata["live_execution"] = live_exec
    patch: dict[str, Any] = {
        "live_execution": live_exec,
        "chain_trace": metadata.get("chain_trace"),
        "last_chain_event_type": metadata.get("last_chain_event_type"),
        "last_chain_event_at": metadata.get("last_chain_event_at"),
    }
    merge_fn = getattr(_rt()._pkg().storage, "merge_mission_metadata_fields", None)
    if callable(merge_fn) and settings is not None:
        try:
            await asyncio.to_thread(merge_fn, settings, mission.mission_id, patch)
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug(
                "runtime QC live_execution persist skipped for %s: %s",
                mission.mission_id,
                exc,
            )
    try:
        from ..audit_events import record_support_agent_action

        await record_support_agent_action(
            app,
            mission_id=mission.mission_id,
            mission=mission,
            agent_id=agent_id,
            event_type=event_type,
            status=status,
            payload_summary=details,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug(
            "runtime QC audit action skipped for %s (%s): %s",
            mission.mission_id,
            event_type,
            exc,
        )


async def _evaluate_repair_attempt(
    state: _RepairLoopState, attempt: int, parsed_tree: list[dict[str, Any]]
) -> bool:
    """Run QC + preservation check on the repaired output; return False to break loop."""
    from ..rqca_repair import execution_error_count, is_duplicate_error_signature

    await state.rt._ensure_workspace_dependencies_provisioned(
        metadata=state.metadata,
        generated_output=state.generated_output,
        manifest=state.manifest,
        mission_id=state.mission.mission_id,
        target_language=state.target_language,
        settings=state.settings,
    )
    await _emit_runtime_qc_live_milestone(
        app=state.app,
        settings=state.settings,
        mission=state.mission,
        metadata=state.metadata,
        event_type="MISSION_RUNTIME_QC_VERIFY_STARTED",
        agent_id="AGENT-41-RQCA",
        status="RUNNING",
        mode="runtime_qc_verify",
        attempt=attempt,
        max_attempts=state.max_attempts,
        summary=f"Sandbox re-verification started for repair pass {attempt}/{state.max_attempts}",
    )
    raw_tests = state.metadata.get("integration_tests")
    execution = await state.rt.run_runtime_qc(
        mission_id=state.mission.mission_id,
        generated_output=state.generated_output,
        testdata_manifest=state.manifest,
        integration_tests=raw_tests if isinstance(raw_tests, dict) else None,
        language=state.target_language,
        settings=state.settings,
    )
    if (
        execution.get("verdict") == "FAIL"
        and execution.get("verified_scope_detail") == "tests"
        and not state.metadata.get("runtime_qc_triage")
    ):
        execution = await state.rt._retry_with_corrected_tests(
            mission=state.mission,
            metadata=state.metadata,
            generated_output=state.generated_output,
            manifest=state.manifest,
            execution=execution,
            target_language=state.target_language,
            settings=state.settings,
        )
    if (
        execution.get("verdict") == "PASS"
        and isinstance(state.preservation_report, dict)
        and state.preservation_report.get("verdict") == "REGRESSED"
    ):
        from ..workspace import sync_generated_output_to_workspace

        await asyncio.to_thread(
            sync_generated_output_to_workspace,
            state.mission.mission_id,
            state.metadata,
            state.generated_output,
            commit_message=f"mission {state.mission.mission_id}: rqca repair attempt {attempt}",
            settings=state.settings,
        )
        state.preservation_report = await state.rt._evaluate_workspace_preservation(
            metadata=state.metadata,
            settings=state.settings,
            enforcement_enabled=state.enforcement_enabled,
        )
        if (
            isinstance(state.preservation_report, dict)
            and state.preservation_report.get("verdict") == "REGRESSED"
        ):
            execution = {
                **execution,
                "verdict": "FAIL",
                "exit_code": state.preservation_report.get("exit_code") or 1,
                "stderr_preview": (
                    f"Baseline regression in: {', '.join(state.preservation_report.get('regressed_tests') or [])}\n"
                    + str(
                        state.preservation_report.get("stderr_preview")
                        or state.preservation_report.get("stdout_preview")
                        or ""
                    )
                )[:4000],
            }
    state.execution = execution
    if execution.get("verdict") == "PASS":
        state.repair_stop_reason = "passed"
        await _emit_runtime_qc_live_milestone(
            app=state.app,
            settings=state.settings,
            mission=state.mission,
            metadata=state.metadata,
            event_type="MISSION_RUNTIME_QC_VERIFY_COMPLETE",
            agent_id="AGENT-41-RQCA",
            status="SUCCESS",
            mode="runtime_qc_verify",
            attempt=attempt,
            max_attempts=state.max_attempts,
            error_count=0,
            summary=f"Repair pass {attempt}/{state.max_attempts} passed sandbox verification",
        )
        return False
    if execution.get("verdict") != "FAIL":
        verdict = str(execution.get("verdict") or "non_fail").lower()
        state.repair_stop_reason = verdict
        await _emit_runtime_qc_live_milestone(
            app=state.app,
            settings=state.settings,
            mission=state.mission,
            metadata=state.metadata,
            event_type="MISSION_RUNTIME_QC_VERIFY_COMPLETE",
            agent_id="AGENT-41-RQCA",
            status="BLOCKED",
            mode="runtime_qc_verify",
            attempt=attempt,
            max_attempts=state.max_attempts,
            summary=f"Repair pass {attempt}/{state.max_attempts} stopped: {verdict}",
        )
        return False

    attempt_error_count = execution_error_count(execution)
    first_err = _summarize_execution_error(execution)
    await _emit_runtime_qc_live_milestone(
        app=state.app,
        settings=state.settings,
        mission=state.mission,
        metadata=state.metadata,
        event_type="MISSION_RUNTIME_QC_VERIFY_COMPLETE",
        agent_id="AGENT-41-RQCA",
        status="WARNING",
        mode="runtime_qc_verify",
        attempt=attempt,
        max_attempts=state.max_attempts,
        error_count=attempt_error_count,
        summary=(
            f"Repair pass {attempt}/{state.max_attempts}: {attempt_error_count} error(s) remaining"
            + (f" ({first_err})" if first_err else "")
        ),
    )
    if (
        parsed_tree
        and len(parsed_tree) >= state.initial_file_count
        and attempt_error_count < state.best_error_count
    ):
        state.best_error_count = attempt_error_count
        state.best_generated_output = copy.deepcopy(state.generated_output)
        state.best_execution = copy.deepcopy(execution)

    is_dup, next_sig = is_duplicate_error_signature(
        str(execution.get("stderr_preview") or ""),
        str(execution.get("stdout_preview") or ""),
        state.seen_signatures,
        exit_code=execution.get("exit_code"),
    )
    state.seen_signatures.append(next_sig)
    if is_dup:
        state.repair_stop_reason = "duplicate_error_signature"
        return False
    return True


async def _finalize_repair_outcome(state: _RepairLoopState) -> None:
    repair_rolled_back = False
    repair_partial_progress = False
    repair_error_count_after = state.initial_error_count
    if state.execution.get("verdict") != "PASS":
        if state.best_generated_output is not None and state.best_error_count < state.initial_error_count:
            state.generated_output = state.best_generated_output
            state.metadata["generated_output"] = state.generated_output
            state.execution = state.best_execution or state.execution
            repair_partial_progress = True
            repair_error_count_after = state.best_error_count
            state.metadata.pop("equivalence_report", None)
            state.metadata.pop("security_compliance_report", None)
            await _sync_and_reexport_repaired_artifact(
                state,
                f"mission {state.mission.mission_id}: rqca partial repair "
                f"({state.initial_error_count}->{state.best_error_count} errors)",
                "failed to re-export partially repaired artifact",
            )
        else:
            state.generated_output = copy.deepcopy(state.original_generated_output)
            state.metadata["generated_output"] = state.generated_output
            state.execution = copy.deepcopy(state.original_execution)
            repair_rolled_back = state.repair_attempts_run > 0
            if repair_rolled_back:
                try:
                    from ..workspace import sync_generated_output_to_workspace

                    await asyncio.to_thread(
                        sync_generated_output_to_workspace,
                        state.mission.mission_id,
                        state.metadata,
                        state.original_generated_output,
                        commit_message=f"mission {state.mission.mission_id}: rollback failed rqca repair",
                        settings=state.settings,
                    )
                except Exception as exc:  # noqa: BLE001
                    LOGGER.warning(
                        "failed to re-sync workspace on RQCA repair rollback for %s: %s",
                        state.mission.mission_id,
                        exc,
                    )
    elif state.repair_attempts_run > 0:
        repair_error_count_after = 0
        _mark_operator_decisions_consumed(state.metadata)
        state.metadata.pop("runtime_qc_max_attempts_override", None)
        existing_resolution = state.metadata.get("qc_blocker_resolution")
        if isinstance(existing_resolution, dict):
            state.metadata["qc_blocker_resolution"] = {
                **existing_resolution,
                "status": "resolved",
                "awaiting_user_decision": False,
                "resolved_at": datetime.now(UTC).isoformat(),
            }
        state.metadata.pop("equivalence_report", None)
        state.metadata.pop("security_compliance_report", None)
        await _sync_and_reexport_repaired_artifact(
            state,
            f"mission {state.mission.mission_id}: rqca surgical repair",
            "failed to re-export repaired artifact",
        )
        state.preservation_report = await state.rt._evaluate_workspace_preservation(
            metadata=state.metadata,
            settings=state.settings,
            enforcement_enabled=state.enforcement_enabled,
        )

    state.metadata["runtime_qc_seen_signatures"] = list(
        dict.fromkeys([*state.persisted_sigs, *state.seen_signatures])
    )[-20:]
    state.metadata["runtime_qc_repair_attempts"] = state.repair_attempts_run
    if state.repair_attempts_run > 0:
        state.execution = {
            **state.execution,
            "repair_attempted": True,
            "repair_attempts": state.repair_attempts_run,
            "repair_succeeded": state.execution.get("verdict") == "PASS",
            "repair_rolled_back": repair_rolled_back,
            "repair_partial_progress": repair_partial_progress,
            "repair_error_count_before": state.initial_error_count,
            "repair_error_count_after": repair_error_count_after,
            "repair_stop_reason": state.repair_stop_reason or "max_attempts_reached",
        }
        stop_reason = state.execution["repair_stop_reason"]
        succeeded = state.execution.get("verdict") == "PASS"
        outcome_label = (
            "passed"
            if succeeded
            else (
                "rolled back"
                if repair_rolled_back
                else (
                    "spend-cap reached"
                    if stop_reason == "spend_cap_reached" or state.metadata.get("spend_cap_hit")
                    else (
                        f"partial progress ({state.initial_error_count}->{repair_error_count_after} errors)"
                        if repair_partial_progress
                        else stop_reason
                    )
                )
            )
        )
        await _emit_runtime_qc_live_milestone(
            app=state.app,
            settings=state.settings,
            mission=state.mission,
            metadata=state.metadata,
            event_type="MISSION_RUNTIME_QC_REPAIRED",
            agent_id=state.specialist_agent_id,
            status="SUCCESS" if succeeded else ("WARNING" if repair_partial_progress else "FAILED"),
            mode="runtime_qc_repair",
            attempt=state.repair_attempts_run,
            max_attempts=state.max_attempts,
            error_count=repair_error_count_after,
            summary=f"Runtime QC repair finished after {state.repair_attempts_run}/{state.max_attempts} pass(es): {outcome_label}",
            extra_details={
                "repair_succeeded": succeeded,
                "repair_rolled_back": repair_rolled_back,
                "repair_attempts": state.repair_attempts_run,
                "repair_stop_reason": stop_reason,
                "execution_verdict": state.execution.get("verdict"),
            },
        )
    else:
        state.execution = {
            **state.execution,
            "repair_attempted": True,
            "repair_attempts": 0,
            "repair_succeeded": False,
            "repair_stop_reason": state.repair_stop_reason or "llm_unavailable",
        }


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
    from ..rqca_repair import (
        build_surgical_repair_context,
        execution_error_count,
        is_duplicate_error_signature,
    )

    metadata["runtime_qc_repair_attempted"] = True
    raw_decisions = metadata.get("qc_operator_decisions")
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
    original_output = copy.deepcopy(generated_output)
    original_execution = copy.deepcopy(execution)
    initial_errors = execution_error_count(original_execution)
    state = _RepairLoopState(
        rt=_rt(),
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
        specialist_agent_id=_validate_agent_id(
            metadata.get("assigned_specialist_agent_id"),
            fallback=resolve_specialist_agent_id(target_language),
        ),
        max_attempts=max(
            1,
            int(
                metadata.get("runtime_qc_max_attempts_override")
                or getattr(settings, "runtime_qc_max_repair_attempts", 4)
                or 4
            ),
        ),
        operator_decisions=raw_decisions if isinstance(raw_decisions, list) else [],
        has_fresh_decision=has_fresh_decision,
        original_generated_output=original_output,
        original_execution=original_execution,
        initial_error_count=initial_errors,
        initial_file_count=len(parse_file_tree(str(original_output.get("generated_code") or ""))),
        seen_signatures=seen_signatures,
        persisted_sigs=persisted_sigs,
        previous_errors=[],
        best_error_count=initial_errors,
    )

    for attempt in range(1, state.max_attempts + 1):
        if not await _research_qc_attempt(state, attempt):
            break
        current_code = str(state.generated_output.get("generated_code") or "")
        repair_context = build_surgical_repair_context(
            execution=state.execution,
            generated_code=current_code,
            attempt=attempt,
            max_attempts=state.max_attempts,
            previous_errors=state.previous_errors,
            research_diagnosis=state.latest_research,
            operator_decisions=state.operator_decisions,
        )
        state.previous_errors.append(str(state.execution.get("stderr_preview") or "")[:300])
        target_files = [str(f) for f in (repair_context.get("failing_files") or []) if str(f).strip()]
        await _emit_runtime_qc_live_milestone(
            app=state.app,
            settings=state.settings,
            mission=state.mission,
            metadata=state.metadata,
            event_type="MISSION_RUNTIME_QC_REPAIR_STARTED",
            agent_id=state.specialist_agent_id,
            status="RUNNING",
            mode="runtime_qc_repair",
            attempt=attempt,
            max_attempts=state.max_attempts,
            target_files=target_files,
            error_count=execution_error_count(state.execution),
            summary=(
                f"Repair pass {attempt}/{state.max_attempts} started by {state.specialist_agent_id}"
                + (f" ({', '.join(target_files[:3])})" if target_files else "")
            ),
        )
        repair_reply = await _invoke_repair_codegen(state, attempt, repair_context)
        if repair_reply is None:
            state.repair_stop_reason = "llm_unavailable"
            break
        state.repair_attempts_run = attempt
        merged_output, parsed_tree = _merge_repair_reply(
            state.original_generated_output, current_code, repair_reply, repair_context
        )
        state.generated_output = merged_output
        state.metadata["generated_output"] = merged_output
        if not await _evaluate_repair_attempt(state, attempt, parsed_tree):
            break

    await _finalize_repair_outcome(state)
    return state.metadata, state.generated_output, state.execution, state.preservation_report
