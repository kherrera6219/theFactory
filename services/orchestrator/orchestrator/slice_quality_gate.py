"""Deterministic-first pre-commit slice quality gate & 3-state file promotion tracker.

Zero LLM tokens are spent here: inventory, truncation detection, ownership,
static import/export compatibility, and modularity line-count thresholds all
execute deterministically in milliseconds. AI calls are only triggered later
when a file fails validation and needs repair or architectural justification.

File promotion states:
  - ``generated``: saved for crash recovery (never lose paid LLM output)
  - ``validated``: passed file-level deterministic integrity/ownership checks
  - ``integrated``: passed cross-file import/export checks and wave commit
"""

from __future__ import annotations

import logging
import os
import re
from datetime import UTC, datetime
from typing import Any

from .cross_file_check import check_browser_bundle
from .file_tree import detect_truncated_source, sanitize_rel_path, serialize_file_tree

LOGGER = logging.getLogger(__name__)

# Files exempt from strict modularity line-count caps (declarative data, specs, docs, configs).
_MODULARITY_EXEMPT_EXTS = (".json", ".md", ".txt", ".html", ".css", ".svg", ".yaml", ".yml", ".toml", ".sql")
_MODULARITY_EXEMPT_NAME_RE = re.compile(
    r"(?:data|spec|catalog|constants|schema|types|fixtures|creatures|items|spells|maps|assets|config|lock)\.",
    re.IGNORECASE,
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def is_modularity_exempt(path: str) -> bool:
    norm = sanitize_rel_path(path).lower()
    if norm.endswith(_MODULARITY_EXEMPT_EXTS):
        return True
    base = os.path.basename(norm)
    return bool(_MODULARITY_EXEMPT_NAME_RE.search(base))


def classify_modularity(path: str, content: str) -> tuple[str, int]:
    """Return ``(level, line_count)`` using the enforceable modularity rubric."""
    lines = str(content or "").count("\n") + (1 if content else 0)
    if is_modularity_exempt(path):
        return "exempt", lines
    if lines < 300:
        return "normal", lines
    if lines <= 500:
        return "review_boundaries", lines
    if lines <= 1000:
        return "evaluate_decomposition", lines
    if lines <= 2000:
        return "justification_required", lines
    return "decomposition_required", lines


def validate_slice_files(
    *,
    slice_id: str,
    expected_files: list[str],
    generated_files: dict[str, str],
    accumulated_files: dict[str, str] | None = None,
    enforce_ownership: bool = False,
) -> dict[str, Any]:
    """Run zero-token deterministic checks against a slice's generated files."""
    expected_norm = [sanitize_rel_path(p) for p in expected_files if str(p or "").strip()]
    expected_set = set(expected_norm)
    gen_norm = {sanitize_rel_path(k): str(v or "") for k, v in generated_files.items() if str(k or "").strip()}

    missing_files = [p for p in expected_norm if p not in gen_norm or not gen_norm[p].strip()]
    undeclared_files = [p for p in sorted(gen_norm) if expected_set and p not in expected_set]

    truncated_files: dict[str, list[str]] = {}
    modularity_findings: list[dict[str, Any]] = []
    file_states: dict[str, str] = {}

    for path, content in sorted(gen_norm.items()):
        # Every non-empty file starts as "generated" (saved for crash recovery).
        file_states[path] = "generated"
        issues = detect_truncated_source(path, content)
        if issues:
            truncated_files[path] = issues
            continue
        mod_level, line_count = classify_modularity(path, content)
        if mod_level in {"evaluate_decomposition", "justification_required", "decomposition_required"}:
            modularity_findings.append(
                {
                    "file": path,
                    "level": mod_level,
                    "lines": line_count,
                }
            )
        if enforce_ownership and expected_set and path not in expected_set:
            continue
        file_states[path] = "validated"

    # Static cross-file import/export verification against accumulated workspace files.
    merged = {**(accumulated_files or {}), **gen_norm}
    cross_findings: list[dict[str, Any]] = []
    cross_file_check_error: str | None = None
    try:
        bundle = serialize_file_tree(
            [{"path": p, "content": c} for p, c in sorted(merged.items())]
        )
        all_cross = check_browser_bundle(bundle)
        slice_paths = set(gen_norm)
        cross_findings = [
            f
            for f in all_cross
            if isinstance(f, dict) and sanitize_rel_path(f.get("file") or "") in slice_paths
        ]
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("cross-file check failed for slice %s: %s", slice_id, exc, exc_info=True)
        cross_file_check_error = f"{type(exc).__name__}: {exc}"
        cross_findings = []

    files_with_cross_errors = {
        sanitize_rel_path(f.get("file") or "")
        for f in cross_findings
        if isinstance(f, dict)
        and f.get("kind") in {"missing_import_module", "missing_named_export", "missing_default_export"}
    }
    if cross_file_check_error is None:
        for path, st in list(file_states.items()):
            if st == "validated" and path not in files_with_cross_errors:
                file_states[path] = "integrated"

    severe_modularity = [
        m for m in modularity_findings if m["level"] == "decomposition_required"
    ]
    passed = (
        not missing_files
        and not truncated_files
        and not files_with_cross_errors
        and cross_file_check_error is None
    )
    return {
        "slice_id": slice_id,
        "passed": passed,
        "expected_count": len(expected_norm),
        "generated_count": len(gen_norm),
        "missing_files": missing_files,
        "undeclared_files": undeclared_files,
        "truncated_files": truncated_files,
        "modularity_findings": modularity_findings,
        "severe_modularity_files": [m["file"] for m in severe_modularity],
        "cross_file_findings": cross_findings[:30],
        "cross_file_check_error": cross_file_check_error,
        "file_states": file_states,
        "checked_at": _utc_now(),
    }


def record_file_promotion_states(
    metadata: dict[str, Any],
    file_states: dict[str, str],
) -> None:
    """Merge per-file promotion states (generated / validated / integrated) into metadata."""
    store = metadata.setdefault("file_promotion_states", {})
    if not isinstance(store, dict):
        store = {}
        metadata["file_promotion_states"] = store
    for path, state in file_states.items():
        store[sanitize_rel_path(path)] = state
    counts = {"generated": 0, "validated": 0, "integrated": 0}
    for state in store.values():
        if state in counts:
            counts[state] += 1
    metadata["file_promotion_summary"] = counts
