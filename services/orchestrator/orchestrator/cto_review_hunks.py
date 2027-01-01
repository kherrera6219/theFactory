"""Line diffs and deterministic hunk reverts for CTO inline review."""

from __future__ import annotations

from typing import Any

# Must equal MAX_LCS_DIFF_LINES in Mission Control's app/lib/file-tree.ts. Above it both sides
# switch algorithm, so different limits would give one hunk ID to two different changes.
MAX_LCS_DIFF_LINES = 1400


def _linear_fallback_diff(old_lines: list[str], new_lines: list[str]) -> list[dict[str, Any]]:
    m, n = len(old_lines), len(new_lines)
    out: list[dict[str, Any]] = []
    for idx in range(max(m, n)):
        a = old_lines[idx] if idx < m else None
        b = new_lines[idx] if idx < n else None
        if a == b and a is not None:
            out.append({"type": "same", "line": a, "old": idx + 1, "new": idx + 1})
        else:
            if a is not None:
                out.append({"type": "del", "line": a, "old": idx + 1})
            if b is not None:
                out.append({"type": "add", "line": b, "new": idx + 1})
    return out


def _build_lcs_table(old_lines: list[str], new_lines: list[str]) -> list[list[int]]:
    m, n = len(old_lines), len(new_lines)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m - 1, -1, -1):
        for j in range(n - 1, -1, -1):
            if old_lines[i] == new_lines[j]:
                dp[i][j] = 1 + dp[i + 1][j + 1]
            else:
                dp[i][j] = max(dp[i + 1][j], dp[i][j + 1])
    return dp


def _compute_lcs_diff_lines(before_text: str, after_text: str) -> list[dict[str, Any]]:
    old_lines = before_text.replace("\r\n", "\n").split("\n") if before_text else []
    new_lines = after_text.replace("\r\n", "\n").split("\n") if after_text else []
    m, n = len(old_lines), len(new_lines)
    if m + n > MAX_LCS_DIFF_LINES:
        return _linear_fallback_diff(old_lines, new_lines)

    dp = _build_lcs_table(old_lines, new_lines)
    diff: list[dict[str, Any]] = []
    i = j = 0
    while i < m and j < n:
        if old_lines[i] == new_lines[j]:
            diff.append({"type": "same", "line": old_lines[i], "old": i + 1, "new": j + 1})
            i += 1
            j += 1
        elif dp[i + 1][j] >= dp[i][j + 1]:
            diff.append({"type": "del", "line": old_lines[i], "old": i + 1})
            i += 1
        else:
            diff.append({"type": "add", "line": new_lines[j], "new": j + 1})
            j += 1
    while i < m:
        diff.append({"type": "del", "line": old_lines[i], "old": i + 1})
        i += 1
    while j < n:
        diff.append({"type": "add", "line": new_lines[j], "new": j + 1})
        j += 1
    return diff


def build_diff_hunks(
    before_text: str,
    after_text: str,
    *,
    context_lines: int = 3,
) -> list[dict[str, Any]]:
    """Group line diffs into deterministic PR hunks matching ``app/lib/diff-hunks.ts``."""
    entries = _compute_lcs_diff_lines(before_text, after_text)
    change_indices = [idx for idx, e in enumerate(entries) if e["type"] != "same"]
    if not change_indices:
        return []

    ranges: list[tuple[int, int]] = []
    for idx in change_indices:
        start = max(0, idx - context_lines)
        end = min(len(entries) - 1, idx + context_lines)
        if ranges and start <= ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], max(ranges[-1][1], end))
        else:
            ranges.append((start, end))

    hunks: list[dict[str, Any]] = []
    for h_idx, (start, end) in enumerate(ranges, start=1):
        slice_entries = entries[start : end + 1]
        old_nums = [int(e["old"]) for e in slice_entries if "old" in e]
        new_nums = [int(e["new"]) for e in slice_entries if "new" in e]
        hunks.append(
            {
                "hunk_id": f"hunk-{h_idx}",
                "entry_start": start,
                "entry_end": end,
                "old_start": old_nums[0] if old_nums else 1,
                "old_lines": len(old_nums),
                "new_start": new_nums[0] if new_nums else 1,
                "new_lines": len(new_nums),
                "lines": slice_entries,
            }
        )
    return hunks


def apply_hunk_reverts_to_text(
    before_text: str,
    after_text: str,
    revert_hunk_ids: set[str],
    *,
    context_lines: int = 3,
) -> str:
    """Deterministically revert selected hunk IDs back to *before_text* (0 LLM tokens)."""
    if not revert_hunk_ids:
        return after_text
    entries = _compute_lcs_diff_lines(before_text, after_text)
    hunks = build_diff_hunks(before_text, after_text, context_lines=context_lines)
    reverted_indices: set[int] = set()
    for hunk in hunks:
        if str(hunk["hunk_id"]) in revert_hunk_ids:
            reverted_indices.update(range(int(hunk["entry_start"]), int(hunk["entry_end"]) + 1))

    if not reverted_indices:
        return after_text

    rebuilt: list[str] = []
    for idx, entry in enumerate(entries):
        keep_types = {"same", "del"} if idx in reverted_indices else {"same", "add"}
        if entry["type"] in keep_types:
            rebuilt.append(str(entry["line"]))
    return "\n".join(rebuilt)
