"""Surgical multi-file hunk editing tool with 3-tier matching and atomic Git commits."""

from __future__ import annotations

import asyncio
import bisect
import difflib
import hashlib
import json
import logging
import re
import textwrap
from dataclasses import dataclass
from typing import Any

from .file_tree import detect_truncated_source
from .llm_delegation.adapters import ToolDefinition
from .tools_types import (
    ToolExecutionContext,
    ToolResult,
    ToolSpec,
    _is_untrusted_doc_path,
    wrap_untrusted_content,
)
from .workspace import (
    MissionWorkspace,
    WorkspaceError,
    _ensure_contained_path,
    validate_workspace_rel_path,
)

LOGGER = logging.getLogger(__name__)
_ELLIPSIS_PLACEHOLDER_RE = re.compile(
    r"(?im)^\s*(?:#|//|/\*+)\s*\.\.\.\s*(?:rest of|existing|unchanged|remaining)\b"
)


@dataclass(frozen=True, slots=True)
class MatchedHunkSpan:
    """Resolved non-overlapping character and line span for one hunk replacement."""

    hunk_index: int
    start_char: int
    end_char: int
    start_line: int
    end_line: int
    replacement: str
    match_tier: str


class HunkApplyError(ValueError):
    """Structured error raised when a hunk cannot be uniquely or safely applied."""

    def __init__(self, code: str, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}


def _sha256_utf8(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _normalize_lf(text: str) -> tuple[str, str]:
    return text.replace("\r\n", "\n"), ("\r\n" if "\r\n" in text else "\n")


def _splice_preserving_newlines(raw_text: str, spans: list[MatchedHunkSpan]) -> str:
    """Apply *spans* (LF offsets) to *raw_text*, leaving every untouched line ending as it was."""
    crlf_at: list[int] = []
    raw_pos = raw_text.find("\r\n")
    while raw_pos != -1:
        crlf_at.append(raw_pos - len(crlf_at))
        raw_pos = raw_text.find("\r\n", raw_pos + 2)

    def to_raw(lf_pos: int) -> int:
        return lf_pos + bisect.bisect_left(crlf_at, lf_pos)

    result = raw_text
    for sp in reversed(spans):
        start, end = to_raw(sp.start_char), to_raw(sp.end_char)
        newline = _newline_near(raw_text, start)
        result = result[:start] + sp.replacement.replace("\n", newline) + result[end:]
    return result


def _newline_near(raw_text: str, pos: int) -> str:
    """Return the line ending used where an edit starts, or by the line before it."""
    idx = raw_text.find("\n", pos)
    if idx == -1:
        idx = raw_text.rfind("\n", 0, pos)
    return "\r\n" if idx > 0 and raw_text[idx - 1] == "\r" else "\n"


def _line_offsets(text: str) -> list[int]:
    return [0] + [idx + 1 for idx, ch in enumerate(text) if ch == "\n"]


def _char_to_line(offsets: list[int], pos: int) -> int:
    lo, hi = 0, len(offsets) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if offsets[mid] <= pos:
            lo = mid + 1
        else:
            hi = mid - 1
    return max(1, hi + 1)


def _nearest_window_excerpt(rel_path: str, source: str, search: str, hint: int | None) -> str:
    src_lines = source.splitlines()
    if not src_lines:
        return "(file is empty)"
    needle_lines = search.splitlines() or [search]
    win_len = max(1, min(len(needle_lines), len(src_lines)))
    best_idx, best_ratio = 0, -1.0
    needle_norm = "\n".join(ln.strip() for ln in needle_lines)
    step = max(1, len(src_lines) // 250)
    candidates = list(range(0, max(1, len(src_lines) - win_len + 1), step))
    if hint is not None:
        h0 = max(0, min(len(src_lines) - win_len, hint - 1))
        candidates.extend(range(max(0, h0 - 15), min(len(src_lines) - win_len + 1, h0 + 16)))
    for idx in sorted(set(candidates)):
        window_norm = "\n".join(ln.strip() for ln in src_lines[idx : idx + win_len])
        ratio = difflib.SequenceMatcher(None, needle_norm, window_norm).ratio()
        if ratio > best_ratio:
            best_ratio, best_idx = ratio, idx
    start, end = max(0, best_idx - 4), min(len(src_lines), best_idx + win_len + 4)
    numbered = "\n".join(f"{ln_no}: {src_lines[ln_no - 1]}" for ln_no in range(start + 1, end + 1))
    kind = "workspace_doc" if _is_untrusted_doc_path(rel_path) else "workspace_file"
    return wrap_untrusted_content(numbered, source=rel_path, kind=kind)


def _anchors_match(source: str, start_char: int, end_char: int, ctx_before: str, ctx_after: str) -> bool:
    if ctx_before.strip() and ctx_before.strip() not in source[max(0, start_char - len(ctx_before) - 64) : start_char]:
        return False
    if ctx_after.strip() and ctx_after.strip() not in source[end_char : end_char + len(ctx_after) + 64]:
        return False
    return True


def _disambiguate_by_hint(
    candidates: list[tuple[int, int, str, str]], start_line_hint: int | None, offsets: list[int]
) -> list[tuple[int, int, str, str]] | None:
    if start_line_hint is None:
        return None
    scored = [(abs(_char_to_line(offsets, c[0]) - start_line_hint), c) for c in candidates]
    min_dist = min(dist for dist, _ in scored)
    if min_dist > 10:
        return None
    closest = [c for dist, c in scored if dist == min_dist]
    return closest if len(closest) == 1 else None


def _select_candidate(
    candidates: list[tuple[int, int, str, str]],
    *,
    occurrence: str,
    start_line_hint: int | None,
    offsets: list[int],
    rel_path: str,
    hunk_index: int,
) -> list[tuple[int, int, str, str]]:
    if occurrence == "first":
        return [candidates[0]]
    if occurrence == "all":
        non_overlapping: list[tuple[int, int, str, str]] = []
        last_end = -1
        for cand in candidates:
            if cand[0] >= last_end:
                non_overlapping.append(cand)
                last_end = cand[1]
        return non_overlapping
    if len(candidates) == 1:
        return candidates
    hinted = _disambiguate_by_hint(candidates, start_line_hint, offsets)
    if hinted is not None:
        return hinted
    cand_lines = [_char_to_line(offsets, c[0]) for c in candidates]
    raise HunkApplyError(
        "AMBIGUOUS_HUNK",
        f"Hunk #{hunk_index + 1} in {rel_path} matched {len(candidates)} locations (lines {cand_lines}); add context or start_line_hint.",
        details={"path": rel_path, "hunk_index": hunk_index, "candidate_lines": cand_lines},
    )


def _find_exact_candidates(
    source: str, search: str, replace: str, ctx_before: str, ctx_after: str
) -> list[tuple[int, int, str, str]]:
    found: list[tuple[int, int, str, str]] = []
    start = 0
    while True:
        idx = source.find(search, start)
        if idx == -1:
            break
        end = idx + len(search)
        if _anchors_match(source, idx, end, ctx_before, ctx_after):
            found.append((idx, end, replace, "exact"))
        if not search:
            break
        start = idx + 1
    return found


def _line_span_chars(lines: list[str], offsets: list[int], start_idx: int, count: int) -> tuple[int, int]:
    end_idx = start_idx + count - 1
    return offsets[start_idx], offsets[end_idx] + len(lines[end_idx])


def _find_rstripped_candidates(
    source: str, lines: list[str], offsets: list[int], search_lines: list[str], replace: str, ctx_before: str, ctx_after: str
) -> list[tuple[int, int, str, str]]:
    if not search_lines or len(search_lines) > len(lines):
        return []
    needle = [ln.rstrip(" \t") for ln in search_lines]
    hay = [ln.rstrip(" \t") for ln in lines]
    win = len(needle)
    found: list[tuple[int, int, str, str]] = []
    for idx in range(len(hay) - win + 1):
        if hay[idx : idx + win] == needle:
            s_char, e_char = _line_span_chars(lines, offsets, idx, win)
            if _anchors_match(source, s_char, e_char, ctx_before, ctx_after):
                found.append((s_char, e_char, replace, "rstrip_lines"))
    return found


def _leading_indent(lines: list[str]) -> str:
    indents = [ln[: len(ln) - len(ln.lstrip(" \t"))] for ln in lines if ln.strip()]
    return min(indents, key=len) if indents else ""


def _rebase_replacement_indent(replace: str, search_indent: str, actual_indent: str) -> str:
    if search_indent == actual_indent:
        return replace
    rebased: list[str] = []
    for ln in replace.split("\n"):
        if not ln.strip():
            rebased.append("")
        elif search_indent and ln.startswith(search_indent):
            rebased.append(actual_indent + ln[len(search_indent) :])
        else:
            rebased.append(actual_indent + ln.lstrip(" \t") if not search_indent else ln)
    return "\n".join(rebased)


def _find_dedented_candidates(
    source: str, lines: list[str], offsets: list[int], search: str, replace: str, ctx_before: str, ctx_after: str
) -> list[tuple[int, int, str, str]]:
    search_lines = search.split("\n")
    if not search_lines or len(search_lines) > len(lines):
        return []
    dedented_needle = [ln.rstrip(" \t") for ln in textwrap.dedent(search).split("\n")]
    if not any(ln.strip() for ln in dedented_needle):
        return []
    search_indent, win = _leading_indent(search_lines), len(search_lines)
    found: list[tuple[int, int, str, str]] = []
    for idx in range(len(lines) - win + 1):
        window_lines = lines[idx : idx + win]
        dedented_win = [ln.rstrip(" \t") for ln in textwrap.dedent("\n".join(window_lines)).split("\n")]
        if dedented_win == dedented_needle:
            s_char, e_char = _line_span_chars(lines, offsets, idx, win)
            if _anchors_match(source, s_char, e_char, ctx_before, ctx_after):
                rebased = _rebase_replacement_indent(replace, search_indent, _leading_indent(window_lines))
                found.append((s_char, e_char, rebased, "relative_indent"))
    return found


def _match_hunk_candidates(
    source_lf: str, lines: list[str], offsets: list[int], raw_search: str, raw_replace: str, ctx_before: str, ctx_after: str
) -> list[tuple[int, int, str, str]]:
    if not raw_search and not source_lf:
        return [(0, 0, raw_replace, "exact")]
    return (
        _find_exact_candidates(source_lf, raw_search, raw_replace, ctx_before, ctx_after)
        or _find_rstripped_candidates(source_lf, lines, offsets, raw_search.split("\n"), raw_replace, ctx_before, ctx_after)
        or _find_dedented_candidates(source_lf, lines, offsets, raw_search, raw_replace, ctx_before, ctx_after)
    )


def _verify_non_overlapping_spans(rel_path: str, resolved: list[MatchedHunkSpan]) -> list[MatchedHunkSpan]:
    ordered = sorted(resolved, key=lambda sp: (sp.start_char, sp.end_char))
    for idx in range(1, len(ordered)):
        prev_sp, curr_sp = ordered[idx - 1], ordered[idx]
        if curr_sp.start_char < prev_sp.end_char:
            raise HunkApplyError(
                "OVERLAPPING_HUNKS",
                f"Overlapping hunks #{prev_sp.hunk_index + 1} and #{curr_sp.hunk_index + 1} in {rel_path}.",
                details={"path": rel_path},
            )
    return ordered


def _normalize_syntax_issue(issue: str) -> str:
    """Normalize ``python_syntax_error:<msg>:L<line>`` by stripping volatile line numbers."""
    if issue.startswith("python_syntax_error:"):
        head, sep, tail = issue.rpartition(":L")
        if sep and tail.isdigit():
            return head
    return issue


def _verify_not_truncated(rel_path: str, source_lf: str, updated_lf: str) -> None:
    pre_issues = detect_truncated_source(rel_path, source_lf) if source_lf else []
    post_issues = detect_truncated_source(rel_path, updated_lf)
    pre_issue_set = set(pre_issues)
    pre_syntax_errors = [i for i in pre_issues if i.startswith("python_syntax_error:")]
    pre_syntax_norm = {_normalize_syntax_issue(i) for i in pre_syntax_errors}

    new_issues: list[str] = []
    for issue in post_issues:
        if issue.startswith("python_syntax_error:"):
            if not pre_syntax_errors or _normalize_syntax_issue(issue) not in pre_syntax_norm:
                new_issues.append(issue)
        elif issue not in pre_issue_set:
            new_issues.append(issue)
    if _ELLIPSIS_PLACEHOLDER_RE.search(updated_lf) and not _ELLIPSIS_PLACEHOLDER_RE.search(source_lf):
        new_issues.append("contains_ellipsis_placeholder")
    if new_issues:
        raise HunkApplyError(
            "TRUNCATED_REPLACEMENT",
            f"Edited output for {rel_path} contains placeholder truncation or broken syntax: {new_issues}",
            details={"path": rel_path, "issues": new_issues},
        )


def _resolve_hunk_spans(rel_path: str, source_lf: str, hunks: list[dict[str, Any]]) -> list[MatchedHunkSpan]:
    offsets, lines = _line_offsets(source_lf), source_lf.split("\n")
    resolved: list[MatchedHunkSpan] = []
    for h_idx, hunk in enumerate(hunks):
        raw_search, _ = _normalize_lf(str(hunk.get("search") or ""))
        raw_replace, _ = _normalize_lf(str(hunk.get("replace") or ""))
        if not raw_search and source_lf:
            raise HunkApplyError(
                "EMPTY_SEARCH",
                f"Hunk #{h_idx + 1} in {rel_path} has empty search on a non-empty file.",
                details={"path": rel_path, "hunk_index": h_idx},
            )
        occurrence = str(hunk.get("occurrence") or "unique").strip().lower()
        hint_val = hunk.get("start_line_hint")
        hint = int(hint_val) if isinstance(hint_val, int) and hint_val >= 1 else None
        ctx_before, _ = _normalize_lf(str(hunk.get("context_before") or ""))
        ctx_after, _ = _normalize_lf(str(hunk.get("context_after") or ""))
        candidates = _match_hunk_candidates(source_lf, lines, offsets, raw_search, raw_replace, ctx_before, ctx_after)
        if not candidates:
            raise HunkApplyError(
                "HUNK_NOT_FOUND",
                f"Hunk #{h_idx + 1} search block did not match {rel_path}.",
                details={
                    "path": rel_path,
                    "hunk_index": h_idx,
                    "file_sha256": _sha256_utf8(source_lf),
                    "nearest_context": _nearest_window_excerpt(rel_path, source_lf, raw_search, hint),
                },
            )
        chosen = _select_candidate(
            candidates, occurrence=occurrence, start_line_hint=hint, offsets=offsets, rel_path=rel_path, hunk_index=h_idx
        )
        for s_char, e_char, rep, tier in chosen:
            resolved.append(
                MatchedHunkSpan(
                    hunk_index=h_idx,
                    start_char=s_char,
                    end_char=e_char,
                    start_line=_char_to_line(offsets, s_char),
                    end_line=_char_to_line(offsets, max(s_char, e_char - 1)),
                    replacement=rep,
                    match_tier=tier,
                )
            )
    return _verify_non_overlapping_spans(rel_path, resolved)


def _read_editable_target(ws: MissionWorkspace, clean_path: str, create_if_missing: bool) -> str:
    target = _ensure_contained_path(ws.workspace_dir, clean_path)
    if target.exists():
        try:
            raw_text = target.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HunkApplyError(
                "NON_UTF8_FILE_REJECTED",
                f"{clean_path} is not UTF-8 text; editing it here would damage the file.",
                details={"path": clean_path},
            ) from exc
        if "\x00" in raw_text:
            raise HunkApplyError("BINARY_FILE_REJECTED", f"Cannot apply text hunks to binary file {clean_path}.", details={"path": clean_path})
        return raw_text
    if create_if_missing:
        return ""
    raise HunkApplyError("FILE_NOT_FOUND", f"Target file {clean_path} does not exist (set create_if_missing=true to create).", details={"path": clean_path})


def _apply_file_edit(
    ws: MissionWorkspace, edit_spec: dict[str, Any], allowed_slice_set: set[str] | None
) -> tuple[str, str, list[dict[str, Any]]]:
    clean_path = validate_workspace_rel_path(str(edit_spec.get("path") or ""))
    if allowed_slice_set is not None and clean_path not in allowed_slice_set:
        raise HunkApplyError(
            "OUTSIDE_SLICE_SCOPE",
            f"File {clean_path!r} is outside allowed slice scope.",
            details={"path": clean_path, "allowed_slice_files": sorted(allowed_slice_set)},
        )
    raw_text = _read_editable_target(ws, clean_path, bool(edit_spec.get("create_if_missing", False)))
    expected_sha = str(edit_spec.get("expected_file_sha256") or "").strip().lower()
    actual_raw_sha = _sha256_utf8(raw_text)
    source_lf, _ = _normalize_lf(raw_text)
    if expected_sha and expected_sha not in {actual_raw_sha, _sha256_utf8(source_lf)}:
        raise HunkApplyError(
            "SHA256_CONFLICT",
            f"Optimistic concurrency mismatch on {clean_path}: expected {expected_sha}, got {actual_raw_sha}.",
            details={"path": clean_path, "current_file_sha256": actual_raw_sha},
        )
    hunks = [h for h in (edit_spec.get("hunks") or []) if isinstance(h, dict)]
    spans = _resolve_hunk_spans(clean_path, source_lf, hunks)
    updated_lf = source_lf
    for sp in reversed(spans):
        updated_lf = updated_lf[: sp.start_char] + sp.replacement + updated_lf[sp.end_char :]
    _verify_not_truncated(clean_path, source_lf, updated_lf)
    final_text = _splice_preserving_newlines(raw_text, spans)
    receipts = [
        {"hunk_index": sp.hunk_index, "start_line": sp.start_line, "end_line": sp.end_line, "match_tier": sp.match_tier}
        for sp in spans
    ]
    return clean_path, final_text, receipts


def _prepare_all_file_edits(
    ws: MissionWorkspace, edits: list[dict[str, Any]], slice_files: list[str] | None
) -> tuple[dict[str, str | bytes], dict[str, list[dict[str, Any]]]]:
    allowed_set = {validate_workspace_rel_path(p) for p in slice_files} if slice_files else None
    staged: dict[str, str | bytes] = {}
    receipts_by_path: dict[str, list[dict[str, Any]]] = {}
    seen_paths: set[str] = set()
    for item in edits:
        clean_path = validate_workspace_rel_path(str(item.get("path") or ""))
        if clean_path in seen_paths:
            raise HunkApplyError(
                "DUPLICATE_FILE_ENTRY",
                f"Duplicate file entry {clean_path!r} in edits array; group hunks per file.",
                details={"path": clean_path},
            )
        seen_paths.add(clean_path)
        path_key, final_text, receipts = _apply_file_edit(ws, item, allowed_set)
        staged[path_key] = final_text
        receipts_by_path[path_key] = receipts
    return staged, receipts_by_path


async def _tool_workspace_edit_hunks(args: dict[str, Any], ctx: ToolExecutionContext) -> ToolResult:
    """Apply multi-file surgical hunk replacements and commit atomically onto the mission branch."""
    call_id = str(args.get("_call_id") or "")
    if ctx.settings is not None and not getattr(ctx.settings, "agent_tools_edit_hunks_enabled", True):
        return ToolResult(call_id, "workspace.edit_hunks", "Tool workspace.edit_hunks is disabled by AGENT_TOOLS_EDIT_HUNKS_ENABLED=false.", is_error=True)
    if ctx.workspace is None:
        return ToolResult(call_id, "workspace.edit_hunks", "No workspace bound.", is_error=True)
    raw_edits = [e for e in (args.get("edits") or []) if isinstance(e, dict)]
    if not raw_edits:
        return ToolResult(call_id, "workspace.edit_hunks", "No edits specified.", is_error=True)
    try:
        staged_map, receipts = await asyncio.to_thread(_prepare_all_file_edits, ctx.workspace, raw_edits, ctx.slice_files)
    except HunkApplyError as exc:
        err_payload = {"error_code": exc.code, "message": str(exc), **exc.details}
        return ToolResult(call_id, "workspace.edit_hunks", json.dumps(err_payload, indent=2), output_data=err_payload, is_error=True)
    except (WorkspaceError, ValueError, OSError) as exc:
        return ToolResult(call_id, "workspace.edit_hunks", f"Workspace hunk edit rejected: {exc}", is_error=True)

    if bool(args.get("dry_run", False)):
        preview = {"dry_run": True, "validated_files": sorted(staged_map), "applied_hunks": receipts}
        return ToolResult(call_id, "workspace.edit_hunks", json.dumps(preview, indent=2), output_data=preview, is_mutating=False)

    commit_msg = str(args.get("commit_message") or f"mission {ctx.mission_id}: {ctx.agent_id} hunk edit")
    try:
        head = await asyncio.to_thread(ctx.workspace.write_files, staged_map, message=commit_msg)
        modified = await asyncio.to_thread(ctx.workspace.modified_files, "baseline")
        diff_text = await asyncio.to_thread(ctx.workspace.diff, "baseline")
    except (WorkspaceError, OSError) as exc:
        return ToolResult(call_id, "workspace.edit_hunks", f"Workspace atomic commit failed: {exc}", is_error=True)
    try:
        from .workspace_indexer import refresh_workspace_index_files

        await asyncio.to_thread(refresh_workspace_index_files, ctx.workspace, sorted(staged_map), settings=ctx.settings)
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("Incremental index refresh skipped after edit_hunks: %s", exc)

    out_payload = {
        "head_commit": head,
        "written_files": sorted(staged_map),
        "modified_files": modified,
        "file_sha256": {p: _sha256_utf8(str(b)) for p, b in sorted(staged_map.items())},
        "applied_hunks": receipts,
        "diff_preview": diff_text[:4000],
    }
    return ToolResult(call_id, "workspace.edit_hunks", json.dumps(out_payload, indent=2), output_data=out_payload, is_mutating=True)


def build_edit_hunks_tool_spec() -> ToolSpec:
    """Build the ToolRegistry specification for ``workspace.edit_hunks``."""
    hunk_props = {
        "search": {"type": "string"},
        "replace": {"type": "string"},
        "start_line_hint": {"type": "integer", "minimum": 1},
        "occurrence": {"type": "string", "enum": ["unique", "first", "all"]},
        "context_before": {"type": "string"},
        "context_after": {"type": "string"},
    }
    file_edit_props = {
        "path": {"type": "string"},
        "expected_file_sha256": {"type": "string", "minLength": 64, "maxLength": 64},
        "create_if_missing": {"type": "boolean"},
        "hunks": {
            "type": "array",
            "minItems": 1,
            "maxItems": 50,
            "items": {"type": "object", "additionalProperties": False, "required": ["search", "replace"], "properties": hunk_props},
        },
    }
    return ToolSpec(
        ToolDefinition(
            name="workspace.edit_hunks",
            description=(
                "Apply surgical search-and-replace hunks across one or more workspace files "
                "with relative-indentation matching and commit atomically onto the mission branch."
            ),
            parameters={
                "type": "object",
                "additionalProperties": False,
                "required": ["edits"],
                "properties": {
                    "edits": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 25,
                        "items": {"type": "object", "additionalProperties": False, "required": ["path", "hunks"], "properties": file_edit_props},
                    },
                    "commit_message": {"type": "string", "maxLength": 240},
                    "dry_run": {"type": "boolean"},
                },
            },
        ),
        _tool_workspace_edit_hunks,
        is_mutating=True,
    )
