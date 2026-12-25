"""Incremental wave-boundary TypeScript compile gate for sliced specialist codegen."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

LOGGER = logging.getLogger(__name__)


async def _run_wave_ts_gate(
    *,
    mission_id: str,
    target_lang: str,
    settings: Any,
    all_slice_files: dict[str, str],
    generate_slice_files_fn: Any,
    wave_index: int,
    total_waves: int,
    wave_slice_ids: list[str],
    wave_files: list[str],
    ws: Any,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """Run explicit PASS/FAIL/BLOCKED/NOT_EXECUTED TypeScript gate with 1-pass monotonic repair."""
    base_record: dict[str, Any] = {
        "wave_index": wave_index,
        "total_waves": total_waves,
        "slice_ids": list(wave_slice_ids),
        "wave_files": list(wave_files),
        "gate": "wave_ts_typecheck",
    }
    if target_lang != "typescript" or len(all_slice_files) < 4:
        return {
            **base_record,
            "status": "NOT_EXECUTED",
            "reason": (
                "insufficient_typescript_files"
                if target_lang == "typescript"
                else "non_typescript_target"
            ),
        }
    ts_count = sum(1 for p in all_slice_files if p.lower().endswith((".ts", ".tsx")))
    if ts_count == 0 and "tsconfig.json" not in all_slice_files:
        return {**base_record, "status": "NOT_EXECUTED", "reason": "no_typescript_or_tsconfig"}

    from ..file_tree import serialize_file_tree
    from ..rqca_agent import run_typescript_compile_check
    from ..rqca_repair import (
        build_surgical_repair_context,
        execution_error_count,
        extract_failing_files,
    )

    bundle_items = [{"path": p, "content": c} for p, c in all_slice_files.items()]
    bundle_code = serialize_file_tree(bundle_items)
    probe_out: dict[str, Any] = {
        "generated_code": bundle_code,
        "filename": "vite.config.ts" if "vite.config.ts" in all_slice_files else next(iter(all_slice_files)),
        "language": target_lang,
        "provisioning_manifest": metadata.get("provisioning_manifest"),
    }
    res = await run_typescript_compile_check(
        mission_id=mission_id,
        generated_output=probe_out,
        language=target_lang,
        settings=settings,
    )
    init_status = str(res.get("status") or "BLOCKED").upper()
    if init_status == "NOT_EXECUTED":
        return {
            **base_record,
            "status": "NOT_EXECUTED",
            "reason": res.get("reason") or "typescript_check_not_executed",
        }
    if init_status == "BLOCKED":
        return {
            **base_record,
            "status": "BLOCKED",
            "reason": res.get("reason") or "typescript_check_blocked",
        }
    if init_status == "PASS":
        return {
            **base_record,
            "status": "PASS",
            "error_count_before": 0,
            "error_count_after": 0,
            "errors_by_file": {},
            "partial_repair_retained": False,
            "repaired_files": [],
            "external_deps_stubbed": list(res.get("external_deps_stubbed") or []),
            "verified_scope_detail": res.get("verified_scope_detail"),
        }

    before_errs = execution_error_count(res)
    errors_by_file = (
        res.get("diagnostic_errors_by_file")
        if isinstance(res.get("diagnostic_errors_by_file"), dict)
        else {}
    )
    stubbed = (
        res.get("external_deps_stubbed")
        if isinstance(res.get("external_deps_stubbed"), list)
        else []
    )
    wave_set = set(wave_files)
    all_items = [{"path": p, "content": c} for p, c in all_slice_files.items()]
    failing = extract_failing_files(
        str(res.get("stderr_preview") or ""),
        str(res.get("stdout_preview") or ""),
        all_items,
    )
    ranked_failing = sorted(
        [p for p in dict.fromkeys([*errors_by_file.keys(), *failing]) if p in wave_set],
        key=lambda p: -int(errors_by_file.get(p, 0)),
    )[:4]
    if not ranked_failing:
        return {
            **base_record,
            "status": "FAIL",
            "reason": "errors_outside_wave_files",
            "error_count_before": before_errs,
            "error_count_after": before_errs,
            "errors_by_file": errors_by_file,
            "partial_repair_retained": False,
            "repaired_files": [],
            "external_deps_stubbed": stubbed,
        }

    repair_ctx = build_surgical_repair_context(
        execution=res,
        generated_code=bundle_code,
        attempt=1,
        max_attempts=1,
    )
    repair_spec = {
        "id": f"wave-{wave_index}-ts-repair",
        "title": f"Wave {wave_index}/{total_waves} TypeScript Incremental Repair",
        "files": ranked_failing,
        "description": (
            "Fix the TypeScript compiler errors reported at the end of wave "
            f"{wave_index} ({', '.join(wave_slice_ids)}) while preserving exports and contracts.\n"
            f"Diagnostics:\n{repair_ctx.get('stdout_preview') or repair_ctx.get('stderr_preview') or ''}"
        )[:6000],
    }
    rep_parsed, _ = await generate_slice_files_fn(
        repair_spec,
        {},
        metadata,
        prior_files={p: all_slice_files[p] for p in ranked_failing if p in all_slice_files},
        task_kind="repair",
    )
    if not rep_parsed:
        return {
            **base_record,
            "status": "FAIL",
            "reason": "repair_returned_empty",
            "error_count_before": before_errs,
            "error_count_after": before_errs,
            "errors_by_file": errors_by_file,
            "partial_repair_retained": False,
            "repaired_files": [],
            "external_deps_stubbed": stubbed,
        }

    ranked_set = set(ranked_failing)
    updated_wave_files = {
        p: c for p, c in rep_parsed.items() if p in ranked_set and c.strip()
    }
    if not updated_wave_files:
        return {
            **base_record,
            "status": "FAIL",
            "reason": "repair_modified_no_target_files",
            "error_count_before": before_errs,
            "error_count_after": before_errs,
            "errors_by_file": errors_by_file,
            "partial_repair_retained": False,
            "repaired_files": [],
            "external_deps_stubbed": stubbed,
        }
    candidate = {**all_slice_files, **updated_wave_files}
    cand_code = serialize_file_tree([{"path": p, "content": c} for p, c in candidate.items()])
    res_after = await run_typescript_compile_check(
        mission_id=mission_id,
        generated_output={**probe_out, "generated_code": cand_code},
        language=target_lang,
        settings=settings,
    )
    after_status = str(res_after.get("status") or "BLOCKED").upper()
    if after_status in {"BLOCKED", "NOT_EXECUTED"}:
        return {
            **base_record,
            "status": "BLOCKED",
            "reason": f"post_repair_check_not_live:{res_after.get('reason') or after_status}",
            "error_count_before": before_errs,
            "error_count_after": before_errs,
            "errors_by_file": errors_by_file,
            "partial_repair_retained": False,
            "repaired_files": [],
            "external_deps_stubbed": stubbed,
        }
    after_errs = 0 if after_status == "PASS" else execution_error_count(res_after)
    after_by_file = (
        {}
        if after_status == "PASS"
        else (
            res_after.get("diagnostic_errors_by_file")
            if isinstance(res_after.get("diagnostic_errors_by_file"), dict)
            else {}
        )
    )
    partial_retained = False
    repaired_files: list[str] = []
    if after_errs < before_errs:
        all_slice_files.update(updated_wave_files)
        repaired_files = sorted(updated_wave_files.keys())
        partial_retained = after_errs > 0
        if ws is not None and updated_wave_files:
            await asyncio.to_thread(
                ws.write_files,
                updated_wave_files,
                message=(
                    f"mission {mission_id}: wave {wave_index} ts gate repair "
                    f"({before_errs}->{after_errs} errors)"
                ),
            )
        LOGGER.info(
            "mission %s wave %d/%d ts gate reduced errors %d -> %d (%s)",
            mission_id,
            wave_index,
            total_waves,
            before_errs,
            after_errs,
            repaired_files,
        )

    return {
        **base_record,
        "status": "PASS" if after_errs == 0 else "FAIL",
        "error_count_before": before_errs,
        "error_count_after": after_errs,
        "errors_by_file": after_by_file,
        "partial_repair_retained": partial_retained,
        "repaired_files": repaired_files,
        "external_deps_stubbed": list(res_after.get("external_deps_stubbed") or stubbed),
    }
