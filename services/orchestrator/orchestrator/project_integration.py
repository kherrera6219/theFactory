"""Multi-component assembly, UI/API schema verification, and dependent invalidation (Phase 6 · F15)."""

from __future__ import annotations

import copy
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .project_bus import validate_component_dag


def verify_ui_api_schema_compatibility(
    api_endpoints: list[dict[str, Any]],
    ui_consumers: list[dict[str, Any]],
) -> dict[str, Any]:
    """Check UI consumer expectations against provider API endpoint field contracts."""
    endpoint_map: dict[tuple[str, str], dict[str, Any]] = {}
    for ep in api_endpoints:
        method = str(ep.get("method") or "GET").strip().upper()
        path = str(ep.get("path") or "").strip()
        if path:
            endpoint_map[(method, path)] = ep

    mismatches: list[dict[str, Any]] = []
    for consumer in ui_consumers:
        cname = str(consumer.get("component_id") or "ui")
        method = str(consumer.get("method") or "GET").strip().upper()
        path = str(consumer.get("path") or "").strip()
        matched_ep = endpoint_map.get((method, path))
        if matched_ep is None:
            mismatches.append(
                {
                    "consumer": cname,
                    "endpoint": f"{method} {path}",
                    "reason": "endpoint_missing",
                }
            )
            continue

        expected_fields = dict(consumer.get("expected_response_fields") or {})
        actual_fields = dict(matched_ep.get("response_fields") or {})
        for field_name, expected_type in expected_fields.items():
            if field_name not in actual_fields:
                mismatches.append(
                    {
                        "consumer": cname,
                        "endpoint": f"{method} {path}",
                        "field": field_name,
                        "reason": f"field {field_name!r} missing from API response ({sorted(actual_fields.keys())})",
                    }
                )
            elif expected_type and str(actual_fields[field_name]).lower() != str(expected_type).lower():
                mismatches.append(
                    {
                        "consumer": cname,
                        "endpoint": f"{method} {path}",
                        "field": field_name,
                        "reason": f"type mismatch: expected {expected_type!r}, got {actual_fields[field_name]!r}",
                    }
                )

    return {
        "passed": len(mismatches) == 0,
        "checked_consumers": len(ui_consumers),
        "mismatches": mismatches,
    }


def invalidate_dependent_components(
    components: list[dict[str, Any]],
    changed_component_id: str,
    prior_results: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Invalidate *changed_component_id* and all transitive dependents while keeping other verified work."""
    validate_component_dag(components)
    dependents_map: dict[str, list[str]] = {str(c["component_id"]): [] for c in components}
    for comp in components:
        cid = str(comp["component_id"])
        for dep in comp.get("depends_on") or []:
            dep_id = str(dep.get("component_id") if isinstance(dep, dict) else dep).strip()
            if dep_id in dependents_map:
                dependents_map[dep_id].append(cid)

    invalidated: set[str] = {changed_component_id}
    queue = [changed_component_id]
    while queue:
        cur = queue.pop(0)
        for child in dependents_map.get(cur, []):
            if child not in invalidated:
                invalidated.add(child)
                queue.append(child)

    updated: dict[str, dict[str, Any]] = {}
    for cid, result in prior_results.items():
        if cid in invalidated:
            updated[cid] = {
                **copy.deepcopy(result),
                "status": "invalidated",
                "passed": False,
                "invalidated_by": changed_component_id,
            }
        else:
            updated[cid] = copy.deepcopy(result)
    return updated


def run_project_integration(
    *,
    project_id: str,
    components: list[dict[str, Any]],
    api_endpoints: list[dict[str, Any]] | None = None,
    ui_consumers: list[dict[str, Any]] | None = None,
    migration_check: Any | None = None,
    e2e_check: Any | None = None,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    """Assemble verified component candidates into a disposable workspace and verify whole-project integration."""
    ordered = validate_component_dag(components)

    per_component_status = {
        str(c["component_id"]): {
            "unit_passed": bool(c.get("unit_passed", False)),
            "output_revision": c.get("output_revision"),
        }
        for c in ordered
    }
    all_units_passed = bool(ordered) and all(v["unit_passed"] for v in per_component_status.values())

    temp_root = Path(tempfile.mkdtemp(prefix=f"hgr-int-{project_id[:16]}-", dir=workspace_root))
    assembled_files: list[str] = []
    try:
        for comp in ordered:
            raw_files = comp.get("files")
            files: dict[str, Any] = raw_files if isinstance(raw_files, dict) else {}
            for rel_path, content in files.items():
                rel = str(rel_path).replace("\\", "/").lstrip("/")
                if ".." in Path(rel).parts:
                    continue
                target = temp_root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(str(content), encoding="utf-8")
                assembled_files.append(rel)

        schema_report = verify_ui_api_schema_compatibility(
            list(api_endpoints or []),
            list(ui_consumers or []),
        )
        mig_result = (
            migration_check(temp_root)
            if callable(migration_check)
            else {"passed": True, "checked_records": 0}
        )
        e2e_result = (
            e2e_check(temp_root)
            if callable(e2e_check)
            else {"passed": True, "scenarios": 0}
        )
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)

    integration_passed = bool(
        all_units_passed
        and schema_report["passed"]
        and bool(mig_result.get("passed"))
        and bool(e2e_result.get("passed"))
    )

    return {
        "schema_version": "project_integration_report.v1",
        "project_id": project_id,
        "assembled_file_count": len(assembled_files),
        "per_component_unit_status": per_component_status,
        "all_component_units_passed": all_units_passed,
        "schema_compatibility": schema_report,
        "migration_check": mig_result,
        "e2e_check": e2e_result,
        "integration_passed": integration_passed,
        "project_accepted_ready": integration_passed,
    }


__all__ = [
    "invalidate_dependent_components",
    "run_project_integration",
    "verify_ui_api_schema_compatibility",
]
