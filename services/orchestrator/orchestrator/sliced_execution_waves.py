"""DAG wave planning, change-order, and migration-note helpers for sliced execution.

Extracted from :mod:`orchestrator.sliced_execution`.
"""
from __future__ import annotations

import heapq
import inspect
import logging
from datetime import UTC, datetime
from typing import Any

LOGGER = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


def _remap_slice_dependencies(
    slices: list[dict[str, Any]], remap: dict[str, list[str]]
) -> None:
    for spec in slices:
        deps = spec.get("depends_on")
        if not isinstance(deps, list) or not deps:
            continue
        expanded: list[str] = []
        seen: set[str] = set()
        for d in deps:
            d_str = str(d).strip()
            for target in remap.get(d_str, [d_str]):
                if target not in seen:
                    seen.add(target)
                    expanded.append(target)
        spec["depends_on"] = expanded


def auto_subdivide_oversized_slices(
    slices: list[dict[str, Any]],
    *,
    max_files_per_slice: int = 4,
) -> list[dict[str, Any]]:
    """Split any slice declaring > ``max_files_per_slice`` files into parallel sub-slices.

    Each sub-slice inherits the parent's ``depends_on`` and owns a strictly disjoint
    subset of files so ``group_slices_into_waves`` can run them concurrently across
    bounded workers while avoiding provider output-cap JSON truncation. Downstream
    ``depends_on`` references to a split parent are remapped to all its sub-slices.
    """
    cap = max(1, int(max_files_per_slice or 4))
    result: list[dict[str, Any]] = []
    remap: dict[str, list[str]] = {}
    for raw in slices:
        if not isinstance(raw, dict):
            continue
        sid = str(raw.get("id") or "slice").strip()
        files = [str(f).strip() for f in (raw.get("files") or []) if str(f).strip()]
        if len(files) <= cap:
            result.append(dict(raw))
            continue
        chunks = [files[i : i + cap] for i in range(0, len(files), cap)]
        part_ids: list[str] = []
        for part_idx, chunk in enumerate(chunks, start=1):
            pid = f"{sid}-part-{part_idx}"
            part_ids.append(pid)
            sub = dict(raw)
            sub["id"] = pid
            sub["title"] = f"{raw.get('title') or sid} (part {part_idx}/{len(chunks)})"
            sub["files"] = chunk
            sub["_parent_slice_id"] = sid
            result.append(sub)
        remap[sid] = part_ids
    if remap:
        _remap_slice_dependencies(result, remap)
    return result


def extract_mission_slices(metadata: dict[str, Any]) -> list[dict[str, Any]]:
    """Return ordered raw slice dicts from charter, feature contract, or metadata."""
    candidates: list[Any] = []
    charter = metadata.get("mission_charter")
    if isinstance(charter, dict):
        candidates.append(charter.get("slices"))
    feature_contract = metadata.get("feature_contract")
    if isinstance(feature_contract, dict):
        candidates.append(feature_contract.get("slices"))
    candidates.append(metadata.get("slices"))
    for raw in candidates:
        if isinstance(raw, list) and any(isinstance(item, dict) for item in raw):
            return [dict(item) for item in raw if isinstance(item, dict)]
    return []


def _build_slice_dependency_graph(
    normalized: list[dict[str, Any]], id_to_index: dict[str, int]
) -> tuple[list[int], list[list[int]]]:
    n = len(normalized)
    in_degree = [0] * n
    dependents: list[list[int]] = [[] for _ in range(n)]
    for idx, item in enumerate(normalized):
        deps = item.get("depends_on") or []
        if not isinstance(deps, list):
            continue
        seen_deps: set[int] = set()
        for raw_dep in deps:
            dep_idx = id_to_index.get(str(raw_dep or "").strip())
            if dep_idx is None or dep_idx == idx or dep_idx in seen_deps:
                continue
            seen_deps.add(dep_idx)
            dependents[dep_idx].append(idx)
            in_degree[idx] += 1
    return in_degree, dependents


def topological_sort_slices(slices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sort slices topologically by ``depends_on`` with deterministic tie-breaking.

    Unknown dependency IDs are ignored, and any cyclic remainder falls back to its
    original relative order instead of raising.
    """
    normalized: list[dict[str, Any]] = []
    id_to_index: dict[str, int] = {}
    for idx, item in enumerate(slices):
        if not isinstance(item, dict):
            continue
        copy_item = dict(item)
        slice_id = str(copy_item.get("id") or f"slice-{idx + 1}").strip()
        copy_item["id"] = slice_id
        normalized.append(copy_item)
        id_to_index.setdefault(slice_id, len(normalized) - 1)

    n = len(normalized)
    if n <= 1:
        return normalized

    in_degree, dependents = _build_slice_dependency_graph(normalized, id_to_index)
    ready: list[int] = [i for i in range(n) if in_degree[i] == 0]
    heapq.heapify(ready)
    ordered_indices: list[int] = []
    visited = [False] * n
    while ready:
        current = heapq.heappop(ready)
        visited[current] = True
        ordered_indices.append(current)
        for nxt in dependents[current]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                heapq.heappush(ready, nxt)
    if len(ordered_indices) < n:
        LOGGER.warning("Cycle detected in slice dependencies; preserving remaining input order.")
        ordered_indices.extend(idx for idx in range(n) if not visited[idx])
    return [normalized[idx] for idx in ordered_indices]


def _normalized_slice_files(slice_spec: dict[str, Any]) -> set[str]:
    files = slice_spec.get("files") or []
    result: set[str] = set()
    for item in files:
        cleaned = str(item or "").strip().replace("\\", "/").lstrip("/").lower()
        if cleaned:
            result.add(cleaned)
    return result


def _can_join_wave(
    spec: dict[str, Any],
    wave: list[dict[str, Any]],
    claimed_files: set[str],
    known_ids: set[str],
    completed_ids: set[str],
) -> tuple[bool, set[str]]:
    deps = [str(d).strip() for d in (spec.get("depends_on") or []) if str(d).strip() in known_ids]
    if not all(dep in completed_ids for dep in deps):
        return False, set()
    slice_files = _normalized_slice_files(spec)
    if not slice_files:
        return (not wave), slice_files
    if wave and not _normalized_slice_files(wave[0]):
        return False, slice_files
    return slice_files.isdisjoint(claimed_files), slice_files


def group_slices_into_waves(ordered_slices: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group topologically ordered slices into dependency-safe parallel waves.

    Two slices share a wave only when:
    1. Every ``depends_on`` ID completed in a strictly earlier wave.
    2. Their normalized target ``files`` sets are strictly disjoint.
    Slices declaring zero target files serialize alone so parallel workers can
    never race on an undeclared file.
    """
    pending = list(ordered_slices)
    known_ids = {str(s.get("id") or "") for s in pending if s.get("id")}
    completed_ids: set[str] = set()
    waves: list[list[dict[str, Any]]] = []

    while pending:
        wave: list[dict[str, Any]] = []
        claimed_files: set[str] = set()
        remaining: list[dict[str, Any]] = []
        for spec in pending:
            can_join, slice_files = _can_join_wave(spec, wave, claimed_files, known_ids, completed_ids)
            if can_join:
                wave.append(spec)
                claimed_files.update(slice_files)
            else:
                remaining.append(spec)
        if not wave:
            wave.append(remaining.pop(0))
        waves.append(wave)
        completed_ids.update(str(spec.get("id") or "") for spec in wave if spec.get("id"))
        pending = remaining
    return waves


def _append_slice_event(
    metadata: dict[str, Any],
    *,
    event_type: str,
    agent_id: str,
    slice_id: str,
    details: dict[str, Any],
) -> None:
    events = metadata.setdefault("chain_events", [])
    if isinstance(events, list):
        events.append(
            {
                "event_type": event_type,
                "agent_id": agent_id,
                "timestamp": _utc_now(),
                "details": {"slice_id": slice_id, **details},
            }
        )


def _persist_metadata_sync(
    storage_module: Any,
    settings: Any,
    mission_id: str,
    meta: dict[str, Any],
    partial_keys: tuple[str, ...] | None = None,
) -> None:
    if storage_module is None or settings is None:
        return
    merger = getattr(storage_module, "merge_mission_metadata_fields", None)
    if callable(merger) and partial_keys:
        patch = {k: meta[k] for k in partial_keys if k in meta}
        if patch:
            merger(settings, mission_id, patch)
            return
    updater = getattr(storage_module, "update_mission_metadata", None)
    if callable(updater):
        updater(settings, mission_id, meta)


def _extract_files_and_cost(result: Any) -> tuple[dict[str, str], float]:
    if not isinstance(result, dict):
        return {}, 0.0
    cost = float(result.get("cost_usd") or 0.0)
    raw_files = result.get("files")
    if isinstance(raw_files, dict):
        return {str(k): str(v) for k, v in raw_files.items()}, cost
    if isinstance(raw_files, list):
        extracted: dict[str, str] = {}
        for item in raw_files:
            if not isinstance(item, dict):
                continue
            path = str(item.get("path") or "").strip()
            content = item.get("content")
            if path and content is not None:
                extracted[path] = str(content)
        if extracted:
            return extracted, cost
    if all(isinstance(k, str) and isinstance(v, str) for k, v in result.items()):
        excluded = {"status", "output", "summary", "verdict"}
        return {k: v for k, v in result.items() if k not in excluded}, cost
    return {}, cost


def _compute_diff_stat(ws: Any) -> dict[str, Any]:
    if ws is None:
        return {"files_changed": 0}
    try:
        modified = ws.modified_files("baseline")
    except Exception:  # noqa: BLE001
        modified = []
    return {"files_changed": len(modified), "modified_files": list(modified)}


def apply_slice_change_order(
    metadata: dict[str, Any],
    updated_slices: list[dict[str, Any]],
    *,
    reason: str = "",
) -> dict[str, Any]:
    """Replace uncompleted slices while preserving already-completed slice history and commits."""
    completed_list = [
        item for item in (metadata.get("slices_completed") or []) if isinstance(item, dict)
    ]
    completed_ids = {str(item.get("id")) for item in completed_list if item.get("id")}
    existing_by_id = {
        str(item.get("id")): dict(item)
        for item in extract_mission_slices(metadata)
        if item.get("id")
    }

    preserved_completed: list[dict[str, Any]] = []
    for rec in completed_list:
        sid = str(rec.get("id") or "")
        if not sid:
            continue
        if sid in existing_by_id:
            preserved_completed.append(existing_by_id[sid])
        else:
            preserved_completed.append(
                {
                    "id": sid,
                    "title": rec.get("title") or sid,
                    "files": list(rec.get("files") or []),
                }
            )

    new_remaining = [
        dict(item)
        for item in updated_slices
        if isinstance(item, dict) and str(item.get("id") or "") not in completed_ids
    ]
    merged_slices = [*preserved_completed, *new_remaining]

    metadata["slices"] = merged_slices
    if isinstance(metadata.get("mission_charter"), dict):
        metadata["mission_charter"]["slices"] = [dict(s) for s in merged_slices]
    if isinstance(metadata.get("feature_contract"), dict):
        metadata["feature_contract"]["slices"] = [dict(s) for s in merged_slices]

    metadata["slice_paused"] = False
    metadata.pop("pause_requested", None)
    metadata.pop("pause_after_slice", None)

    change_orders = metadata.setdefault("slice_change_orders", [])
    if isinstance(change_orders, list):
        change_orders.append(
            {
                "applied_at": _utc_now(),
                "reason": reason,
                "preserved_slice_ids": [str(item.get("id")) for item in preserved_completed],
                "updated_remaining_ids": [str(item.get("id")) for item in new_remaining],
            }
        )
    return {
        "preserved_slice_ids": [str(item.get("id")) for item in preserved_completed],
        "updated_remaining_ids": [str(item.get("id")) for item in new_remaining],
        "total_slices": len(merged_slices),
    }


def generate_migration_notes(mission_id: str, metadata: dict[str, Any]) -> str:
    """Render structured ``MIGRATION_NOTES.md`` from mission SOW, slices, and gate reports."""
    mission_contract = metadata.get("mission_contract")
    contract = mission_contract if isinstance(mission_contract, dict) else {}
    charter = metadata.get("mission_charter")
    charter_dict = charter if isinstance(charter, dict) else {}

    title = str(contract.get("title") or charter_dict.get("title") or mission_id)
    objective = str(
        contract.get("objective")
        or charter_dict.get("objective")
        or "Automated software modification delivered by theFactory."
    )
    mission_type = str(metadata.get("mission_type") or charter_dict.get("mission_type") or "BUILD_NEW")
    generated_output = metadata.get("generated_output")
    generated_lang = (
        str(generated_output.get("language") or "").strip()
        if isinstance(generated_output, dict)
        else ""
    )
    raw_feature_contract = metadata.get("feature_contract")
    feature_contract = raw_feature_contract if isinstance(raw_feature_contract, dict) else {}
    fc_languages = feature_contract.get("target_languages")
    first_fc_lang = (
        next((str(item).strip() for item in fc_languages if str(item or "").strip()), "")
        if isinstance(fc_languages, list)
        else ""
    )
    target_language = next(
        (
            candidate
            for candidate in (
                str(metadata.get("port_target_language") or "").strip(),
                generated_lang,
                str(metadata.get("requested_target_language") or "").strip(),
                str(metadata.get("inferred_requested_target_language") or "").strip(),
                str(contract.get("target_language") or "").strip(),
                str(feature_contract.get("recommended_target_language") or "").strip(),
                first_fc_lang,
            )
            if candidate
        ),
        "python",
    )

    lines = [
        f"# Migration Notes — {title}",
        "",
        f"- **Mission ID**: `{mission_id}`",
        f"- **Mission Type**: `{mission_type}`",
        f"- **Target Language**: `{target_language}`",
        f"- **Generated At**: `{_utc_now()}`",
        "",
        "## Objective",
        "",
        objective,
        "",
    ]

    completed_slices = [
        item for item in (metadata.get("slices_completed") or []) if isinstance(item, dict)
    ]
    lines.append("## Executed Slices")
    lines.append("")
    if completed_slices:
        lines.extend(
            [
                "| Slice ID | Title | Verdict | Commit SHA | Files |",
                "|---|---|---|---|---|",
            ]
        )
        for sl in completed_slices:
            files_str = ", ".join(str(f) for f in (sl.get("files") or [])) or "-"
            sha = str(sl.get("commit_sha") or "-")[:12] or "-"
            lines.append(
                f"| `{sl.get('id')}` | {sl.get('title') or '-'} | "
                f"`{sl.get('verdict') or 'PRESERVED'}` | `{sha}` | {files_str} |"
            )
    else:
        lines.append("Executed as a single-shot delivery (no explicit slice breakdown).")
    lines.append("")

    runtime_qc = metadata.get("runtime_qc_report")
    preservation = None
    for candidate_pres in (
        metadata.get("preservation_report"),
        runtime_qc.get("preservation_gate") if isinstance(runtime_qc, dict) else None,
        runtime_qc.get("preservation") if isinstance(runtime_qc, dict) else None,
    ):
        if isinstance(candidate_pres, dict) and candidate_pres:
            preservation = candidate_pres
            break
    lines.append("## Behaviour Preservation & Verification")
    lines.append("")
    if isinstance(preservation, dict) and preservation:
        lines.append(f"- **Preservation Verdict**: `{preservation.get('verdict', 'UNKNOWN')}`")
        lines.append(f"- **Baseline Regressions**: `{len(preservation.get('regressions') or [])}`")
        if preservation.get("reason"):
            lines.append(f"- **Notes**: {preservation.get('reason')}")
    else:
        lines.append("- **Preservation Verdict**: Not applicable or no brownfield baseline attached.")

    eq_report = metadata.get("equivalence_report")
    if isinstance(eq_report, dict) and eq_report:
        lines.append(f"- **Equivalence Status**: `{eq_report.get('status', 'unknown')}`")

    lines.append("")
    lines.append("## Dependencies & Supply Chain")
    lines.append("")
    sbom_delta = metadata.get("sbom_delta")
    if isinstance(sbom_delta, dict) and sbom_delta:
        lines.append(
            f"- **SBOM Delta**: added={len(sbom_delta.get('added') or [])}, "
            f"removed={len(sbom_delta.get('removed') or [])}"
        )
    else:
        lines.append("- **SBOM Delta**: No dependency manifest changes recorded.")

    pr_res = metadata.get("github_pr_result")
    if isinstance(pr_res, dict) and pr_res.get("pr_url"):
        lines.extend(
            [
                "",
                "## Pull Request Delivery",
                "",
                f"- **Pull Request**: {pr_res.get('pr_url')}",
            ]
        )

    lines.append("")
    return "\n".join(lines)


def build_accepted_version_snapshot(
    *,
    project_id: str,
    mission_id: str,
    ws: Any | None = None,
    git_commit: str | None = None,
    bundle_digest: str | None = None,
    sow_digest: str | None = None,
    workspace_files: list[str] | None = None,
    migration_files: list[str] | None = None,
    tested_recovery_migrations: list[str] | set[str] | None = None,
    external_effects: list[dict[str, Any] | str] | None = None,
    promote_current: bool = False,
    review_passed: bool = False,
) -> dict[str, Any]:
    """Assemble an accepted-version timeline entry with separate code/data/external plans.

    ``is_current`` stays False until ``promote_current=True`` AND ``review_passed=True``.
    """
    from .workspace import build_version_restore_plan

    resolved_commit = git_commit
    resolved_ws_id = None
    if ws is not None:
        resolved_ws_id = getattr(ws, "workspace_id", None)
        if not resolved_commit and hasattr(ws, "current_head"):
            resolved_commit = ws.current_head()

    version_stub = {
        "git_commit": resolved_commit or "",
        "version_id": "",
    }
    plans = build_version_restore_plan(
        version_record=version_stub,
        workspace_files=workspace_files,
        migration_files=migration_files,
        tested_recovery_migrations=tested_recovery_migrations,
        external_effects=external_effects,
    )
    return {
        "project_id": project_id,
        "mission_id": mission_id,
        "workspace_id": resolved_ws_id,
        "git_commit": resolved_commit,
        "bundle_digest": bundle_digest,
        "sow_digest": sow_digest,
        "promote_current": bool(promote_current and review_passed),
        "code_plan": plans["code_plan"],
        "data_plan": plans["data_plan"],
        "external_effects": plans["external_effects_plan"],
    }
