"""Topological sliced specialist codegen driver with parallel per-file recovery."""

from __future__ import annotations

import asyncio
import importlib
import logging
import time
from datetime import UTC, datetime
from typing import Any

from .base import _mission_context
from .build_wave_gates import _run_wave_ts_gate

LOGGER = logging.getLogger(__name__)


def _pb() -> Any:
    """Resolve the live ``phases_build`` module so test monkeypatches apply."""
    return importlib.import_module(f"{__package__}.phases_build")


async def _execute_sliced_specialist_codegen(
    *,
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
    from ..context_pack import parse_file_bundle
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
    bound_ws = await asyncio.to_thread(
        ensure_ws_fn,
        mission_id,
        metadata,
        settings=settings,
    )
    last_slice_output: dict[str, Any] = {}
    all_slice_files: dict[str, str] = {}
    aim_summary = pb._aim_prompt_summary(metadata)
    knowledge_context = await pb._knowledge_context_for(
        settings=settings,
        mission=mission,
        mission_id=mission_id,
        target_lang=target_lang,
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
    mission_codegen_thinking_level = select_mission_thinking(
        planned_deliverables, task_kind="codegen"
    )

    async def _persist_live_execution(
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
        metadata["live_execution"] = {
            "slice_id": str(slice_spec.get("id") or ""),
            "slice_title": str(slice_spec.get("title") or slice_spec.get("id") or ""),
            "files_total": files_total,
            "files_completed": files_completed,
            "files_remaining": remaining,
            "current_files": list(current_files)[:6],
            "mode": mode,
            "active_workers": max(1, int(active_workers)),
            "max_workers": max(
                1, min(6, int(getattr(settings, "max_parallel_slice_workers", 3) or 1))
            ),
            "active_agents": [specialist_agent_id] * max(1, int(active_workers)),
            "retry_count": retry_count,
            "last_file_completed": last_file,
            "last_activity_at": datetime.now(UTC).isoformat(),
            "avg_seconds_per_file": round(avg_s_per_file, 1) if avg_s_per_file else None,
            "estimated_remaining_seconds": est_rem,
        }
        try:
            await asyncio.to_thread(
                pb._pkg().storage.merge_mission_metadata_fields,
                settings,
                mission_id,
                {
                    "live_execution": metadata["live_execution"],
                    **(
                        {
                            "file_promotion_states": metadata["file_promotion_states"],
                            "file_promotion_summary": metadata["file_promotion_summary"],
                        }
                        if "file_promotion_states" in metadata
                        else {}
                    ),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("live_execution persist skipped for %s: %s", mission_id, exc)

    async def _generate_slice_files(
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

        target_files = [str(f) for f in (slice_spec.get("files") or []) if str(f).strip()]
        normalized_kind = str(task_kind or "codegen").strip().lower()
        if normalized_kind in {"codegen", "retry"}:
            thinking_level = mission_codegen_thinking_level
        else:
            thinking_level = select_adaptive_thinking_level(target_files, task_kind=task_kind)
        tok_think = current_thinking_level.set(thinking_level)
        tok_phase = current_phase_category.set(task_kind)
        try:
            slice_ctx: dict[str, Any] = {
                **_mission_context(mission, metadata),
                "feature_contract": metadata.get("feature_contract"),
                "mission_contract": mission_contract,
                "specialist_plan": normalized_plan,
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
            if all_slice_files:
                slice_ctx["files_from_earlier_slices"] = pb._earlier_slice_files_for_prompt(
                    all_slice_files, exclude=set(slice_spec.get("files") or [])
                )
            if aim_summary:
                slice_ctx["application_intelligence_map"] = aim_summary
            if knowledge_context:
                slice_ctx["knowledge_context"] = knowledge_context
            if knowledge_pack_block:
                slice_ctx["knowledge_pack_block"] = knowledge_pack_block
            if port_source_logicnodes:
                slice_ctx["port_source_logicnodes"] = port_source_logicnodes
                slice_ctx["port_source_language"] = metadata.get("port_source_language", "")
                slice_ctx["port_target_language"] = metadata.get("port_target_language", "")
            for stable_key in (
                "standards_dossier",
                "security_architecture_spec",
                "visual_design_brief",
                "audio_design_brief",
                "specialty_briefs",
                "pod_e_analysis",
            ):
                if isinstance(metadata.get(stable_key), dict):
                    slice_ctx[stable_key] = metadata[stable_key]
            out = await pb._pkg().generate_code_from_contract(
                mission_context=slice_ctx,
                specialist_agent_id=specialist_agent_id,
                mission_contract=mission_contract,
                logicnodes=list(port_source_logicnodes) if port_source_logicnodes else [],
                target_language=target_lang,
            )
        finally:
            current_thinking_level.reset(tok_think)
            current_phase_category.reset(tok_phase)
        output = dict(out) if isinstance(out, dict) else {}
        code_text = str(output.get("code") or output.get("generated_code") or "")
        parsed_entries = parse_file_bundle(code_text) if code_text else []
        parsed: dict[str, str] = {}
        if isinstance(parsed_entries, dict):
            parsed = {str(k): str(v) for k, v in parsed_entries.items()}
        elif isinstance(parsed_entries, list):
            for entry in parsed_entries:
                if isinstance(entry, dict) and entry.get("path") and entry.get("content") is not None:
                    parsed[str(entry["path"])] = str(entry["content"])
        from ..workspace import _is_synthetic_generated_placeholder

        slice_expected = [str(f) for f in (slice_spec.get("files") or []) if str(f).strip()]
        if parsed and (
            bool(slice_expected) or any(not _is_synthetic_generated_placeholder(p) for p in parsed)
        ):
            parsed = {
                p: c for p, c in parsed.items() if not _is_synthetic_generated_placeholder(p)
            }
        if list(parsed) == ["inline_source.txt"]:
            parsed = {}
        if not parsed and code_text:
            if len(slice_expected) > 1:
                parsed = {}
            else:
                raw_out_filename = str(output.get("filename") or "").strip()
                if raw_out_filename and _is_synthetic_generated_placeholder(raw_out_filename):
                    raw_out_filename = ""
                if len(slice_expected) == 1:
                    fallback_name = slice_expected[0]
                else:
                    fallback_name = raw_out_filename or pb._default_entry_filename(target_lang)
                if not _is_synthetic_generated_placeholder(fallback_name):
                    parsed = {fallback_name: code_text}
        return parsed, output

    async def _slice_codegen(
        *,
        slice_spec: dict[str, Any],
        context_pack: dict[str, Any],
        ws: Any,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        from ..broker_throttle import effective_parallel_workers
        from ..slice_quality_gate import record_file_promotion_states, validate_slice_files

        nonlocal last_slice_output
        slice_files = [str(f) for f in (slice_spec.get("files") or []) if str(f).strip()]
        t_start = time.monotonic()
        base_workers = max(
            1, min(6, int(getattr(settings, "max_parallel_slice_workers", 3) or 1))
        )
        direct_parallel = (
            pb._should_direct_parallel_slice(slice_files, target_lang)
            and effective_parallel_workers(base_workers, agent_target=specialist_agent_id) > 1
        )
        if direct_parallel:
            parsed: dict[str, str] = {}
            last_slice_output = {}
            files_needing_recovery = list(slice_files)
            recovery_task_kind = "codegen"
            gate = validate_slice_files(
                slice_id=str(slice_spec.get("id") or ""),
                expected_files=slice_files,
                generated_files=parsed,
                accumulated_files=all_slice_files,
            )
        else:
            await _persist_live_execution(
                slice_spec=slice_spec,
                files_total=len(slice_files) or 1,
                files_completed=0,
                current_files=slice_files[:4],
                mode="slice",
                active_workers=1,
            )
            parsed, last_slice_output = await _generate_slice_files(
                slice_spec, context_pack, metadata
            )
            if parsed:
                record_file_promotion_states(metadata, {p: "generated" for p in parsed})

            gate = validate_slice_files(
                slice_id=str(slice_spec.get("id") or ""),
                expected_files=slice_files,
                generated_files=parsed,
                accumulated_files=all_slice_files,
            )
            record_file_promotion_states(metadata, gate["file_states"])

            files_needing_recovery = []
            if not parsed and len(slice_files) > 1:
                files_needing_recovery = list(slice_files)
            else:
                for missing_path in gate["missing_files"]:
                    if missing_path not in files_needing_recovery:
                        files_needing_recovery.append(missing_path)
                for trunc_path in gate["truncated_files"]:
                    if trunc_path in slice_files and trunc_path not in files_needing_recovery:
                        files_needing_recovery.append(trunc_path)
            recovery_task_kind = ""

        if files_needing_recovery:
            base_workers = max(
                1, min(6, int(getattr(settings, "max_parallel_slice_workers", 3) or 1))
            )
            recovery_workers = min(
                len(files_needing_recovery),
                effective_parallel_workers(base_workers, agent_target=specialist_agent_id),
            )
            LOGGER.warning(
                "mission %s slice %s recovering %d missing/truncated file(s) with %d parallel worker(s): %s",
                mission_id,
                slice_spec.get("id"),
                len(files_needing_recovery),
                recovery_workers,
                files_needing_recovery,
            )
            sem = asyncio.Semaphore(recovery_workers)
            in_flight: list[str] = []
            completed_count = len(slice_files) - len(files_needing_recovery)
            rec_lock = asyncio.Lock()

            async def _recover_one(file_path: str) -> None:
                nonlocal last_slice_output, completed_count
                async with sem:
                    async with rec_lock:
                        in_flight.append(file_path)
                        await _persist_live_execution(
                            slice_spec=slice_spec,
                            files_total=len(slice_files) or 1,
                            files_completed=max(0, completed_count),
                            current_files=list(in_flight),
                            mode="per_file_parallel" if recovery_workers > 1 else "repair",
                            active_workers=max(1, len(in_flight)),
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
                            file_spec,
                            context_pack,
                            metadata,
                            prior_files=parsed,
                            task_kind=(
                                recovery_task_kind
                                or ("repair" if file_path in gate["truncated_files"] else "retry")
                            ),
                        )
                        async with rec_lock:
                            if file_output:
                                last_slice_output = file_output
                            for path, content in file_parsed.items():
                                key = file_path if len(file_parsed) == 1 else path
                                parsed[key] = content
                            record_file_promotion_states(
                                metadata, {file_path: "generated"} if file_path in parsed else {}
                            )
                            completed_count += 1
                            elapsed = max(0.1, time.monotonic() - t_start)
                            avg_s = elapsed / max(1, completed_count)
                            await _persist_live_execution(
                                slice_spec=slice_spec,
                                files_total=len(slice_files) or 1,
                                files_completed=min(len(slice_files) or 1, completed_count),
                                current_files=[p for p in in_flight if p != file_path],
                                mode="per_file_parallel" if recovery_workers > 1 else "repair",
                                active_workers=max(1, len(in_flight) - 1),
                                retry_count=len(files_needing_recovery),
                                last_file=file_path,
                                avg_s_per_file=avg_s,
                            )
                    finally:
                        async with rec_lock:
                            if file_path in in_flight:
                                in_flight.remove(file_path)

            await asyncio.gather(*(_recover_one(fp) for fp in files_needing_recovery))
            if parsed:
                last_slice_output = {
                    **last_slice_output,
                    "per_file_retry": True,
                    "recovery_workers": recovery_workers,
                    "file_count": len(parsed),
                }
            gate = validate_slice_files(
                slice_id=str(slice_spec.get("id") or ""),
                expected_files=slice_files,
                generated_files=parsed,
                accumulated_files=all_slice_files,
            )
            record_file_promotion_states(metadata, gate["file_states"])

        metadata.setdefault("slice_quality_gates", []).append(gate)
        all_slice_files.update(parsed)
        await _persist_live_execution(
            slice_spec=slice_spec,
            files_total=len(slice_files) or len(parsed) or 1,
            files_completed=len(parsed),
            current_files=[],
            mode="slice",
            active_workers=1,
            last_file=sorted(parsed.keys())[-1] if parsed else None,
            avg_s_per_file=(time.monotonic() - t_start) / max(1, len(parsed)),
        )
        try:
            await asyncio.to_thread(
                pb._pkg().storage.record_support_agent_action,
                settings,
                mission_id=mission_id,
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
                mission_id,
                gate.get("slice_id"),
                exc,
            )
        return {"files": parsed, "output": last_slice_output}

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
            all_slice_files=all_slice_files,
            generate_slice_files_fn=_generate_slice_files,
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
        max_parallel_workers=max(
            1, min(6, int(getattr(settings, "max_parallel_slice_workers", 3) or 1))
        ),
    )
    if slice_outcome.get("no_output"):
        empty_output = {
            **last_slice_output,
            "source": last_slice_output.get("source") or "fallback",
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
    merged_fields: dict[str, Any] = {}
    fallback_filename = str(last_slice_output.get("filename") or "")
    if all_slice_files and (greenfield or bound_ws is None):
        from ..file_tree import resolve_primary_filename, serialize_file_tree

        bundle_items = [
            {"path": path, "content": content} for path, content in all_slice_files.items()
        ]
        bundle_code = serialize_file_tree(bundle_items)
        file_entries = [{"path": path} for path in all_slice_files]
        resolved = resolve_primary_filename(
            bundle_items, target_lang, fallback_filename, fallback_filename
        )
        primary = resolved if resolved and resolved != fallback_filename else ""
        merged_fields = {
            "generated_code": bundle_code,
            "files": file_entries,
            "file_count": len(all_slice_files),
            **({"filename": primary} if primary else {}),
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
            bundle_items, target_lang, fallback_filename, fallback_filename
        )
        if resolved and resolved != fallback_filename:
            merged_fields["filename"] = resolved
    else:
        bundle_code = str(last_slice_output.get("code") or "")
    generated_output = {
        **last_slice_output,
        **merged_fields,
        "code": bundle_code,
        "code_length_chars": len(bundle_code),
        "language": target_lang,
        "specialist_agent_id": specialist_agent_id,
        "slice_count": len(slice_outcome.get("slices_completed") or []),
    }
    metadata["generated_output"] = generated_output
    return generated_output, False
