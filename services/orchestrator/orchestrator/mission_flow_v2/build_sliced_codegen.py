"""Topological sliced specialist codegen driver with parallel per-file recovery."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from .base import _mission_context
from .build_wave_gates import _reconcile_missing_html_assets, _run_wave_ts_gate

LOGGER = logging.getLogger(__name__)

_STABLE_BRIEF_KEYS: tuple[str, ...] = (
    "standards_dossier",
    "security_architecture_spec",
    "visual_design_brief",
    "audio_design_brief",
    "specialty_briefs",
    "pod_e_analysis",
)


def _pb() -> Any:
    """Resolve the live ``phases_build`` module so test monkeypatches apply."""
    from . import phases_build as mod

    return mod


def _max_slice_workers(settings: Any) -> int:
    return max(1, min(6, int(getattr(settings, "max_parallel_slice_workers", 3) or 1)))


@dataclass
class _SlicedRunState:
    pb: Any
    mission: Any
    mission_id: str
    metadata: dict[str, Any]
    settings: Any
    mission_contract: dict[str, Any]
    normalized_plan: dict[str, Any]
    specialist_agent_id: str
    target_lang: str
    port_source_logicnodes: Any
    aim_summary: dict[str, Any] | None
    knowledge_context: str | None
    knowledge_pack_block: str
    mission_codegen_thinking_level: str
    last_slice_output: dict[str, Any] = field(default_factory=dict)
    all_slice_files: dict[str, str] = field(default_factory=dict)
    state_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    app: Any = None


async def _persist_live_execution(
    state: _SlicedRunState,
    *,
    slice_spec: dict[str, Any],
    files_total: int,
    files_completed: int,
    current_files: list[str],
    mode: str,
    active_workers: int,
    retry_count: int = 0,
    last_file: str | None = None,
    avg_s_per_file: float | None = None,
) -> None:
    remaining = max(0, files_total - files_completed)
    est_rem = (
        int(round(remaining * avg_s_per_file / max(1, active_workers)))
        if avg_s_per_file
        else None
    )
    workers = max(1, int(active_workers))
    live_exec = {
        "slice_id": str(slice_spec.get("id") or ""),
        "slice_title": str(slice_spec.get("title") or slice_spec.get("id") or ""),
        "files_total": files_total,
        "files_completed": files_completed,
        "files_remaining": remaining,
        "current_files": list(current_files)[:6],
        "mode": mode,
        "active_workers": workers,
        "max_workers": _max_slice_workers(state.settings),
        "active_agents": [state.specialist_agent_id] * workers,
        "retry_count": retry_count,
        "last_file_completed": last_file,
        "last_activity_at": datetime.now(UTC).isoformat(),
        "avg_seconds_per_file": round(avg_s_per_file, 1) if avg_s_per_file else None,
        "estimated_remaining_seconds": est_rem,
    }
    async with state.state_lock:
        state.metadata["live_execution"] = live_exec
        patch: dict[str, Any] = {"live_execution": live_exec}
        if "file_promotion_states" in state.metadata:
            patch["file_promotion_states"] = dict(state.metadata["file_promotion_states"])
            patch["file_promotion_summary"] = dict(state.metadata["file_promotion_summary"])
    try:
        await asyncio.to_thread(
            state.pb._pkg().storage.merge_mission_metadata_fields,
            state.settings,
            state.mission_id,
            patch,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("live_execution persist skipped for %s: %s", state.mission_id, exc)


def _build_slice_context(
    state: _SlicedRunState,
    *,
    slice_spec: dict[str, Any],
    context_pack: dict[str, Any],
    metadata: dict[str, Any],
    prior_files: dict[str, str] | None,
) -> dict[str, Any]:
    slice_ctx: dict[str, Any] = {
        **_mission_context(state.mission, metadata),
        "feature_contract": metadata.get("feature_contract"),
        "mission_contract": state.mission_contract,
        "specialist_plan": state.normalized_plan,
        "active_slice": slice_spec,
        "context_pack": context_pack,
    }
    src_bundle = str(metadata.get("source_code") or "")
    if src_bundle.strip() and len(src_bundle) <= 32_000:
        slice_ctx["imported_source_code"] = src_bundle
    if prior_files:
        slice_ctx["slice_files_already_written"] = {
            path: content[:12000] for path, content in prior_files.items()
        }
    if state.all_slice_files:
        slice_ctx["files_from_earlier_slices"] = state.pb._earlier_slice_files_for_prompt(
            state.all_slice_files, exclude=set(slice_spec.get("files") or [])
        )
    if state.aim_summary:
        slice_ctx["application_intelligence_map"] = state.aim_summary
    if state.knowledge_context:
        slice_ctx["knowledge_context"] = state.knowledge_context
    if state.knowledge_pack_block:
        slice_ctx["knowledge_pack_block"] = state.knowledge_pack_block
    if state.port_source_logicnodes:
        slice_ctx["port_source_logicnodes"] = state.port_source_logicnodes
        slice_ctx["port_source_language"] = metadata.get("port_source_language", "")
        slice_ctx["port_target_language"] = metadata.get("port_target_language", "")
    for stable_key in _STABLE_BRIEF_KEYS:
        if isinstance(metadata.get(stable_key), dict):
            slice_ctx[stable_key] = metadata[stable_key]
    return slice_ctx


def _parse_slice_output(
    *,
    pb: Any,
    target_lang: str,
    slice_expected: list[str],
    output: dict[str, Any],
) -> dict[str, str]:
    from ..context_pack import parse_file_bundle
    from ..workspace import _is_synthetic_generated_placeholder

    code_text = str(output.get("code") or output.get("generated_code") or "")
    parsed_entries = parse_file_bundle(code_text) if code_text else []
    parsed: dict[str, str] = {}
    if isinstance(parsed_entries, dict):
        parsed = {str(k): str(v) for k, v in parsed_entries.items()}
    elif isinstance(parsed_entries, list):
        for entry in parsed_entries:
            if isinstance(entry, dict) and entry.get("path") and entry.get("content") is not None:
                parsed[str(entry["path"])] = str(entry["content"])
    if parsed and (
        bool(slice_expected) or any(not _is_synthetic_generated_placeholder(p) for p in parsed)
    ):
        parsed = {p: c for p, c in parsed.items() if not _is_synthetic_generated_placeholder(p)}
    if list(parsed) == ["inline_source.txt"]:
        parsed = {}
    if parsed or not code_text or len(slice_expected) > 1:
        return parsed
    raw_out_filename = str(output.get("filename") or "").strip()
    if raw_out_filename and _is_synthetic_generated_placeholder(raw_out_filename):
        raw_out_filename = ""
    fallback_name = (
        slice_expected[0]
        if len(slice_expected) == 1
        else (raw_out_filename or pb._default_entry_filename(target_lang))
    )
    if _is_synthetic_generated_placeholder(fallback_name):
        return {}
    return {fallback_name: code_text}


async def _generate_slice_files(
    state: _SlicedRunState,
    slice_spec: dict[str, Any],
    context_pack: dict[str, Any],
    metadata: dict[str, Any],
    prior_files: dict[str, str] | None = None,
    task_kind: str = "codegen",
) -> tuple[dict[str, str], dict[str, Any]]:
    from ..llm_delegation.config import (
        current_phase_category,
        current_thinking_level,
        select_adaptive_thinking_level,
    )

    slice_expected = [str(f) for f in (slice_spec.get("files") or []) if str(f).strip()]
    normalized_kind = str(task_kind or "codegen").strip().lower()
    thinking_level = (
        state.mission_codegen_thinking_level
        if normalized_kind in {"codegen", "retry"}
        else select_adaptive_thinking_level(slice_expected, task_kind=task_kind)
    )
    tok_think = current_thinking_level.set(thinking_level)
    tok_phase = current_phase_category.set(task_kind)
    try:
        slice_ctx = _build_slice_context(
            state,
            slice_spec=slice_spec,
            context_pack=context_pack,
            metadata=metadata,
            prior_files=prior_files,
        )
        out = await state.pb._pkg().generate_code_from_contract(
            mission_context=slice_ctx,
            specialist_agent_id=state.specialist_agent_id,
            mission_contract=state.mission_contract,
            logicnodes=list(state.port_source_logicnodes) if state.port_source_logicnodes else [],
            target_language=state.target_lang,
        )
    finally:
        current_thinking_level.reset(tok_think)
        current_phase_category.reset(tok_phase)
    output = dict(out) if isinstance(out, dict) else {}
    parsed = _parse_slice_output(
        pb=state.pb,
        target_lang=state.target_lang,
        slice_expected=slice_expected,
        output=output,
    )
    return parsed, output


def _collect_recovery_files(
    slice_files: list[str],
    parsed: dict[str, str],
    gate: dict[str, Any],
) -> list[str]:
    if not parsed and len(slice_files) > 1:
        return list(slice_files)
    needed: list[str] = []
    for missing_path in gate["missing_files"]:
        if missing_path not in needed:
            needed.append(missing_path)
    for trunc_path in gate["truncated_files"]:
        if trunc_path in slice_files and trunc_path not in needed:
            needed.append(trunc_path)
    return needed


def _norm_slice_path(path: str) -> str:
    return str(path or "").strip().replace("\\", "/").lstrip("/")


def _merge_recovered_file_entries(
    *,
    mission_id: str,
    file_path: str,
    slice_files: list[str],
    file_parsed: dict[str, str],
    parsed: dict[str, str],
    metadata: dict[str, Any],
) -> None:
    allowed_map = {_norm_slice_path(p): p for p in slice_files if _norm_slice_path(p)}
    for raw_path, content in file_parsed.items():
        if len(file_parsed) == 1:
            parsed[file_path] = content
            continue
        norm = _norm_slice_path(raw_path)
        if norm in allowed_map:
            parsed[allowed_map[norm]] = content
        else:
            LOGGER.warning(
                "mission %s recovery rejected undeclared path %r outside slice_files %s",
                mission_id,
                raw_path,
                slice_files,
            )
            rejected = metadata.setdefault("rejected_undeclared_slice_paths", [])
            if isinstance(rejected, list) and raw_path not in rejected:
                rejected.append(raw_path)


async def _recover_slice_files(
    state: _SlicedRunState,
    *,
    slice_spec: dict[str, Any],
    slice_files: list[str],
    context_pack: dict[str, Any],
    metadata: dict[str, Any],
    parsed: dict[str, str],
    gate: dict[str, Any],
    files_needing_recovery: list[str],
    recovery_task_kind: str,
    t_start: float,
) -> None:
    from ..broker_throttle import effective_parallel_workers
    from ..slice_quality_gate import record_file_promotion_states

    base_workers = _max_slice_workers(state.settings)
    recovery_workers = min(
        len(files_needing_recovery),
        effective_parallel_workers(base_workers, agent_target=state.specialist_agent_id),
    )
    LOGGER.warning(
        "mission %s slice %s recovering %d missing/truncated file(s) with %d parallel worker(s): %s",
        state.mission_id,
        slice_spec.get("id"),
        len(files_needing_recovery),
        recovery_workers,
        files_needing_recovery,
    )
    sem = asyncio.Semaphore(recovery_workers)
    in_flight: list[str] = []
    completed_count = len(slice_files) - len(files_needing_recovery)
    rec_lock = asyncio.Lock()
    mode = "per_file_parallel" if recovery_workers > 1 else "repair"
    total_files = len(slice_files) or 1

    async def _recover_one(file_path: str) -> None:
        nonlocal completed_count
        async with sem:
            async with rec_lock:
                in_flight.append(file_path)
                prior_snapshot = dict(parsed)
                snapshot_in_flight = list(in_flight)
                snapshot_completed = max(0, completed_count)
            await _persist_live_execution(
                state,
                slice_spec=slice_spec,
                files_total=total_files,
                files_completed=snapshot_completed,
                current_files=snapshot_in_flight,
                mode=mode,
                active_workers=max(1, len(snapshot_in_flight)),
                retry_count=len(files_needing_recovery),
            )
            try:
                others = [f for f in slice_files if f != file_path]
                reason = (
                    f"Previous attempt was truncated/broken ({', '.join(gate['truncated_files'][file_path])}). "
                    if file_path in gate["truncated_files"]
                    else "Previous attempt omitted this file. "
                )
                file_spec = {
                    **slice_spec,
                    "id": f"{slice_spec.get('id')}:{file_path}",
                    "files": [file_path],
                    "title": f"{slice_spec.get('title') or slice_spec.get('id')} — {file_path}",
                    "description": (
                        f"{reason}{slice_spec.get('description') or ''}\n"
                        f"Generate ONLY {file_path} in this reply (complete, valid, modular — target < 450 lines). "
                        f"Sibling files ({', '.join(others)}) are handled separately; keep exports and types compatible."
                    ).strip(),
                }
                file_parsed, file_output = await _generate_slice_files(
                    state,
                    file_spec,
                    context_pack,
                    metadata,
                    prior_files=prior_snapshot,
                    task_kind=(
                        recovery_task_kind
                        or ("repair" if file_path in gate["truncated_files"] else "retry")
                    ),
                )
                async with rec_lock:
                    async with state.state_lock:
                        if file_output:
                            state.last_slice_output = file_output
                        _merge_recovered_file_entries(
                            mission_id=state.mission_id,
                            file_path=file_path,
                            slice_files=slice_files,
                            file_parsed=file_parsed,
                            parsed=parsed,
                            metadata=metadata,
                        )
                        record_file_promotion_states(
                            metadata, {file_path: "generated"} if file_path in parsed else {}
                        )
                    completed_count += 1
                    elapsed = max(0.1, time.monotonic() - t_start)
                    remaining_in_flight = [p for p in in_flight if p != file_path]
                    cur_completed = min(total_files, completed_count)
                await _persist_live_execution(
                    state,
                    slice_spec=slice_spec,
                    files_total=total_files,
                    files_completed=cur_completed,
                    current_files=remaining_in_flight,
                    mode=mode,
                    active_workers=max(1, len(remaining_in_flight)),
                    retry_count=len(files_needing_recovery),
                    last_file=file_path,
                    avg_s_per_file=elapsed / max(1, cur_completed),
                )
            finally:
                async with rec_lock:
                    if file_path in in_flight:
                        in_flight.remove(file_path)

    await asyncio.gather(*(_recover_one(fp) for fp in files_needing_recovery))
    if parsed:
        async with state.state_lock:
            state.last_slice_output = {
                **state.last_slice_output,
                "per_file_retry": True,
                "recovery_workers": recovery_workers,
                "file_count": len(parsed),
            }


async def _record_slice_gate_action(
    state: _SlicedRunState,
    *,
    metadata: dict[str, Any],
    gate: dict[str, Any],
) -> None:
    try:
        from ..audit_events import record_support_agent_action

        await record_support_agent_action(
            state.app,
            mission_id=state.mission_id,
            mission=state.mission,
            agent_id=str(metadata.get("assigned_pod_manager_agent_id") or "AGENT-12-PODA-MGR"),
            event_type="MISSION_SLICE_GATE_EVALUATED",
            status="SUCCESS" if gate["passed"] else "WARNING",
            payload_summary={
                "slice_id": gate["slice_id"],
                "passed": gate["passed"],
                "missing_files": gate["missing_files"],
                "truncated_files": list(gate["truncated_files"].keys()),
                "severe_modularity_files": gate["severe_modularity_files"],
                "file_promotion_summary": metadata.get("file_promotion_summary"),
            },
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "failed to record slice quality gate action for mission %s slice %s: %s",
            state.mission_id,
            gate.get("slice_id"),
            exc,
        )


async def _run_final_wave_ts_gate(
    *,
    state: _SlicedRunState,
    ws: Any,
    metadata: dict[str, Any],
    slice_outcome: dict[str, Any],
    wave_ts_gate_fn: Any,
) -> None:
    """Run the TypeScript wave gate on the final wave (skipped by ``execute_mission_slices``)."""
    from ..mission_flow import append_chain_event

    existing_gates = [
        g for g in (metadata.get("slice_wave_gates") or []) if isinstance(g, dict)
    ]
    covered_slice_ids = {
        str(sid)
        for g in existing_gates
        for sid in (g.get("slice_ids") or [])
        if str(sid).strip()
    }
    completed_slices = [
        s for s in (slice_outcome.get("slices_completed") or []) if isinstance(s, dict)
    ]
    remaining_slices = [
        s for s in completed_slices if str(s.get("id") or "") not in covered_slice_ids
    ]
    if existing_gates and not remaining_slices:
        return
    max_wave_index = max((int(g.get("wave_index") or 0) for g in existing_gates), default=0)
    max_total_waves = max((int(g.get("total_waves") or 0) for g in existing_gates), default=0)
    final_wave_index = max_wave_index + 1
    final_total_waves = max(max_total_waves, final_wave_index)
    wave_slice_ids = [
        str(s.get("id") or "") for s in remaining_slices if str(s.get("id") or "").strip()
    ] or ["final-wave"]
    wave_files = [
        str(f)
        for s in remaining_slices
        for f in (s.get("files") or [])
        if str(f).strip()
    ] or list(state.all_slice_files.keys())

    evaluated_at = datetime.now(UTC).isoformat()
    try:
        gate_res = await wave_ts_gate_fn(
            wave_index=final_wave_index,
            total_waves=final_total_waves,
            wave_slice_ids=wave_slice_ids,
            wave_files=wave_files,
            ws=ws,
            metadata=metadata,
        )
        if isinstance(gate_res, dict):
            wave_gate_record = {
                "wave_index": final_wave_index,
                "total_waves": final_total_waves,
                "slice_ids": list(wave_slice_ids),
                **gate_res,
                "status": str(gate_res.get("status") or "PASS").upper(),
                "evaluated_at": evaluated_at,
            }
        else:
            wave_gate_record = {
                "wave_index": final_wave_index,
                "total_waves": final_total_waves,
                "slice_ids": list(wave_slice_ids),
                "status": "NOT_EXECUTED",
                "reason": "no_gate_result_returned",
                "evaluated_at": evaluated_at,
            }
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "final wave gate blocked for %s wave %s: %s",
            state.mission_id,
            final_wave_index,
            exc,
        )
        wave_gate_record = {
            "wave_index": final_wave_index,
            "total_waves": final_total_waves,
            "slice_ids": list(wave_slice_ids),
            "status": "BLOCKED",
            "reason": f"wave_gate_exception: {type(exc).__name__}: {exc}",
            "evaluated_at": evaluated_at,
        }
    if wave_gate_record["status"] not in {"PASS", "FAIL", "BLOCKED", "NOT_EXECUTED"}:
        wave_gate_record["status"] = "BLOCKED"
    metadata.setdefault("slice_wave_gates", []).append(wave_gate_record)
    append_chain_event(
        metadata,
        event_type="MISSION_WAVE_GATE_EVALUATED",
        agent_id="AGENT-41-RQCA",
        details=wave_gate_record,
    )
    try:
        from ..audit_events import record_support_agent_action

        audit_status = (
            "SUCCESS"
            if wave_gate_record["status"] == "PASS"
            else ("WARNING" if wave_gate_record["status"] in {"FAIL", "NOT_EXECUTED"} else "BLOCKED")
        )
        await record_support_agent_action(
            state.app,
            mission_id=state.mission_id,
            mission=state.mission,
            agent_id="AGENT-41-RQCA",
            event_type="MISSION_WAVE_GATE_EVALUATED",
            status=audit_status,
            payload_summary={
                "wave_index": final_wave_index,
                "total_waves": final_total_waves,
                "slice_ids": wave_slice_ids,
                "status": wave_gate_record["status"],
                "reason": wave_gate_record.get("reason"),
                "error_count_before": wave_gate_record.get("error_count_before"),
                "error_count_after": wave_gate_record.get("error_count_after"),
            },
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "failed to record final wave gate action for mission %s wave %s: %s",
            state.mission_id,
            final_wave_index,
            exc,
        )
    merge_fn = getattr(state.pb._pkg().storage, "merge_mission_metadata_fields", None)
    if callable(merge_fn) and state.settings is not None:
        try:
            await asyncio.to_thread(
                merge_fn,
                state.settings,
                state.mission_id,
                {
                    "slice_wave_gates": metadata["slice_wave_gates"],
                    "chain_trace": metadata.get("chain_trace"),
                    "last_chain_event_type": metadata.get("last_chain_event_type"),
                    "last_chain_event_at": metadata.get("last_chain_event_at"),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("final wave gate persist skipped for %s: %s", state.mission_id, exc)


async def _run_single_slice_codegen(
    state: _SlicedRunState,
    *,
    slice_spec: dict[str, Any],
    context_pack: dict[str, Any],
    metadata: dict[str, Any],
) -> dict[str, Any]:
    from ..broker_throttle import effective_parallel_workers
    from ..slice_quality_gate import record_file_promotion_states, validate_slice_files

    slice_files = [str(f) for f in (slice_spec.get("files") or []) if str(f).strip()]
    t_start = time.monotonic()
    direct_parallel = (
        state.pb._should_direct_parallel_slice(slice_files, state.target_lang)
        and effective_parallel_workers(
            _max_slice_workers(state.settings), agent_target=state.specialist_agent_id
        )
        > 1
    )
    if direct_parallel:
        parsed: dict[str, str] = {}
        state.last_slice_output = {}
        files_needing_recovery = list(slice_files)
        recovery_task_kind = "codegen"
        gate = validate_slice_files(
            slice_id=str(slice_spec.get("id") or ""),
            expected_files=slice_files,
            generated_files=parsed,
            accumulated_files=state.all_slice_files,
        )
    else:
        await _persist_live_execution(
            state,
            slice_spec=slice_spec,
            files_total=len(slice_files) or 1,
            files_completed=0,
            current_files=slice_files[:4],
            mode="slice",
            active_workers=1,
        )
        parsed, state.last_slice_output = await _generate_slice_files(
            state, slice_spec, context_pack, metadata
        )
        if parsed:
            record_file_promotion_states(metadata, {p: "generated" for p in parsed})
        gate = validate_slice_files(
            slice_id=str(slice_spec.get("id") or ""),
            expected_files=slice_files,
            generated_files=parsed,
            accumulated_files=state.all_slice_files,
        )
        record_file_promotion_states(metadata, gate["file_states"])
        files_needing_recovery = _collect_recovery_files(slice_files, parsed, gate)
        recovery_task_kind = ""

    if files_needing_recovery:
        await _recover_slice_files(
            state,
            slice_spec=slice_spec,
            slice_files=slice_files,
            context_pack=context_pack,
            metadata=metadata,
            parsed=parsed,
            gate=gate,
            files_needing_recovery=files_needing_recovery,
            recovery_task_kind=recovery_task_kind,
            t_start=t_start,
        )
        gate = validate_slice_files(
            slice_id=str(slice_spec.get("id") or ""),
            expected_files=slice_files,
            generated_files=parsed,
            accumulated_files=state.all_slice_files,
        )
        record_file_promotion_states(metadata, gate["file_states"])

    async with state.state_lock:
        metadata.setdefault("slice_quality_gates", []).append(gate)
        state.all_slice_files.update(parsed)
        last_output_snapshot = dict(state.last_slice_output)
    await _persist_live_execution(
        state,
        slice_spec=slice_spec,
        files_total=len(slice_files) or len(parsed) or 1,
        files_completed=len(parsed),
        current_files=[],
        mode="slice",
        active_workers=1,
        last_file=sorted(parsed.keys())[-1] if parsed else None,
        avg_s_per_file=(time.monotonic() - t_start) / max(1, len(parsed)),
    )
    await _record_slice_gate_action(state, metadata=metadata, gate=gate)
    return {"files": parsed, "output": last_output_snapshot}


async def _assemble_final_sliced_output(
    state: _SlicedRunState,
    *,
    bound_ws: Any,
    greenfield: bool,
    slice_outcome: dict[str, Any],
) -> dict[str, Any]:
    merged_fields: dict[str, Any] = {}
    fallback_filename = str(state.last_slice_output.get("filename") or "")
    if state.all_slice_files and (greenfield or bound_ws is None):
        from ..file_tree import resolve_primary_filename, serialize_file_tree

        bundle_items = [
            {"path": path, "content": content} for path, content in state.all_slice_files.items()
        ]
        bundle_code = serialize_file_tree(bundle_items)
        resolved = resolve_primary_filename(
            bundle_items, state.target_lang, fallback_filename, fallback_filename
        )
        merged_fields = {
            "generated_code": bundle_code,
            "files": [{"path": path} for path in state.all_slice_files],
            "file_count": len(state.all_slice_files),
            **(
                {"filename": resolved}
                if resolved and resolved != fallback_filename
                else {}
            ),
        }
    elif bound_ws is not None:
        from ..file_tree import parse_file_tree, resolve_primary_filename

        bundle_code = await asyncio.to_thread(bound_ws.build_source_bundle_excerpt)
        bundle_items = parse_file_tree(bundle_code)
        if bundle_code.strip():
            merged_fields["generated_code"] = bundle_code
        if bundle_items:
            merged_fields["files"] = [{"path": item["path"]} for item in bundle_items]
            merged_fields["file_count"] = len(bundle_items)
        resolved = resolve_primary_filename(
            bundle_items, state.target_lang, fallback_filename, fallback_filename
        )
        if resolved and resolved != fallback_filename:
            merged_fields["filename"] = resolved
    else:
        bundle_code = str(state.last_slice_output.get("code") or "")
    return {
        **state.last_slice_output,
        **merged_fields,
        "code": bundle_code,
        "code_length_chars": len(bundle_code),
        "language": state.target_lang,
        "specialist_agent_id": state.specialist_agent_id,
        "slice_count": len(slice_outcome.get("slices_completed") or []),
    }


async def _execute_sliced_specialist_codegen(
    *,
    app: Any = None,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    settings: Any,
    mission_contract: dict[str, Any],
    normalized_plan: dict[str, Any],
    specialist_agent_id: str,
    target_lang: str,
    port_source_logicnodes: Any,
) -> tuple[dict[str, Any] | None, bool]:
    """Run topological sliced execution; returns ``(generated_output, paused_or_regressed)``."""
    from ..llm_delegation.config import select_adaptive_thinking_level as select_mission_thinking
    from ..sliced_execution import execute_mission_slices
    from ..workspace import ensure_mission_workspace

    pb = _pb()
    ensure_ws_fn = getattr(pb, "ensure_mission_workspace", None) or ensure_mission_workspace
    greenfield = not (
        str(metadata.get("source_code") or "").strip()
        or metadata.get("repo_import")
        or metadata.get("recovered_prior_workspace")
    )
    bound_ws = await asyncio.to_thread(ensure_ws_fn, mission_id, metadata, settings=settings)
    aim_summary = pb._aim_prompt_summary(metadata)
    knowledge_context = await pb._knowledge_context_for(
        settings=settings, mission=mission, mission_id=mission_id, target_lang=target_lang
    )
    knowledge_pack_block, selected_playbook_ids = await pb._knowledge_pack_block_for(
        mission=mission,
        metadata=metadata,
        target_lang=target_lang,
        specialist_agent_id=specialist_agent_id,
    )
    if selected_playbook_ids:
        metadata["knowledge_context_playbooks"] = selected_playbook_ids
    planned_deliverables = (
        [str(f) for f in (normalized_plan.get("deliverables") or []) if str(f).strip()]
        if isinstance(normalized_plan, dict)
        else []
    )
    state = _SlicedRunState(
        pb=pb,
        mission=mission,
        mission_id=mission_id,
        metadata=metadata,
        settings=settings,
        mission_contract=mission_contract,
        normalized_plan=normalized_plan,
        specialist_agent_id=specialist_agent_id,
        target_lang=target_lang,
        port_source_logicnodes=port_source_logicnodes,
        aim_summary=aim_summary,
        knowledge_context=knowledge_context,
        knowledge_pack_block=knowledge_pack_block,
        mission_codegen_thinking_level=select_mission_thinking(
            planned_deliverables, task_kind="codegen"
        ),
        app=app,
    )

    async def _slice_codegen(
        *,
        slice_spec: dict[str, Any],
        context_pack: dict[str, Any],
        ws: Any,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        del ws
        return await _run_single_slice_codegen(
            state, slice_spec=slice_spec, context_pack=context_pack, metadata=metadata
        )

    async def _gen_fn(
        slice_spec: dict[str, Any],
        context_pack: dict[str, Any],
        metadata: dict[str, Any],
        prior_files: dict[str, str] | None = None,
        task_kind: str = "codegen",
    ) -> tuple[dict[str, str], dict[str, Any]]:
        return await _generate_slice_files(
            state, slice_spec, context_pack, metadata, prior_files=prior_files, task_kind=task_kind
        )

    async def _wave_ts_gate(
        *,
        wave_index: int,
        total_waves: int,
        wave_slice_ids: list[str],
        wave_files: list[str],
        ws: Any,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        return await _run_wave_ts_gate(
            mission_id=mission_id,
            target_lang=target_lang,
            settings=settings,
            all_slice_files=state.all_slice_files,
            generate_slice_files_fn=_gen_fn,
            wave_index=wave_index,
            total_waves=total_waves,
            wave_slice_ids=wave_slice_ids,
            wave_files=wave_files,
            ws=ws,
            metadata=metadata,
        )

    slice_outcome = await execute_mission_slices(
        mission_id=mission_id,
        metadata=metadata,
        ws=bound_ws,
        settings=settings,
        storage_module=pb._pkg().storage,
        codegen_fn=_slice_codegen,
        wave_gate_fn=_wave_ts_gate if target_lang == "typescript" else None,
        agent_id=specialist_agent_id,
        max_parallel_workers=_max_slice_workers(settings),
    )
    if slice_outcome.get("no_output"):
        empty_output = {
            **state.last_slice_output,
            "source": state.last_slice_output.get("source") or "fallback",
            "code": "",
            "generated_code": "",
            "code_length_chars": 0,
            "language": target_lang,
            "specialist_agent_id": specialist_agent_id,
            "failed_slice_id": slice_outcome.get("failed_slice_id"),
        }
        metadata["generated_output"] = empty_output
        return empty_output, False
    if slice_outcome.get("paused") or slice_outcome.get("regressed"):
        return None, True
    if state.all_slice_files:
        await _reconcile_missing_html_assets(
            state=state,
            ws=bound_ws,
            metadata=metadata,
            recover_fn=_recover_slice_files,
        )
    if target_lang == "typescript" and (
        slice_outcome.get("sliced") or len(state.all_slice_files) >= 4
    ):
        await _run_final_wave_ts_gate(
            state=state,
            ws=bound_ws,
            metadata=metadata,
            slice_outcome=slice_outcome,
            wave_ts_gate_fn=_wave_ts_gate,
        )
    generated_output = await _assemble_final_sliced_output(
        state, bound_ws=bound_ws, greenfield=greenfield, slice_outcome=slice_outcome
    )
    metadata["generated_output"] = generated_output
    return generated_output, False
