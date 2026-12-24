"""Surgical file-level self-repair and multi-turn Runtime QC helpers."""

from __future__ import annotations

import hashlib
import logging
import os
import re
from typing import Any

from .cross_file_check import build_bundle_symbol_index
from .file_tree import (
    detect_truncated_source,
    parse_file_tree,
    sanitize_rel_path,
    serialize_file_tree,
)

LOGGER = logging.getLogger(__name__)

_HEX_ADDR_RE = re.compile(r"0x[0-9a-fA-F]+")
_TEMP_PATH_RE = re.compile(r"/(?:tmp|var/folders)/[A-Za-z0-9_./-]+")
_DIAGNOSTIC_ERROR_RE = re.compile(
    r"(?:error\s+TS\d+|error\[E\d+\]|\bSyntaxError:|\bTypeError:|\bReferenceError:"
    r"|\bAssertionError\b|^\s*FAIL\b|^\s*E\s+|\berror:)",
    re.MULTILINE,
)
_TS_FILE_ERR_RE = re.compile(r"^([^\s(][^(]*?)\(\d+,\d+\):\s*error\s+TS\d+", re.MULTILINE)
_PY_FILE_ERR_RE = re.compile(r'File\s+"([^"]+)",\s*line\s+\d+')
_COLON_FILE_ERR_RE = re.compile(
    r"^([^\s:][^:]*?\.(?:rs|go|c|cc|cpp|h|hpp|java|kt|scala|cs|js|jsx|ts|tsx)):\d+(?::\d+)?:\s*error(?:\[E\d+\])?:",
    re.MULTILINE,
)
_CONTRACT_PATH_HINTS = (
    "/types/",
    "/contracts/",
    "/interfaces/",
    "/models/",
    "/schemas/",
    "types.ts",
    "types.d.ts",
    ".d.ts",
    "constants.ts",
    "schema.ts",
    "interfaces.ts",
    "package.json",
    "tsconfig.json",
    "vite.config.",
)
# Raised from 120k to 260k so full multi-slice apps (~220k chars) stay intact during repair.
_MAX_SURGICAL_CODE_CHARS = 260_000


def _is_contract_path(rel_path: str) -> bool:
    """Return True for shared type/interface/config files that repairs should see verbatim."""
    norm = "/" + str(rel_path or "").strip().lower().replace("\\", "/").lstrip("/")
    return any(hint in norm for hint in _CONTRACT_PATH_HINTS)


def summarize_diagnostics(stderr: str, stdout: str, exit_code: Any = None) -> dict[str, Any]:
    """Compute exact untruncated error count and per-file breakdown from full outputs."""
    full_stderr = str(stderr or "")
    full_stdout = str(stdout or "")
    combined = f"{full_stderr}\n{full_stdout}"
    matches = [line.strip() for line in _DIAGNOSTIC_ERROR_RE.findall(combined) if line.strip()]
    error_count = len(matches)
    if error_count == 0 and exit_code not in (None, 0):
        error_count = 1

    counts_by_file: dict[str, int] = {}
    for pat in (_TS_FILE_ERR_RE, _COLON_FILE_ERR_RE):
        for raw_path in pat.findall(combined):
            clean = sanitize_rel_path(str(raw_path).replace("\\", "/").lstrip("./"))
            if clean:
                counts_by_file[clean] = counts_by_file.get(clean, 0) + 1
    if not counts_by_file:
        for raw_path in _PY_FILE_ERR_RE.findall(combined):
            clean = sanitize_rel_path(str(raw_path).replace("\\", "/").lstrip("./"))
            if clean and not clean.startswith("<"):
                counts_by_file[clean] = counts_by_file.get(clean, 0) + 1

    sorted_files = dict(
        sorted(counts_by_file.items(), key=lambda kv: (-kv[1], kv[0]))[:30]
    )
    return {
        "error_count": error_count,
        "errors_by_file": sorted_files,
        "total_output_chars": len(full_stderr) + len(full_stdout),
    }


def count_diagnostic_errors(stderr: str, stdout: str, exit_code: Any = None) -> int:
    """Count distinct compiler/runtime error lines for monotonic repair comparisons."""
    return int(summarize_diagnostics(stderr, stdout, exit_code=exit_code)["error_count"])


def execution_error_count(execution: dict[str, Any] | None) -> int:
    """Prefer untruncated ``diagnostic_error_count`` from sandbox execution when present."""
    if not isinstance(execution, dict):
        return 0
    raw = execution.get("diagnostic_error_count")
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return raw
    return count_diagnostic_errors(
        str(execution.get("stderr_preview") or ""),
        str(execution.get("stdout_preview") or ""),
        execution.get("exit_code"),
    )


def summarize_bundle_symbols(
    generated_code: str,
    *,
    max_chars: int = 8000,
) -> str:
    """Render a compact cross-file symbol index of exports, classes, and relative imports."""
    index = build_bundle_symbol_index(str(generated_code or ""))
    if not index:
        return ""
    lines: list[str] = []
    for path in sorted(index.keys()):
        info = index[path]
        exports = ", ".join(info.get("exports") or []) or "none"
        cls_parts: list[str] = []
        for cls_name, cls_info in sorted((info.get("classes") or {}).items()):
            members = ", ".join((cls_info.get("members") or [])[:16])
            cls_parts.append(f"class {cls_name}({members})")
        imp_parts: list[str] = []
        for imp in info.get("relative_imports") or []:
            resolved = imp.get("resolved") or f"MISSING:{imp.get('spec')}"
            syms = list(imp.get("named_imports") or [])
            if imp.get("default_import"):
                syms.insert(0, f"default as {imp['default_import']}")
            imp_parts.append(f"{resolved}[{', '.join(syms)}]")
        line = f"- {path} | exports=[{exports}]"
        if cls_parts:
            line += f" | classes=[{'; '.join(cls_parts)}]"
        if imp_parts:
            line += f" | imports=[{'; '.join(imp_parts)}]"
        lines.append(line)
    summary = "\n".join(lines)
    return summary[:max_chars]


def _expand_related_paths(
    failing_paths: list[str],
    files: list[dict[str, str]],
    symbol_index: dict[str, dict[str, Any]],
    extra_paths: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Return ``(primary_paths, one_hop_related_paths)`` across local relative imports."""
    all_paths = {item["path"] for item in files}
    primary: list[str] = []
    for candidate in [*failing_paths, *(extra_paths or [])]:
        norm = sanitize_rel_path(str(candidate or "").strip())
        if norm in all_paths and norm not in primary:
            primary.append(norm)
    related: list[str] = []
    primary_set = set(primary)
    # Forward edges: files imported by a failing file
    for p in primary:
        for imp in (symbol_index.get(p) or {}).get("relative_imports") or []:
            resolved = imp.get("resolved")
            if resolved and resolved not in primary_set and resolved not in related:
                related.append(resolved)
    # Reverse edges: files that import a failing file
    for p, info in sorted(symbol_index.items()):
        if p in primary_set or p in related:
            continue
        if any(imp.get("resolved") in primary_set for imp in info.get("relative_imports") or []):
            related.append(p)
    return primary, related


def extract_failing_files(
    stderr: str,
    stdout: str,
    files: list[dict[str, str]],
) -> list[str]:
    """Identify which files in a multi-file bundle are referenced in stderr/stdout."""
    if not files:
        return []
    combined = f"{stderr or ''}\n{stdout or ''}"
    if not combined.strip():
        return [item["path"] for item in files]

    matched: list[str] = []
    for item in files:
        path = str(item.get("path") or "").strip()
        if not path:
            continue
        basename = os.path.basename(path)
        if path in combined or (basename and basename in combined):
            if path not in matched:
                matched.append(path)

    return matched or [item["path"] for item in files]


def build_qc_research_dossier(
    *,
    execution: dict[str, Any],
    generated_code: str,
    triage: dict[str, Any] | None = None,
    preservation_report: dict[str, Any] | None = None,
    previous_errors: list[str] | None = None,
    operator_decisions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Assemble deterministic evidence for agent QC blocker research."""
    stderr = str(execution.get("stderr_preview") or "")[:4000]
    stdout = str(execution.get("stdout_preview") or "")[:6000]
    files = parse_file_tree(generated_code)
    symbol_index = build_bundle_symbol_index(generated_code)
    failing_paths = extract_failing_files(stderr, stdout, files)
    cross_findings = execution.get("cross_file_findings") or []
    cross_files = [
        str(f.get("file") or "").strip()
        for f in cross_findings
        if isinstance(f, dict) and str(f.get("file") or "").strip()
    ]
    primary_paths, related_paths = _expand_related_paths(
        failing_paths, files, symbol_index, extra_paths=cross_files
    )
    gate = (
        "preservation"
        if isinstance(preservation_report, dict)
        and preservation_report.get("verdict") in {"REGRESSED", "UNVERIFIABLE"}
        else "runtime_qc"
    )
    return {
        "gate": gate,
        "verdict": execution.get("verdict"),
        "exit_code": execution.get("exit_code"),
        "execution_type": execution.get("execution_type"),
        "verified_scope": execution.get("verified_scope"),
        "verified_scope_detail": execution.get("verified_scope_detail"),
        "stderr_preview": stderr,
        "stdout_preview": stdout,
        "cross_file_findings": cross_findings[:30],
        "symbol_index_summary": summarize_bundle_symbols(generated_code),
        "file_tree_manifest": [item["path"] for item in files],
        "failing_files": primary_paths or failing_paths,
        "related_files": related_paths,
        "triage": triage if isinstance(triage, dict) else None,
        "preservation_report": preservation_report if isinstance(preservation_report, dict) else None,
        "previous_errors": list(previous_errors or [])[-4:],
        "operator_decisions": list(operator_decisions or [])[-4:],
    }


def compute_error_signature(stderr: str, stdout: str, exit_code: Any = None) -> str:
    """Compute a stable hash signature for a runtime/compiler error output."""
    raw = (stderr or "").strip() or (stdout or "").strip()
    normalized = _HEX_ADDR_RE.sub("0xADDR", raw)
    normalized = _TEMP_PATH_RE.sub("<TMP_WORKSPACE>", normalized)
    lines = [line.strip() for line in normalized.splitlines() if line.strip()]
    tail = "\n".join(lines[-12:])[:1500]
    payload = f"exit={exit_code}|{tail}"
    return hashlib.sha256(payload.encode("utf-8", errors="replace")).hexdigest()[:16]


def is_duplicate_error_signature(
    stderr: str,
    stdout: str,
    previous_signatures: list[str],
    exit_code: Any = None,
) -> tuple[bool, str]:
    """Return (is_duplicate, signature) to detect stalled repair loops."""
    sig = compute_error_signature(stderr, stdout, exit_code=exit_code)
    return (sig in previous_signatures, sig)


def build_surgical_repair_context(
    *,
    execution: dict[str, Any],
    generated_code: str,
    attempt: int = 1,
    max_attempts: int = 2,
    previous_errors: list[str] | None = None,
    research_diagnosis: dict[str, Any] | None = None,
    operator_decisions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Construct a surgical repair context keeping failing + related files unclipped."""
    stderr = str(execution.get("stderr_preview") or "")[:4000]
    stdout = str(execution.get("stdout_preview") or "")[:6000]
    files = parse_file_tree(generated_code)
    all_paths = [item["path"] for item in files]
    failing_paths = extract_failing_files(stderr, stdout, files)
    symbol_index = build_bundle_symbol_index(generated_code)
    plan_paths = [
        str(step.get("file") or "").strip()
        for step in (research_diagnosis or {}).get("repair_plan") or []
        if isinstance(step, dict) and str(step.get("file") or "").strip()
    ]
    cross_paths = [
        str(f.get("file") or "").strip()
        for f in execution.get("cross_file_findings") or []
        if isinstance(f, dict) and str(f.get("file") or "").strip()
    ]
    primary_paths, related_paths = _expand_related_paths(
        failing_paths,
        files,
        symbol_index,
        extra_paths=[*plan_paths, *cross_paths],
    )

    if files:
        prioritized: list[dict[str, str]] = []
        primary_set = set(primary_paths)
        related_set = set(related_paths)
        for item in files:
            if item["path"] in primary_set:
                prioritized.append(item)
        for item in files:
            if item["path"] in related_set:
                prioritized.append(item)
        for item in files:
            if item["path"] not in primary_set and item["path"] not in related_set:
                prioritized.append(item)
        full_serialized = serialize_file_tree(prioritized)
        # Keep repair payloads focused when multi-slice bundles exceed 90k chars:
        # send up to 4 primary failing files plus referenced contract files in full
        # and rely on symbol_index_summary for the rest so repairs see exact types
        # without overflowing the provider output cap.
        if len(full_serialized) > 90_000 and primary_set:
            focused_order: list[str] = list(primary_paths[:4])
            focused_set = set(focused_order)
            for rel_p in related_paths:
                if _is_contract_path(rel_p) and rel_p not in focused_set:
                    focused_order.append(rel_p)
                    focused_set.add(rel_p)
            for item in files:
                p = item["path"]
                if p not in focused_set and _is_contract_path(p):
                    focused_order.append(p)
                    focused_set.add(p)
            by_path = {item["path"]: item for item in files}
            focused = [by_path[p] for p in focused_order if p in by_path]
            previous_code = serialize_file_tree(focused)[:_MAX_SURGICAL_CODE_CHARS]
            primary_paths = primary_paths[:4]
        else:
            previous_code = full_serialized[:_MAX_SURGICAL_CODE_CHARS]
    else:
        previous_code = str(generated_code or "")[:_MAX_SURGICAL_CODE_CHARS]

    context: dict[str, Any] = {
        "attempt": attempt,
        "max_attempts": max_attempts,
        "exit_code": execution.get("exit_code"),
        "stderr_preview": stderr,
        "stdout_preview": stdout,
        "command": execution.get("command"),
        "previous_code": previous_code,
        "file_tree_manifest": all_paths,
        "failing_files": primary_paths or failing_paths,
        "related_files": related_paths,
        "symbol_index_summary": summarize_bundle_symbols(generated_code),
        "previous_errors": list(previous_errors or [])[-4:],
    }
    if isinstance(research_diagnosis, dict) and research_diagnosis:
        context["research_diagnosis"] = research_diagnosis
    if operator_decisions:
        context["operator_decisions"] = list(operator_decisions)[-4:]
    return context


def _is_test_file_path(rel_path: str) -> bool:
    """Return True when a relative file path points to a test module."""
    normalized = rel_path.replace("\\", "/").strip("/")
    if not normalized:
        return False
    parts = [part.lower() for part in normalized.split("/") if part]
    if any(part in {"tests", "test", "__tests__"} for part in parts[:-1]):
        return True
    name = parts[-1]
    return (
        name.startswith("test_")
        or "_test." in name
        or ".test." in name
        or ".spec." in name
    )


def _normalize_original_files(
    original_code: str,
    original_files: list[dict[str, str]] | None,
) -> list[dict[str, str]]:
    parsed = parse_file_tree(original_code)
    if parsed:
        return parsed
    if not original_files:
        return []
    rebuilt: list[dict[str, str]] = []
    for item in original_files:
        if not isinstance(item, dict):
            continue
        raw_path = str(item.get("path") or "").strip()
        if not raw_path:
            continue
        rebuilt.append(
            {
                "path": sanitize_rel_path(raw_path),
                "content": str(item.get("content") or ""),
            }
        )
    return rebuilt


def _has_truncation_marker(path: str, content: str) -> bool:
    return "contains_truncation_marker" in detect_truncated_source(path, content)


def merge_repaired_files(
    original_code: str,
    repaired_code: str,
    *,
    original_files: list[dict[str, str]] | None = None,
    fallback_target_path: str | None = None,
) -> str:
    """Merge a partial or full multi-file repair bundle back into the original file tree.

    Refuses to clobber a multi-file baseline when a repair reply omits ``## FILE``
    headers or emits truncated replacement content containing truncation markers.
    """
    orig_files = _normalize_original_files(original_code, original_files)
    rep_files = parse_file_tree(repaired_code)
    if not orig_files:
        return repaired_code

    if not rep_files:
        if len(orig_files) == 1:
            only_path = sanitize_rel_path(orig_files[0]["path"])
            if repaired_code.strip() and not _has_truncation_marker(only_path, repaired_code):
                return serialize_file_tree([{"path": only_path, "content": repaired_code}])
            LOGGER.warning(
                "merge_repaired_files: refusing empty/truncated replacement for %s",
                only_path,
            )
            return serialize_file_tree(orig_files)

        target_norm = sanitize_rel_path(fallback_target_path) if fallback_target_path else ""
        orig_paths = {sanitize_rel_path(item["path"]) for item in orig_files}
        if (
            target_norm
            and target_norm in orig_paths
            and not _is_test_file_path(target_norm)
            and repaired_code.strip()
            and not _has_truncation_marker(target_norm, repaired_code)
        ):
            rep_files = [{"path": target_norm, "content": repaired_code}]
        else:
            LOGGER.warning(
                "merge_repaired_files: refusing headerless repair reply against %d-file baseline (target=%r)",
                len(orig_files),
                fallback_target_path,
            )
            return serialize_file_tree(orig_files)

    rep_by_path = {sanitize_rel_path(item["path"]): item["content"] for item in rep_files}
    merged: list[dict[str, str]] = []
    seen: set[str] = set()

    for item in orig_files:
        norm_path = sanitize_rel_path(item["path"])
        seen.add(norm_path)
        if norm_path in rep_by_path and not _is_test_file_path(norm_path):
            rep_content = rep_by_path[norm_path]
            if _has_truncation_marker(norm_path, rep_content):
                LOGGER.warning(
                    "merge_repaired_files: keeping original %s because repair contains truncation marker",
                    norm_path,
                )
                merged.append({"path": norm_path, "content": item["content"]})
            else:
                merged.append({"path": norm_path, "content": rep_content})
        else:
            merged.append({"path": norm_path, "content": item["content"]})

    for item in rep_files:
        norm_path = sanitize_rel_path(item["path"])
        if norm_path not in seen:
            seen.add(norm_path)
            rep_content = item["content"]
            if _has_truncation_marker(norm_path, rep_content):
                LOGGER.warning(
                    "merge_repaired_files: skipping new repaired file %s containing truncation marker",
                    norm_path,
                )
                continue
            merged.append({"path": norm_path, "content": rep_content})

    return serialize_file_tree(merged)
