"""Incremental wave-boundary TypeScript compile gate for sliced specialist codegen."""

from __future__ import annotations

import asyncio
import logging
import posixpath
import re
import time
from typing import Any

LOGGER = logging.getLogger(__name__)


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list_or_empty(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _classify_wave_ts_initial(
    base_record: dict[str, Any],
    res: dict[str, Any],
) -> dict[str, Any] | None:
    """Return a terminal wave gate payload when the initial compile check is not FAIL."""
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
            "external_deps_stubbed": list(_list_or_empty(res.get("external_deps_stubbed"))),
            "verified_scope_detail": res.get("verified_scope_detail"),
        }
    return None


def _wave_ts_fail_record(
    base_record: dict[str, Any],
    *,
    reason: str,
    before_errs: int,
    errors_by_file: dict[str, Any],
    stubbed: list[Any],
    status: str = "FAIL",
) -> dict[str, Any]:
    return {
        **base_record,
        "status": status,
        "reason": reason,
        "error_count_before": before_errs,
        "error_count_after": before_errs,
        "errors_by_file": errors_by_file,
        "partial_repair_retained": False,
        "repaired_files": [],
        "external_deps_stubbed": stubbed,
    }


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
    skip_reason = _wave_ts_skip_reason(target_lang, all_slice_files)
    if skip_reason is not None:
        return {**base_record, "status": "NOT_EXECUTED", "reason": skip_reason}

    from ..file_tree import serialize_file_tree
    from ..rqca_agent import run_typescript_compile_check
    from ..rqca_repair import (
        build_surgical_repair_context,
        execution_error_count,
        extract_failing_files,
    )

    bundle_code = serialize_file_tree(
        [{"path": p, "content": c} for p, c in all_slice_files.items()]
    )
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
    terminal = _classify_wave_ts_initial(base_record, res)
    if terminal is not None:
        return terminal

    before_errs = execution_error_count(res)
    errors_by_file = _dict_or_empty(res.get("diagnostic_errors_by_file"))
    stubbed = _list_or_empty(res.get("external_deps_stubbed"))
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
    if not ranked_failing and wave_index >= total_waves:
        ranked_failing = sorted(
            [p for p in dict.fromkeys([*errors_by_file.keys(), *failing]) if p in all_slice_files],
            key=lambda p: -int(errors_by_file.get(p, 0)),
        )[:4]
    if not ranked_failing:
        return _wave_ts_fail_record(
            base_record,
            reason="errors_outside_wave_files",
            before_errs=before_errs,
            errors_by_file=errors_by_file,
            stubbed=stubbed,
        )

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
        return _wave_ts_fail_record(
            base_record,
            reason="repair_returned_empty",
            before_errs=before_errs,
            errors_by_file=errors_by_file,
            stubbed=stubbed,
        )

    ranked_set = set(ranked_failing)
    updated_wave_files = {
        p: c for p, c in rep_parsed.items() if p in ranked_set and c.strip()
    }
    if not updated_wave_files:
        return _wave_ts_fail_record(
            base_record,
            reason="repair_modified_no_target_files",
            before_errs=before_errs,
            errors_by_file=errors_by_file,
            stubbed=stubbed,
        )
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
        return _wave_ts_fail_record(
            base_record,
            status="BLOCKED",
            reason=f"post_repair_check_not_live:{res_after.get('reason') or after_status}",
            before_errs=before_errs,
            errors_by_file=errors_by_file,
            stubbed=stubbed,
        )
    return await _finalize_wave_ts_repair(
        base_record=base_record,
        mission_id=mission_id,
        wave_index=wave_index,
        total_waves=total_waves,
        all_slice_files=all_slice_files,
        updated_wave_files=updated_wave_files,
        ws=ws,
        before_errs=before_errs,
        after_status=after_status,
        res_after=res_after,
        after_errs=0 if after_status == "PASS" else execution_error_count(res_after),
        stubbed=stubbed,
    )


def _wave_ts_skip_reason(target_lang: str, all_slice_files: dict[str, str]) -> str | None:
    if target_lang != "typescript":
        return "non_typescript_target"
    if len(all_slice_files) < 4:
        return "insufficient_typescript_files"
    ts_count = sum(1 for p in all_slice_files if p.lower().endswith((".ts", ".tsx")))
    if ts_count == 0 and "tsconfig.json" not in all_slice_files:
        return "no_typescript_or_tsconfig"
    return None


async def _finalize_wave_ts_repair(
    *,
    base_record: dict[str, Any],
    mission_id: str,
    wave_index: int,
    total_waves: int,
    all_slice_files: dict[str, str],
    updated_wave_files: dict[str, str],
    ws: Any,
    before_errs: int,
    after_status: str,
    res_after: dict[str, Any],
    after_errs: int,
    stubbed: list[Any],
) -> dict[str, Any]:
    after_by_file = (
        {}
        if after_status == "PASS"
        else _dict_or_empty(res_after.get("diagnostic_errors_by_file"))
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
    after_stubbed = _list_or_empty(res_after.get("external_deps_stubbed")) or stubbed
    return {
        **base_record,
        "status": "PASS" if after_errs == 0 else "FAIL",
        "error_count_before": before_errs,
        "error_count_after": after_errs,
        "errors_by_file": after_by_file,
        "partial_repair_retained": partial_retained,
        "repaired_files": repaired_files,
        "external_deps_stubbed": list(after_stubbed),
    }


_HTML_ASSET_REF_RE = re.compile(
    r"""<(?:link\b[^>]*\bhref|script\b[^>]*\bsrc)\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)


def _resolve_local_html_asset_ref(tag: str, raw_ref: str, base_dir: str) -> str | None:
    """Resolve a local HTML stylesheet/script reference to a bundle-relative path."""
    if not raw_ref or raw_ref.startswith(("http://", "https://", "//", "data:", "mailto:", "#")):
        return None
    if tag.startswith("<link") and "stylesheet" not in tag:
        return None
    clean_ref = raw_ref.split("?", 1)[0].split("#", 1)[0]
    if not clean_ref.lower().endswith((".css", ".js", ".mjs", ".ts", ".tsx", ".jsx")):
        return None
    if clean_ref.startswith("/"):
        resolved = clean_ref.lstrip("/")
    elif base_dir:
        resolved = posixpath.normpath(f"{base_dir}/{clean_ref}").lstrip("./")
    else:
        resolved = posixpath.normpath(clean_ref).lstrip("./")
    return None if resolved.startswith("..") else resolved


def _find_missing_html_assets(all_slice_files: dict[str, str]) -> list[str]:
    """Return missing local stylesheet/script paths referenced by generated HTML files."""
    existing = {p.replace("\\", "/").lstrip("./").lower() for p in all_slice_files}
    missing: list[str] = []
    seen: set[str] = set()
    for path, content in all_slice_files.items():
        norm_path = path.replace("\\", "/").lstrip("./")
        if not norm_path.lower().endswith((".html", ".htm")):
            continue
        base_dir = norm_path.rsplit("/", 1)[0] if "/" in norm_path else ""
        for match in _HTML_ASSET_REF_RE.finditer(content or ""):
            resolved = _resolve_local_html_asset_ref(
                match.group(0).lower(), match.group(1).strip(), base_dir
            )
            if resolved and resolved.lower() not in existing and resolved.lower() not in seen:
                seen.add(resolved.lower())
                missing.append(resolved)
    return missing


async def _reconcile_missing_html_assets(
    *,
    state: Any,
    ws: Any,
    metadata: dict[str, Any],
    recover_fn: Any,
) -> list[str]:
    """Generate missing local stylesheets/scripts referenced by generated HTML files."""
    missing_assets = _find_missing_html_assets(state.all_slice_files)
    if not missing_assets:
        return []
    LOGGER.warning(
        "mission %s reconciling %d missing HTML-referenced asset(s): %s",
        state.mission_id,
        len(missing_assets),
        missing_assets,
    )
    synth_spec = {
        "id": "slice-html-assets",
        "title": "HTML Referenced Stylesheets & Assets",
        "description": (
            "Generate the missing local stylesheet/script file(s) referenced directly by "
            "index.html so all markup IDs, classes, and layouts render properly."
        ),
        "files": missing_assets,
    }
    parsed: dict[str, str] = {}
    gate: dict[str, Any] = {"file_states": {}, "missing_files": missing_assets, "truncated_files": {}}
    await recover_fn(
        state,
        slice_spec=synth_spec,
        slice_files=missing_assets,
        context_pack={"referenced_by": "index.html"},
        metadata=metadata,
        parsed=parsed,
        gate=gate,
        files_needing_recovery=missing_assets,
        recovery_task_kind="codegen",
        t_start=time.monotonic(),
    )
    if not parsed:
        return []
    if ws is not None:
        try:
            await asyncio.to_thread(ws.write_files, parsed)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("mission %s failed writing reconciled HTML assets: %s", state.mission_id, exc)
    async with state.state_lock:
        state.all_slice_files.update(parsed)
    return sorted(parsed.keys())
