"""Deterministic Pod E legacy dialect and modern domain Business-Rule Atlas extractor.

Synthesizes read-only Pod E discovery (``AGENT-61``..``AGENT-70``) and 20-language
structural source analysis into commit-SHA-pinned, PII-redacted business rules.
"""

from __future__ import annotations

import posixpath
import re
from pathlib import Path
from typing import Any

from shared_runtime.pii_guard import redact_pii

from .expanded_roles_contracts import (
    _DIALECT_EXTS,
    _UNSUPPORTED_CONSTRUCT_PATTERNS,
    POD_E_ANALYST_BY_DIALECT,
    detect_legacy_source_dialects,
)
from .indexer_ast_extractors import _infer_file_language

_LEGACY_RULE_PATTERNS: dict[str, tuple[tuple[str, str, re.Pattern[str]], ...]] = {
    "cobol": (
        (
            "condition_name_88",
            "validation_guard",
            re.compile(r"^\s*88\s+([A-Z0-9-]+)\s+VALUE(?:S)?\s+(.+?)\.", re.IGNORECASE | re.MULTILINE),
        ),
        (
            "compute_formula",
            "financial_calculation",
            re.compile(r"\bCOMPUTE\s+([A-Z0-9-]+)\s*=\s*([^\n.]+)", re.IGNORECASE),
        ),
        (
            "evaluate_decision",
            "state_transition",
            re.compile(r"\bEVALUATE\s+([A-Z0-9-]+)", re.IGNORECASE),
        ),
    ),
    "fortran": (
        (
            "subroutine_rule",
            "scientific_calculation",
            re.compile(r"^\s*(?:SUBROUTINE|FUNCTION)\s+([A-Z0-9_]+)\s*\(([^)]*)\)", re.IGNORECASE | re.MULTILINE),
        ),
    ),
    "vb": (
        (
            "vb_procedure",
            "workflow_handler",
            re.compile(r"^\s*(?:Public|Private)?\s*(?:Sub|Function)\s+([A-Za-z0-9_]+)\s*\(([^)]*)\)", re.IGNORECASE | re.MULTILINE),
        ),
    ),
    "pascal": (
        (
            "pascal_routine",
            "workflow_handler",
            re.compile(r"^\s*(?:procedure|function)\s+([A-Za-z0-9_.]+)\s*(?:\(([^)]*)\))?", re.IGNORECASE | re.MULTILINE),
        ),
    ),
    "rpg": (
        (
            "rpg_subroutine",
            "record_processing",
            re.compile(r"\bBEGSR\s+([A-Z0-9_#$@]+)|\bDCL-DS\s+([A-Z0-9_#$@]+)", re.IGNORECASE),
        ),
    ),
    "assembly": (
        (
            "asm_routine_label",
            "low_level_invariant",
            re.compile(r"(?m)^([A-Za-z_][A-Za-z0-9_]{2,}):\s*(?:;.*)?$"),
        ),
    ),
    "ada": (
        (
            "ada_range_constraint",
            "validation_guard",
            re.compile(r"\b(?:subtype|type)\s+([A-Za-z0-9_]+)\s+is\s+[^\n;]*\brange\s+([^\n;]+)", re.IGNORECASE),
        ),
    ),
    "mainframe": (
        (
            "jcl_job_step",
            "batch_io",
            re.compile(r"(?m)^//([A-Z0-9@#$]{1,8})\s+EXEC\s+([^\n]+)"),
        ),
    ),
}

_MODERN_RULE_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "api_endpoint",
        "interface_contract",
        re.compile(
            r"""@(?:router|app)\.(?:get|post|put|patch|delete)\(\s*['"]([^'"]+)['"]"""
            r"""|\b(?:app|router)\.(?:get|post|put|patch|delete)\(\s*['"]([^'"]+)['"]"""
        ),
    ),
    (
        "domain_validation_guard",
        "validation_guard",
        re.compile(
            r"\b(?:raise\s+(?:ValueError|PermissionError|HTTPException|[A-Z]\w*Error)|"
            r"throw\s+new\s+[A-Z]\w*(?:Error|Exception))\s*\(([^)\n]{3,140})\)"
        ),
    ),
    (
        "persistence_table_rule",
        "data_persistence",
        re.compile(
            r"\b(?:CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?|INSERT\s+INTO|UPDATE)\s+([A-Za-z_][A-Za-z0-9_]{2,})",
            re.IGNORECASE,
        ),
    ),
)

_COBOL_DATA_FIELD_RE = re.compile(
    r"^\s*\d{2}\s+([A-Z0-9-]+)\s+PIC\s+([^\s.]+(?:\s+COMP-\d)?)",
    re.IGNORECASE | re.MULTILINE,
)


def _line_of_offset(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _excerpt_lines(lines: list[str], start_line: int, span: int = 6) -> tuple[int, str]:
    end_line = min(len(lines), start_line + span - 1)
    raw = "\n".join(lines[max(0, start_line - 1) : end_line]).strip()
    clean, _ = redact_pii(raw)
    return end_line, clean[:360]


def _match_linked_tests(rel_path: str, symbol_hint: str, test_files: list[str]) -> list[str]:
    stem = Path(rel_path).stem.lower()
    hint_low = symbol_hint.lower().replace("-", "_")
    matched: list[str] = []
    for tf in test_files:
        tf_base = posixpath.basename(tf).lower()
        if stem in tf_base or (len(hint_low) >= 4 and hint_low in tf_base):
            matched.append(tf)
    return matched[:5]


def _dialect_for_path(rel_path: str, text: str, active_dialects: list[str]) -> str | None:
    low = rel_path.lower()
    for dialect, exts in _DIALECT_EXTS.items():
        if any(low.endswith(ext) for ext in exts):
            return dialect
    if not active_dialects:
        return None
    detected = detect_legacy_source_dialects(source_code=text[:8000], file_paths=[rel_path])
    return detected[0] if detected else None


def _file_hazards(dialect: str, text: str) -> list[str]:
    hazards: list[str] = []
    for label, pat in _UNSUPPORTED_CONSTRUCT_PATTERNS.get(dialect, ()):
        if pat.search(text):
            hazards.append(label)
    return hazards


def _extract_legacy_file_rules(
    rel_path: str,
    text: str,
    dialect: str,
    commit_sha: str,
    test_files: list[str],
    seq_start: int,
) -> list[dict[str, Any]]:
    lines = text.splitlines()
    analyst_id = POD_E_ANALYST_BY_DIALECT.get(dialect, "AGENT-61-PODE-MGR")
    hazards = _file_hazards(dialect, text)
    inputs: list[str] = []
    if dialect == "cobol":
        for fm in _COBOL_DATA_FIELD_RE.finditer(text):
            inputs.append(f"{fm.group(1)} (PIC {fm.group(2)})")
            if len(inputs) >= 8:
                break

    rules: list[dict[str, Any]] = []
    seq = seq_start
    for kind_key, category, pat in _LEGACY_RULE_PATTERNS.get(dialect, ()):
        for match in pat.finditer(text):
            groups = [g.strip() for g in match.groups() if isinstance(g, str) and g.strip()]
            name = groups[0] if groups else kind_key
            start_ln = _line_of_offset(text, match.start())
            end_ln, excerpt = _excerpt_lines(lines, start_ln, span=6)
            clean_title, _ = redact_pii(f"[{dialect.upper()}] {name}")
            rules.append(
                {
                    "rule_id": f"BR-{dialect.upper()[:4]}-{seq:03d}",
                    "title": clean_title[:160],
                    "category": category,
                    "rule_kind": kind_key,
                    "dialect_or_language": dialect,
                    "is_legacy_pod_e": True,
                    "analyst_agent_id": analyst_id,
                    "source_path": rel_path,
                    "start_line": start_ln,
                    "end_line": end_ln,
                    "commit_sha": commit_sha,
                    "inputs": inputs[:6],
                    "rule_expression_excerpt": excerpt,
                    "unsupported_hazards": hazards,
                    "linked_tests": _match_linked_tests(rel_path, name, test_files),
                    "original_executed": False,
                    "verification_mode": "fixture_and_static_discovery_only",
                }
            )
            seq += 1
            if len(rules) >= 25:
                return rules

    if not rules and hazards:
        end_ln, excerpt = _excerpt_lines(lines, 1, span=8)
        rules.append(
            {
                "rule_id": f"BR-{dialect.upper()[:4]}-{seq:03d}",
                "title": f"[{dialect.upper()}] Legacy hazard boundary in {Path(rel_path).name}",
                "category": "legacy_hazard",
                "rule_kind": "unsupported_construct",
                "dialect_or_language": dialect,
                "is_legacy_pod_e": True,
                "analyst_agent_id": analyst_id,
                "source_path": rel_path,
                "start_line": 1,
                "end_line": max(1, end_ln),
                "commit_sha": commit_sha,
                "inputs": inputs[:6],
                "rule_expression_excerpt": excerpt,
                "unsupported_hazards": hazards,
                "linked_tests": _match_linked_tests(rel_path, Path(rel_path).stem, test_files),
                "original_executed": False,
                "verification_mode": "fixture_and_static_discovery_only",
            }
        )
    return rules


def _extract_modern_file_rules(
    rel_path: str,
    text: str,
    language: str,
    commit_sha: str,
    test_files: list[str],
    seq_start: int,
) -> list[dict[str, Any]]:
    if rel_path in test_files or "/test" in f"/{rel_path.lower()}":
        return []
    lines = text.splitlines()
    rules: list[dict[str, Any]] = []
    seq = seq_start
    seen_titles: set[str] = set()
    for kind_key, category, pat in _MODERN_RULE_PATTERNS:
        for match in pat.finditer(text):
            groups = [g.strip() for g in match.groups() if isinstance(g, str) and g.strip()]
            detail = groups[0] if groups else kind_key
            clean_detail, _ = redact_pii(detail)
            title = f"{kind_key}: {clean_detail[:90]}"
            if title in seen_titles:
                continue
            seen_titles.add(title)
            start_ln = _line_of_offset(text, match.start())
            end_ln, excerpt = _excerpt_lines(lines, start_ln, span=4)
            rules.append(
                {
                    "rule_id": f"BR-DOM-{seq:03d}",
                    "title": title[:160],
                    "category": category,
                    "rule_kind": kind_key,
                    "dialect_or_language": language,
                    "is_legacy_pod_e": False,
                    "analyst_agent_id": "AGENT-44-ARCHITECT",
                    "source_path": rel_path,
                    "start_line": start_ln,
                    "end_line": end_ln,
                    "commit_sha": commit_sha,
                    "inputs": [],
                    "rule_expression_excerpt": excerpt,
                    "unsupported_hazards": [],
                    "linked_tests": _match_linked_tests(rel_path, clean_detail[:24], test_files),
                    "original_executed": False,
                    "verification_mode": "static_ast_and_pattern_discovery",
                }
            )
            seq += 1
            if len(rules) >= 12:
                return rules
    return rules


def build_business_rule_atlas(
    *,
    source_files: dict[str, str],
    commit_sha: str = "baseline",
    dialects: list[str] | None = None,
    test_files: list[str] | None = None,
    max_rules: int = 150,
) -> dict[str, Any]:
    """Build a commit-SHA-pinned Business-Rule Dictionary across Pod E and modern code."""
    all_paths = sorted(source_files)
    combined_sample = "\n".join(source_files[p][:4000] for p in all_paths[:40])
    active_dialects = (
        sorted(set(dialects))
        if dialects is not None
        else detect_legacy_source_dialects(source_code=combined_sample, file_paths=all_paths)
    )
    known_tests = list(test_files or [])
    rules: list[dict[str, Any]] = []
    seq = 1

    for rel_path in all_paths:
        if len(rules) >= max_rules:
            break
        text = source_files[rel_path]
        dialect = _dialect_for_path(rel_path, text, active_dialects)
        if dialect is not None:
            extracted = _extract_legacy_file_rules(
                rel_path, text, dialect, commit_sha, known_tests, seq
            )
        else:
            lang = _infer_file_language(rel_path)
            if lang == "text":
                continue
            extracted = _extract_modern_file_rules(
                rel_path, text, lang, commit_sha, known_tests, seq
            )
        rules.extend(extracted)
        seq += len(extracted)

    capped = rules[:max_rules]
    legacy_count = sum(1 for r in capped if r.get("is_legacy_pod_e"))
    return {
        "schema_version": "business_rule_atlas.v1",
        "commit_sha": commit_sha,
        "read_only": True,
        "pod_e_dialects": active_dialects,
        "total_rules": len(capped),
        "legacy_rule_count": legacy_count,
        "modern_rule_count": len(capped) - legacy_count,
        "rules": capped,
    }
