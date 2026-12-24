"""gap_analysis.py — Post-Build Completeness, Cross-Slice Wiring & Requirement Gap Analysis.

Coordinates AGENT-59-INTEGRATION, AGENT-60-VALIDATOR, and AGENT-50-REVIEWER
deterministically over the final built bundle before declaring a mission complete:

1. Truncation & structural completeness across all file types (HTML/CSS/JSON/brace langs).
2. Cross-slice wiring consistency (missing local scripts/stylesheets, unresolved imports,
   missing named/default exports, missing class methods, missing DOM element IDs).
3. Entry-point & speculative dynamic-discovery warnings (e.g. ``import.meta.glob``
   in app entrypoints alongside concrete UI controllers).
4. SOW / Feature-Contract requirement-to-evidence validation via AGENT-60-VALIDATOR.
5. Live Error & Debugging Sweep defect ingestion (``pageErrors``, ``consoleErrors``,
   ``deadClicks``, ``failedRequests``).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from .cross_file_check import check_browser_bundle
from .expanded_roles import run_independent_requirement_validation
from .file_tree import parse_file_tree, scan_bundle_truncation, serialize_file_tree

GAP_ANALYSIS_SCHEMA_VERSION = "gap_analysis_report.v1"
GAP_ANALYSIS_AGENTS = (
    "AGENT-59-INTEGRATION",
    "AGENT-60-VALIDATOR",
    "AGENT-50-REVIEWER",
)

_HTML_EXTS = (".html", ".htm")
_ENTRY_BASENAMES = frozenset({"main.ts", "main.tsx", "main.js", "main.jsx", "index.ts", "index.tsx", "index.js", "app.ts", "app.tsx"})
_SCRIPT_SRC_RE = re.compile(r"<script\b[^>]*\bsrc\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
_INLINE_SCRIPT_RE = re.compile(r"<script\b(?![^>]*\bsrc=)[^>]*>([\s\S]*?)</script\s*>", re.IGNORECASE)
_IMPORT_META_GLOB_RE = re.compile(r"\bimport\.meta\.glob\s*(?:<[^>]*>)?\s*\(")
_UI_CONTROLLER_HINT_RE = re.compile(r"(?:controller|hud|menu|modal|panel|scene)\.(?:ts|tsx|js|jsx)$", re.IGNORECASE)


def _extract_bundle_and_files(
    generated_output: dict[str, Any] | None,
) -> tuple[str, list[dict[str, str]]]:
    if not isinstance(generated_output, dict):
        return "", []
    raw_code = str(generated_output.get("generated_code") or generated_output.get("code") or "")
    parsed = parse_file_tree(raw_code)
    if parsed:
        return raw_code, parsed
    raw_files = generated_output.get("files")
    if isinstance(raw_files, list):
        files = [
            {
                "path": str(item.get("path") or "").strip().replace("\\", "/").lstrip("/"),
                "content": str(item.get("content") or ""),
            }
            for item in raw_files
            if isinstance(item, dict) and str(item.get("path") or "").strip()
        ]
        if files:
            return serialize_file_tree(files), files
    if raw_code.strip():
        filename = str(generated_output.get("filename") or "generated.txt").strip()
        return raw_code, [{"path": filename, "content": raw_code}]
    return "", []


def _extract_live_sweep_metrics(
    *,
    error_sweep_report: dict[str, Any] | None,
    visual_qc_report: dict[str, Any] | None,
) -> dict[str, Any]:
    if isinstance(error_sweep_report, dict) and error_sweep_report:
        return error_sweep_report
    if isinstance(visual_qc_report, dict):
        metrics = visual_qc_report.get("metrics")
        if isinstance(metrics, dict):
            return metrics
    return {}


def run_post_build_gap_analysis(
    *,
    mission_id: str,
    generated_output: dict[str, Any] | None,
    feature_contract: dict[str, Any] | None = None,
    mission_contract: dict[str, Any] | None = None,
    runtime_qc_report: dict[str, Any] | None = None,
    visual_qc_report: dict[str, Any] | None = None,
    error_sweep_report: dict[str, Any] | None = None,
    entrypoint_sweep_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run deterministic post-build gap analysis and return a structured report."""
    bundle_str, files = _extract_bundle_and_files(generated_output)
    blocking_gaps: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    target_files: set[str] = set()

    # 1. Truncation & completeness across every file type.
    trunc_findings = scan_bundle_truncation(files)
    truncated_paths: set[str] = set()
    for item in trunc_findings:
        file_path = str(item.get("file") or "").strip()
        issues = [str(x) for x in (item.get("issues") or []) if str(x).strip()]
        if file_path:
            truncated_paths.add(file_path)
            target_files.add(file_path)
        blocking_gaps.append(
            {
                "category": "truncation",
                "agent_id": "AGENT-50-REVIEWER",
                "severity": "blocking",
                "kind": "truncated_file",
                "file": file_path,
                "message": f"{file_path} is truncated or structurally incomplete ({', '.join(issues)})",
                "issues": issues,
            }
        )

    # 2. Cross-slice browser bundle seam audit (deduplicate truncated_file already reported above).
    has_pages = any(f["path"].lower().endswith(_HTML_EXTS) for f in files)
    if has_pages and bundle_str:
        cross_findings = check_browser_bundle(bundle_str)
        for cf in cross_findings:
            if not isinstance(cf, dict):
                continue
            kind = str(cf.get("kind") or "cross_file_mismatch")
            file_path = str(cf.get("file") or "").strip()
            if kind == "truncated_file" and file_path in truncated_paths:
                continue
            if file_path:
                target_files.add(file_path)
            blocking_gaps.append(
                {
                    "category": "cross_slice_wiring",
                    "agent_id": "AGENT-59-INTEGRATION",
                    "severity": "blocking",
                    "kind": kind,
                    "file": file_path,
                    "line": cf.get("line"),
                    "message": str(cf.get("message") or kind),
                }
            )

    # 3. Entry-point & speculative dynamic-wiring risk checks.
    ui_controller_paths = [
        f["path"] for f in files if _UI_CONTROLLER_HINT_RE.search(f["path"])
    ]
    for f in files:
        rel_path = f["path"]
        content = f["content"]
        lower = rel_path.lower()
        basename = lower.rsplit("/", 1)[-1]
        if lower.endswith(_HTML_EXTS):
            has_script_src = bool(_SCRIPT_SRC_RE.search(content))
            has_inline_code = any(m.group(1).strip() for m in _INLINE_SCRIPT_RE.finditer(content))
            if not has_script_src and not has_inline_code and ui_controller_paths:
                warnings.append(
                    {
                        "category": "wiring_risk",
                        "agent_id": "AGENT-59-INTEGRATION",
                        "severity": "warning",
                        "kind": "html_no_script_entry",
                        "file": rel_path,
                        "message": f"{rel_path} declares no script entrypoint despite {len(ui_controller_paths)} UI/controller module(s) in bundle.",
                    }
                )
        if basename in _ENTRY_BASENAMES and ui_controller_paths and _IMPORT_META_GLOB_RE.search(content):
            warnings.append(
                {
                    "category": "wiring_risk",
                    "agent_id": "AGENT-59-INTEGRATION",
                    "severity": "warning",
                    "kind": "speculative_dynamic_wiring",
                    "file": rel_path,
                    "message": (
                        f"{rel_path} uses import.meta.glob() dynamic discovery alongside concrete UI/controller "
                        "modules; prefer explicit typed imports and constructor wiring."
                    ),
                }
            )

    # 4. SOW / Feature-Contract requirement-to-evidence gap check (AGENT-60-VALIDATOR).
    req_validation: dict[str, Any] | None = None
    if feature_contract or mission_contract:
        req_validation = run_independent_requirement_validation(
            mission_id=mission_id,
            generated_output=generated_output,
            feature_contract=feature_contract,
            mission_contract=mission_contract,
            runtime_qc_report=runtime_qc_report,
            visual_qc_report=visual_qc_report,
        )
        unverified = list(req_validation.get("unverified_mandatory") or [])
        for item in unverified:
            warnings.append(
                {
                    "category": "requirement_gap",
                    "agent_id": "AGENT-60-VALIDATOR",
                    "severity": "warning",
                    "kind": "unverified_mandatory_requirement",
                    "file": "",
                    "message": str(item),
                }
            )

    # 5. Live Error & Debugging Sweep defects (AGENT-41-RQCA / AGENT-42-DESIGNER).
    sweep = _extract_live_sweep_metrics(
        error_sweep_report=error_sweep_report,
        visual_qc_report=visual_qc_report,
    )
    page_errors = [str(e).strip() for e in (sweep.get("pageErrors") or []) if str(e).strip()]
    console_errors = [str(e).strip() for e in (sweep.get("consoleErrors") or []) if str(e).strip()]
    dead_clicks = [str(d).strip() for d in (sweep.get("deadClicks") or []) if str(d).strip()]
    failed_requests = [str(r).strip() for r in (sweep.get("failedRequests") or []) if str(r).strip()]

    for err in page_errors[:10]:
        blocking_gaps.append(
            {
                "category": "runtime_error",
                "agent_id": "AGENT-41-RQCA",
                "severity": "blocking",
                "kind": "uncaught_page_error",
                "file": "",
                "message": err[:320],
            }
        )
    for label in dead_clicks[:10]:
        blocking_gaps.append(
            {
                "category": "runtime_error",
                "agent_id": "AGENT-42-DESIGNER",
                "severity": "blocking",
                "kind": "dead_ui_control",
                "file": "",
                "message": f"Interactive control '{label}' triggered errors or failed to transition UI state.",
            }
        )
    for err in console_errors[:10]:
        warnings.append(
            {
                "category": "runtime_error",
                "agent_id": "AGENT-41-RQCA",
                "severity": "warning",
                "kind": "console_error",
                "file": "",
                "message": err[:320],
            }
        )
    for req in failed_requests[:10]:
        warnings.append(
            {
                "category": "runtime_error",
                "agent_id": "AGENT-41-RQCA",
                "severity": "warning",
                "kind": "failed_request",
                "file": "",
                "message": req[:240],
            }
        )

    # 6. Non-UI entrypoint boot/smoke sweep defects (AGENT-10-TESTER).
    entrypoint_errors = 0
    if isinstance(entrypoint_sweep_report, dict) and str(entrypoint_sweep_report.get("verdict") or "").upper() == "FAIL":
        entrypoint_errors = 1
        entry_file = str(entrypoint_sweep_report.get("entrypoint") or "").strip()
        if entry_file:
            target_files.add(entry_file)
        tracebacks = [str(t).strip() for t in (entrypoint_sweep_report.get("tracebacks") or []) if str(t).strip()]
        detail = (
            tracebacks[0]
            if tracebacks
            else str(entrypoint_sweep_report.get("stderr_preview") or entrypoint_sweep_report.get("reason") or "Entrypoint boot sweep failed.")
        )
        blocking_gaps.append(
            {
                "category": "runtime_error",
                "agent_id": "AGENT-10-TESTER",
                "severity": "blocking",
                "kind": "entrypoint_boot_error",
                "file": entry_file,
                "message": detail[:320],
            }
        )

    passed = len(blocking_gaps) == 0
    verdict = "PASS" if passed else "FAIL"
    counts = {
        "files_scanned": len(files),
        "blocking": len(blocking_gaps),
        "warnings": len(warnings),
        "truncation": sum(1 for g in blocking_gaps if g["category"] == "truncation"),
        "cross_slice_wiring": sum(1 for g in blocking_gaps if g["category"] == "cross_slice_wiring"),
        "runtime_errors": len(page_errors) + len(dead_clicks) + entrypoint_errors,
        "entrypoint_errors": entrypoint_errors,
        "console_errors": len(console_errors),
        "requirement_gaps": sum(1 for w in warnings if w["category"] == "requirement_gap"),
    }
    summary = (
        f"Gap analysis {verdict}: {counts['blocking']} blocking gap(s), "
        f"{counts['warnings']} warning(s) across {counts['files_scanned']} file(s)."
    )

    return {
        "schema_version": GAP_ANALYSIS_SCHEMA_VERSION,
        "mission_id": mission_id,
        "agents": list(GAP_ANALYSIS_AGENTS),
        "verdict": verdict,
        "passed": passed,
        "blocking_gaps": blocking_gaps,
        "warnings": warnings,
        "repair_target_files": sorted(target_files),
        "counts": counts,
        "requirement_validation": req_validation,
        "summary": summary,
        "analyzed_at": datetime.now(UTC).isoformat(),
    }
