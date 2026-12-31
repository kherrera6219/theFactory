"""Sliced brownfield execution, crash-resumable checkpoints, and MIGRATION_NOTES.md generation.

Coordinates ordered per-slice coding, workspace commits, preservation gating,
PM checkpoint pauses/change orders, and migration note summaries without altering
greenfield single-shot mission execution when ``slices`` is absent or empty.

DAG wave planning, change-order, and migration-note helpers live in
:mod:`orchestrator.sliced_execution_waves` and are re-exported here.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from .baseline_verification import evaluate_preservation_gate
from .context_pack import build_specialist_context_pack
from .sliced_execution_waves import (  # noqa: F401
    _append_slice_event,
    _compute_diff_stat,
    _extract_files_and_cost,
    _maybe_await,
    _normalized_slice_files,
    _persist_metadata_sync,
    _utc_now,
    apply_slice_change_order,
    auto_subdivide_oversized_slices,
    build_accepted_version_snapshot,
    extract_mission_slices,
    generate_migration_notes,
    group_slices_into_waves,
    topological_sort_slices,
)

LOGGER = logging.getLogger(__name__)


async def _run_preservation_check(
    *,
    preservation_fn: Callable[..., Any] | None,
    slice_spec: dict[str, Any],
    ws: Any,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    if preservation_fn is not None:
        res = await _maybe_await(preservation_fn(slice_spec=slice_spec, ws=ws, metadata=metadata))
        return res if isinstance(res, dict) else {"verdict": "PRESERVED"}
    if ws is not None and isinstance(metadata.get("baseline"), dict):
        allowed = metadata.get("behaviour_change_allowed")
        if not isinstance(allowed, list):
            allowed = []
        return await evaluate_preservation_gate(
            ws,
            baseline=metadata["baseline"],
            baseline_policy=str(metadata.get("baseline_policy") or "preserve"),
            behaviour_change_allowed=allowed,
        )
    return {"verdict": "PRESERVED", "reason": "no baseline attached"}


async def _emit_and_persist_slice_event(
    *,
    metadata: dict[str, Any],
    event_type: str,
    agent_id: str,
    slice_id: str,
    details: dict[str, Any],
    event_emitter: Callable[..., Any] | None,
    storage_module: Any,
    settings: Any,
    mission_id: str,
) -> None:
    _append_slice_event(
        metadata,
        event_type=event_type,
        agent_id=agent_id,
        slice_id=slice_id,
        details=details,
    )
    if event_emitter is not None:
        await _maybe_await(event_emitter(event_type, slice_id, details))
    await asyncio.to_thread(_persist_metadata_sync, storage_module, settings, mission_id, metadata)


async def _run_slice_codegen_pair(
    *,
    slice_spec: dict[str, Any],
    context_pack: dict[str, Any],
    worker_label: str,
    ws: Any,
    metadata: dict[str, Any],
    codegen_fn: Callable[..., Any] | None,
    harness_fn: Callable[..., Any] | None,
) -> tuple[dict[str, str], float]:
    generated_files: dict[str, str] = {}
    total_cost = 0.0
    tagged_spec = {**slice_spec, "_worker_id": worker_label}
    for fn in (codegen_fn, harness_fn):
        if fn is None:
            continue
        res = await _maybe_await(
            fn(
                slice_spec=tagged_spec,
                context_pack=context_pack,
                ws=ws,
                metadata=metadata,
            )
        )
        files, cost = _extract_files_and_cost(res)
        generated_files.update(files)
        total_cost += cost
    return generated_files, total_cost


async def _build_context_pack_async(
    *, ws: Any, metadata: dict[str, Any], slice_spec: dict[str, Any], query: str
) -> dict[str, Any]:
    aim = metadata.get("application_intelligence_map")
    return await asyncio.to_thread(
        build_specialist_context_pack,
        ws=ws,
        source_code=str(metadata.get("source_code") or ""),
        slice_spec=slice_spec,
        aim=aim if isinstance(aim, dict) else None,
        query=query,
    )


async def _run_parallel_wave_codegen(
    *,
    wave: list[dict[str, Any]],
    wave_idx: int,
    total_waves: int,
    worker_count: int,
    mission_id: str,
    metadata: dict[str, Any],
    ws: Any,
    settings: Any,
    storage_module: Any,
    codegen_fn: Callable[..., Any] | None,
    harness_fn: Callable[..., Any] | None,
    event_emitter: Callable[..., Any] | None,
    agent_id: str,
) -> dict[str, tuple[dict[str, str], float]]:
    wave_slice_ids = [str(s.get("id") or "") for s in wave]
    metadata["slice_wave_progress"] = {
        "wave_index": wave_idx,
        "total_waves": total_waves,
        "active_workers": worker_count,
        "active_slice_ids": wave_slice_ids,
        "status": "running",
        "updated_at": _utc_now(),
    }
    wave_start_details = {
        "wave_index": wave_idx,
        "total_waves": total_waves,
        "worker_count": worker_count,
        "slice_ids": wave_slice_ids,
    }
    _append_slice_event(
        metadata,
        event_type="MISSION_SLICE_WAVE_STARTED",
        agent_id=agent_id,
        slice_id=f"wave-{wave_idx}",
        details=wave_start_details,
    )
    if event_emitter is not None:
        await _maybe_await(
            event_emitter("MISSION_SLICE_WAVE_STARTED", f"wave-{wave_idx}", wave_start_details)
        )
    for s in wave:
        sid = str(s.get("id") or "")
        _append_slice_event(
            metadata,
            event_type="MISSION_SLICE_STARTED",
            agent_id=agent_id,
            slice_id=sid,
            details={
                "title": str(s.get("title") or sid),
                "files": list(s.get("files") or []),
                "wave_index": wave_idx,
            },
        )
    await asyncio.to_thread(
        _persist_metadata_sync,
        storage_module,
        settings,
        mission_id,
        metadata,
        ("slice_wave_progress", "chain_events"),
    )

    context_packs: dict[str, dict[str, Any]] = {}
    for s in wave:
        sid = str(s.get("id") or "")
        context_packs[sid] = await _build_context_pack_async(
            ws=ws,
            metadata=metadata,
            slice_spec=s,
            query=str(s.get("description") or s.get("title") or sid),
        )

    sem = asyncio.Semaphore(worker_count)

    async def _worker(idx: int, spec: dict[str, Any]) -> tuple[str, dict[str, str], float]:
        sid = str(spec.get("id") or "")
        async with sem:
            files, cost = await _run_slice_codegen_pair(
                slice_spec=spec,
                context_pack=context_packs[sid],
                worker_label=f"{agent_id}#worker-{(idx % worker_count) + 1}",
                ws=ws,
                metadata=metadata,
                codegen_fn=codegen_fn,
                harness_fn=harness_fn,
            )
            return sid, files, cost

    raw_outcomes = await asyncio.gather(
        *(_worker(i, spec) for i, spec in enumerate(wave)),
        return_exceptions=True,
    )
    for outcome in raw_outcomes:
        if isinstance(outcome, asyncio.CancelledError):
            raise outcome
    wave_results: dict[str, tuple[dict[str, str], float]] = {}
    for spec, outcome in zip(wave, raw_outcomes, strict=True):
        sid = str(spec.get("id") or "")
        if isinstance(outcome, BaseException):
            LOGGER.warning("parallel slice worker failed for %s (%s): %s", mission_id, sid, outcome)
            wave_results[sid] = ({}, 0.0)
        else:
            _osid, files, cost = outcome
            wave_results[sid] = (files, cost)
    return wave_results


async def _commit_slice_workspace_files(
    *, ws: Any, mission_id: str, slice_id: str, generated_files: dict[str, str]
) -> str:
    if ws is not None and generated_files:
        return str(
            await asyncio.to_thread(
                ws.write_files,
                generated_files,
                message=f"mission {mission_id}: slice {slice_id}",
            )
        )
    if ws is not None:
        return str(getattr(ws, "current_head", lambda: "")() or "")
    return ""


async def _run_slice_repairs_and_audit(
    *,
    mission_id: str,
    slice_id: str,
    slice_spec: dict[str, Any],
    ws: Any,
    metadata: dict[str, Any],
    generated_files: dict[str, str],
    committed_files: list[str],
    commit_sha: str,
    total_cost: float,
    gate: dict[str, Any],
    preservation_fn: Callable[..., Any] | None,
    repair_fn: Callable[..., Any] | None,
    audit_fn: Callable[..., Any] | None,
    max_repair_attempts: int,
) -> tuple[str, list[str], float, dict[str, Any], str]:
    verdict = str(gate.get("verdict") or "PRESERVED").upper()
    attempts = 0
    while verdict == "REGRESSED" and attempts < max_repair_attempts and repair_fn is not None:
        attempts += 1
        repair_res = await _maybe_await(
            repair_fn(
                slice_spec=slice_spec,
                gate_result=gate,
                attempt=attempts,
                ws=ws,
                metadata=metadata,
            )
        )
        r_files, r_cost = _extract_files_and_cost(repair_res)
        total_cost += r_cost
        if r_files:
            generated_files.update(r_files)
            committed_files = list(dict.fromkeys([*committed_files, *r_files.keys()]))
            if ws is not None:
                commit_sha = await asyncio.to_thread(
                    ws.write_files,
                    r_files,
                    message=f"mission {mission_id}: slice {slice_id} repair-{attempts}",
                )
        gate = await _run_preservation_check(
            preservation_fn=preservation_fn,
            slice_spec=slice_spec,
            ws=ws,
            metadata=metadata,
        )
        verdict = str(gate.get("verdict") or "PRESERVED").upper()

    if audit_fn is not None and verdict != "REGRESSED":
        audit_res = await _maybe_await(
            audit_fn(
                slice_spec=slice_spec,
                gate_result=gate,
                ws=ws,
                metadata=metadata,
            )
        )
        if isinstance(audit_res, dict) and str(audit_res.get("verdict") or "").upper() == "FAIL":
            verdict = "REGRESSED"
            gate = {**gate, "audit": audit_res, "verdict": "REGRESSED"}
    return commit_sha, committed_files, total_cost, gate, verdict


async def _evaluate_and_record_wave_gate(
    *,
    wave: list[dict[str, Any]],
    wave_idx: int,
    total_waves: int,
    wave_slice_ids: list[str],
    mission_id: str,
    metadata: dict[str, Any],
    ws: Any,
    settings: Any,
    storage_module: Any,
    wave_gate_fn: Callable[..., Any],
    event_emitter: Callable[..., Any] | None,
) -> None:
    wave_files = [
        str(f) for s in wave for f in (s.get("files") or []) if str(f).strip()
    ]
    try:
        gate_res = await _maybe_await(
            wave_gate_fn(
                wave_index=wave_idx,
                total_waves=total_waves,
                wave_slice_ids=wave_slice_ids,
                wave_files=wave_files,
                ws=ws,
                metadata=metadata,
            )
        )
        if isinstance(gate_res, dict):
            wave_gate_record = {
                "wave_index": wave_idx,
                "total_waves": total_waves,
                "slice_ids": list(wave_slice_ids),
                **gate_res,
                "status": str(gate_res.get("status") or "PASS").upper(),
                "evaluated_at": _utc_now(),
            }
        else:
            wave_gate_record = {
                "wave_index": wave_idx,
                "total_waves": total_waves,
                "slice_ids": list(wave_slice_ids),
                "status": "NOT_EXECUTED",
                "reason": "no_gate_result_returned",
                "evaluated_at": _utc_now(),
            }
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("wave gate blocked for %s wave %s: %s", mission_id, wave_idx, exc)
        wave_gate_record = {
            "wave_index": wave_idx,
            "total_waves": total_waves,
            "slice_ids": list(wave_slice_ids),
            "status": "BLOCKED",
            "reason": f"wave_gate_exception: {type(exc).__name__}: {exc}",
            "evaluated_at": _utc_now(),
        }
    if wave_gate_record["status"] not in {"PASS", "FAIL", "BLOCKED", "NOT_EXECUTED"}:
        wave_gate_record["status"] = "BLOCKED"
    metadata.setdefault("slice_wave_gates", []).append(wave_gate_record)
    await _emit_and_persist_slice_event(
        metadata=metadata,
        event_type="MISSION_WAVE_GATE_EVALUATED",
        agent_id="AGENT-41-RQCA",
        slice_id=f"wave-{wave_idx}",
        details=wave_gate_record,
        event_emitter=event_emitter,
        storage_module=None,
        settings=None,
        mission_id=mission_id,
    )
    audit_status = (
        "SUCCESS"
        if wave_gate_record["status"] == "PASS"
        else ("WARNING" if wave_gate_record["status"] in {"FAIL", "NOT_EXECUTED"} else "BLOCKED")
    )
    audit_payload = {
        "wave_index": wave_idx,
        "status": wave_gate_record["status"],
        "reason": wave_gate_record.get("reason"),
        "error_count_before": wave_gate_record.get("error_count_before"),
        "error_count_after": wave_gate_record.get("error_count_after"),
    }
    try:
        if storage_module is not None and callable(getattr(storage_module, "record_support_agent_action", None)):
            await asyncio.to_thread(
                storage_module.record_support_agent_action,
                settings,
                mission_id=mission_id,
                agent_id="AGENT-41-RQCA",
                event_type="MISSION_WAVE_GATE_EVALUATED",
                status=audit_status,
                payload_summary=audit_payload,
            )
        else:
            from .audit_events import record_support_agent_action

            await record_support_agent_action(
                None,
                mission_id=mission_id,
                agent_id="AGENT-41-RQCA",
                event_type="MISSION_WAVE_GATE_EVALUATED",
                status=audit_status,
                payload_summary=audit_payload,
            )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "failed to record wave gate action for mission %s wave %s: %s",
            mission_id,
            wave_idx,
            exc,
        )
    await asyncio.to_thread(
        _persist_metadata_sync,
        storage_module,
        settings,
        mission_id,
        metadata,
        ("slice_wave_gates", "chain_events"),
    )


async def _finalize_parallel_wave(
    *,
    wave_idx: int,
    total_waves: int,
    worker_count: int,
    wave_slice_ids: list[str],
    mission_id: str,
    metadata: dict[str, Any],
    settings: Any,
    storage_module: Any,
    event_emitter: Callable[..., Any] | None,
    agent_id: str,
) -> None:
    wave_done_details = {
        "wave_index": wave_idx,
        "total_waves": total_waves,
        "worker_count": worker_count,
        "slice_ids": wave_slice_ids,
    }
    metadata["slice_wave_progress"] = {
        "wave_index": wave_idx,
        "total_waves": total_waves,
        "active_workers": 0,
        "active_slice_ids": [],
        "status": "completed",
        "updated_at": _utc_now(),
    }
    _append_slice_event(
        metadata,
        event_type="MISSION_SLICE_WAVE_COMPLETE",
        agent_id=agent_id,
        slice_id=f"wave-{wave_idx}",
        details=wave_done_details,
    )
    if event_emitter is not None:
        await _maybe_await(
            event_emitter("MISSION_SLICE_WAVE_COMPLETE", f"wave-{wave_idx}", wave_done_details)
        )
    if settings is not None:
        try:
            from .protocol_bus_producer import send_beta_result

            await asyncio.to_thread(
                send_beta_result,
                settings=settings,
                sender=agent_id,
                recipient="broadcast",
                logicnode_id=f"{mission_id}-wave-{wave_idx}",
                confidence_score=1.0,
                source_language=str(metadata.get("requested_target_language") or "unknown"),
                payload=wave_done_details,
                correlation_id=f"beta-{mission_id}-wave-{wave_idx}",
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Beta wave dispatch skipped for %s wave %s: %s", mission_id, wave_idx, type(exc).__name__)
    await asyncio.to_thread(
        _persist_metadata_sync,
        storage_module,
        settings,
        mission_id,
        metadata,
        ("slice_wave_progress", "chain_events"),
    )


async def _execute_single_slice(
    *,
    slice_spec: dict[str, Any],
    wave_results: dict[str, tuple[dict[str, str], float]],
    completed_list: list[dict[str, Any]],
    completed_ids: set[str],
    last_completed_id: str | None,
    charter: dict[str, Any],
    mission_id: str,
    metadata: dict[str, Any],
    ws: Any,
    settings: Any,
    storage_module: Any,
    codegen_fn: Callable[..., Any] | None,
    harness_fn: Callable[..., Any] | None,
    preservation_fn: Callable[..., Any] | None,
    audit_fn: Callable[..., Any] | None,
    repair_fn: Callable[..., Any] | None,
    event_emitter: Callable[..., Any] | None,
    agent_id: str,
    max_repair_attempts: int,
) -> dict[str, Any] | None:
    slice_id = str(slice_spec.get("id") or "")
    slice_title = str(slice_spec.get("title") or slice_id)
    metadata["active_slice"] = dict(slice_spec)
    charter["checkpoint"] = {
        "last_completed_slice_id": last_completed_id,
        "active_slice_id": slice_id,
        "updated_at": _utc_now(),
    }
    if slice_id in wave_results:
        generated_files, total_cost = wave_results[slice_id]
    else:
        await _emit_and_persist_slice_event(
            metadata=metadata,
            event_type="MISSION_SLICE_STARTED",
            agent_id=agent_id,
            slice_id=slice_id,
            details={"title": slice_title, "files": list(slice_spec.get("files") or [])},
            event_emitter=event_emitter,
            storage_module=storage_module,
            settings=settings,
            mission_id=mission_id,
        )
        context_pack = await _build_context_pack_async(
            ws=ws,
            metadata=metadata,
            slice_spec=slice_spec,
            query=str(slice_spec.get("description") or slice_title),
        )
        generated_files, total_cost = await _run_slice_codegen_pair(
            slice_spec=slice_spec,
            context_pack=context_pack,
            worker_label=agent_id,
            ws=ws,
            metadata=metadata,
            codegen_fn=codegen_fn,
            harness_fn=harness_fn,
        )

    if codegen_fn is not None and not generated_files:
        await _emit_and_persist_slice_event(
            metadata=metadata,
            event_type="MISSION_SLICE_REGRESSED",
            agent_id=agent_id,
            slice_id=slice_id,
            details={
                "title": slice_title,
                "verdict": "NO_OUTPUT",
                "reason": "code generation returned no files for this slice",
                "expected_files": list(slice_spec.get("files") or []),
            },
            event_emitter=event_emitter,
            storage_module=storage_module,
            settings=settings,
            mission_id=mission_id,
        )
        return {
            "sliced": True,
            "slices_completed": list(completed_list),
            "paused": False,
            "regressed": False,
            "no_output": True,
            "failed_slice_id": slice_id,
            "verdict": "NO_OUTPUT",
        }

    committed_files = list(generated_files.keys()) or list(slice_spec.get("files") or [])
    commit_sha = await _commit_slice_workspace_files(
        ws=ws, mission_id=mission_id, slice_id=slice_id, generated_files=generated_files
    )
    gate = await _run_preservation_check(
        preservation_fn=preservation_fn, slice_spec=slice_spec, ws=ws, metadata=metadata
    )
    commit_sha, committed_files, total_cost, gate, verdict = await _run_slice_repairs_and_audit(
        mission_id=mission_id,
        slice_id=slice_id,
        slice_spec=slice_spec,
        ws=ws,
        metadata=metadata,
        generated_files=generated_files,
        committed_files=committed_files,
        commit_sha=commit_sha,
        total_cost=total_cost,
        gate=gate,
        preservation_fn=preservation_fn,
        repair_fn=repair_fn,
        audit_fn=audit_fn,
        max_repair_attempts=max_repair_attempts,
    )
    if verdict == "REGRESSED":
        await _emit_and_persist_slice_event(
            metadata=metadata,
            event_type="MISSION_SLICE_REGRESSED",
            agent_id=agent_id,
            slice_id=slice_id,
            details={"title": slice_title, "verdict": verdict, "commit_sha": commit_sha, "gate": gate},
            event_emitter=event_emitter,
            storage_module=storage_module,
            settings=settings,
            mission_id=mission_id,
        )
        return {
            "sliced": True,
            "slices_completed": list(completed_list),
            "paused": False,
            "regressed": True,
            "failed_slice_id": slice_id,
            "verdict": verdict,
            "gate": gate,
        }

    diff_stat = await asyncio.to_thread(_compute_diff_stat, ws)
    completed_list.append(
        {
            "id": slice_id,
            "title": slice_title,
            "files": committed_files,
            "commit_sha": commit_sha,
            "diff_stat": diff_stat,
            "verdict": verdict,
            "verified_at": _utc_now(),
            "cost_usd": round(total_cost, 6),
        }
    )
    completed_ids.add(slice_id)
    charter["checkpoint"] = {
        "last_completed_slice_id": slice_id,
        "active_slice_id": None,
        "workspace_commit_sha": commit_sha,
        "updated_at": _utc_now(),
    }
    await _emit_and_persist_slice_event(
        metadata=metadata,
        event_type="MISSION_SLICE_VERIFIED",
        agent_id=agent_id,
        slice_id=slice_id,
        details={
            "title": slice_title,
            "verdict": verdict,
            "commit_sha": commit_sha,
            "files": committed_files,
        },
        event_emitter=event_emitter,
        storage_module=storage_module,
        settings=settings,
        mission_id=mission_id,
    )
    should_pause = bool(
        slice_spec.get("pause_after_slice")
        or metadata.get("pause_after_slice") == slice_id
        or metadata.get("pause_requested") is True
    )
    if not should_pause:
        return None
    metadata["slice_paused"] = True
    await _emit_and_persist_slice_event(
        metadata=metadata,
        event_type="MISSION_SLICE_PAUSED",
        agent_id=agent_id,
        slice_id=slice_id,
        details={"paused_after_slice_id": slice_id, "commit_sha": commit_sha},
        event_emitter=event_emitter,
        storage_module=storage_module,
        settings=settings,
        mission_id=mission_id,
    )
    return {
        "sliced": True,
        "slices_completed": list(completed_list),
        "paused": True,
        "paused_after_slice_id": slice_id,
        "regressed": False,
    }


def _init_slice_state(
    metadata: dict[str, Any], raw_slices: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], set[str], str | None, dict[str, Any], list[dict[str, Any]]]:
    ordered_slices = topological_sort_slices(
        auto_subdivide_oversized_slices(raw_slices, max_files_per_slice=4)
    )
    completed_list = metadata.setdefault("slices_completed", [])
    if not isinstance(completed_list, list):
        completed_list = []
        metadata["slices_completed"] = completed_list
    completed_ids = {
        str(item.get("id"))
        for item in completed_list
        if isinstance(item, dict) and item.get("id")
    }
    last_completed_id = (
        str(completed_list[-1].get("id"))
        if completed_list and isinstance(completed_list[-1], dict) and completed_list[-1].get("id")
        else None
    )
    charter = metadata.setdefault("mission_charter", {})
    if not isinstance(charter, dict):
        charter = {}
        metadata["mission_charter"] = charter
    pending_slices = [s for s in ordered_slices if str(s.get("id") or "") not in completed_ids]
    return completed_list, completed_ids, last_completed_id, charter, pending_slices


async def execute_mission_slices(
    *,
    mission_id: str,
    metadata: dict[str, Any],
    ws: Any = None,
    settings: Any = None,
    storage_module: Any = None,
    codegen_fn: Callable[..., Any] | None = None,
    harness_fn: Callable[..., Any] | None = None,
    preservation_fn: Callable[..., Any] | None = None,
    audit_fn: Callable[..., Any] | None = None,
    repair_fn: Callable[..., Any] | None = None,
    wave_gate_fn: Callable[..., Any] | None = None,
    event_emitter: Callable[..., Any] | None = None,
    agent_id: str = "AGENT-PM",
    max_repair_attempts: int = 2,
    max_parallel_workers: int = 1,
) -> dict[str, Any]:
    """Execute mission slices in dependency-safe waves with crash-safe checkpoints.

    When ``max_parallel_workers > 1``, disjoint slices whose dependencies are
    already committed generate code concurrently (bounded by a semaphore), then
    commit and preservation-gate sequentially in deterministic order so Git
    workspaces never race.
    """
    raw_slices = extract_mission_slices(metadata)
    if not raw_slices:
        return {"sliced": False, "slices_completed": [], "paused": False, "regressed": False}

    completed_list, completed_ids, last_completed_id, charter, pending_slices = _init_slice_state(
        metadata, raw_slices
    )
    bounded_workers = max(1, min(6, int(max_parallel_workers or 1)))
    waves = (
        group_slices_into_waves(pending_slices)
        if bounded_workers > 1 and len(pending_slices) > 1
        else [[s] for s in pending_slices]
    )
    total_waves = len(waves)

    from .broker_throttle import effective_parallel_workers

    for wave_idx, wave in enumerate(waves, start=1):
        wave_worker_limit = effective_parallel_workers(bounded_workers, agent_target=agent_id)
        is_parallel_wave = len(wave) > 1 and wave_worker_limit > 1
        wave_slice_ids = [str(s.get("id") or "") for s in wave]
        worker_count = min(len(wave), wave_worker_limit) if is_parallel_wave else 1
        wave_results = (
            await _run_parallel_wave_codegen(
                wave=wave, wave_idx=wave_idx, total_waves=total_waves, worker_count=worker_count,
                mission_id=mission_id, metadata=metadata, ws=ws, settings=settings,
                storage_module=storage_module, codegen_fn=codegen_fn, harness_fn=harness_fn,
                event_emitter=event_emitter, agent_id=agent_id,
            )
            if is_parallel_wave
            else {}
        )
        for slice_spec in wave:
            slice_id = str(slice_spec.get("id") or "")
            if slice_id in completed_ids:
                continue
            early_exit = await _execute_single_slice(
                slice_spec=slice_spec, wave_results=wave_results,
                completed_list=completed_list, completed_ids=completed_ids,
                last_completed_id=last_completed_id, charter=charter,
                mission_id=mission_id, metadata=metadata, ws=ws, settings=settings,
                storage_module=storage_module, codegen_fn=codegen_fn, harness_fn=harness_fn,
                preservation_fn=preservation_fn, audit_fn=audit_fn, repair_fn=repair_fn,
                event_emitter=event_emitter, agent_id=agent_id,
                max_repair_attempts=max_repair_attempts,
            )
            if early_exit is not None:
                return early_exit
            last_completed_id = slice_id
        if wave_gate_fn is not None and total_waves > 1 and wave_idx < total_waves:
            await _evaluate_and_record_wave_gate(
                wave=wave, wave_idx=wave_idx, total_waves=total_waves,
                wave_slice_ids=wave_slice_ids, mission_id=mission_id, metadata=metadata,
                ws=ws, settings=settings, storage_module=storage_module,
                wave_gate_fn=wave_gate_fn, event_emitter=event_emitter,
            )
        if is_parallel_wave:
            await _finalize_parallel_wave(
                wave_idx=wave_idx, total_waves=total_waves, worker_count=worker_count,
                wave_slice_ids=wave_slice_ids, mission_id=mission_id, metadata=metadata,
                settings=settings, storage_module=storage_module,
                event_emitter=event_emitter, agent_id=agent_id,
            )

    metadata.pop("active_slice", None)
    metadata["slice_paused"] = False
    await asyncio.to_thread(_persist_metadata_sync, storage_module, settings, mission_id, metadata)
    return {
        "sliced": True,
        "slices_completed": list(completed_list),
        "paused": False,
        "regressed": False,
    }
