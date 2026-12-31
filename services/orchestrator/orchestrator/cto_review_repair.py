"""CTO Inline PR Diff Review & Bounded Surgical Revision Engine (Pillar 4A).

Applies deterministic per-hunk reverts (0 LLM tokens) and line-anchored
``@specialist`` inline review comments onto a mission's Git workspace branch
(honoring Decision D1 single-specialist routing), rotates ``artifact_digest``
and ``revisionFingerprint``, and re-verifies Runtime QC, baseline preservation,
and ``AGENT-60-VALIDATOR`` requirement receipts.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import uuid
from collections import OrderedDict
from datetime import UTC, datetime
from typing import Any

from shared_runtime.pii_guard import redact_pii

from . import build_artifacts as build_artifact_support
from . import storage, storage_epics
from .audit_events import record_audit_event
from .expanded_roles import compute_artifact_digest, run_independent_requirement_validation
from .file_tree import (
    detect_truncated_source,
    parse_file_tree,
    sanitize_rel_path,
    serialize_file_tree,
)
from .llm_safety import check_outbound_prompt, sanitize_outbound_prompt
from .mission_flow import append_chain_event, resolve_specialist_agent_id, with_chain_defaults
from .mission_flow_v2.build_merge_helpers import _ensure_verified_build_artifact
from .mission_flow_v2.phases_runtime import _evaluate_workspace_preservation
from .models import MissionState
from .rqca_agent import RQCA_HARNESS_VERSION, run_runtime_qc
from .rqca_repair import _prioritize_repair_files, merge_repaired_files, summarize_bundle_symbols
from .security_compliance import build_security_compliance_report
from .tools_types import wrap_untrusted_content
from .workspace import _run_git, sync_generated_output_to_workspace, workspace_from_mission_metadata

LOGGER = logging.getLogger(__name__)
_MAX_REVIEW_LOCKS = 256
_REVIEW_MISSION_LOCKS: OrderedDict[str, asyncio.Lock] = OrderedDict()


def _get_mission_review_lock(mission_id: str) -> asyncio.Lock:
    existing = _REVIEW_MISSION_LOCKS.get(mission_id)
    if existing is not None:
        _REVIEW_MISSION_LOCKS.move_to_end(mission_id)
        return existing
    if len(_REVIEW_MISSION_LOCKS) >= _MAX_REVIEW_LOCKS:
        for key, candidate in list(_REVIEW_MISSION_LOCKS.items()):
            if not candidate.locked():
                _REVIEW_MISSION_LOCKS.pop(key, None)
                break
    lock = asyncio.Lock()
    _REVIEW_MISSION_LOCKS[mission_id] = lock
    return lock

REVIEW_REVISION_SCHEMA_VERSION = "review_revision_report.v1"

_ADVISORY_MENTION_DIRECTIVES: dict[str, str] = {
    "AGENT-05-SECURITY": (
        "Enforce OWASP Top-10 input validation, constant-time secret comparison, "
        "parameterized queries, and zero hardcoded credentials."
    ),
    "AGENT-42-DESIGNER": (
        "Enforce WCAG 2.1 AA contrast (>= 4.5:1 text, >= 3:1 controls), responsive "
        "spacing tokens, and clear empty/loading/error/success UX states."
    ),
    "AGENT-10-TESTER": (
        "Ensure deterministic boundary assertions and regression coverage for the reviewed lines."
    ),
    "AGENT-52-ACCESSIBILITY": (
        "Ensure semantic ARIA roles, accessible labels, keyboard navigation, and visible :focus-visible rings."
    ),
}


class RevisionConflictError(ValueError):
    """Raised when a CTO review batch targets a stale revisionFingerprint."""


def _fnv_fallback_digest(text: str) -> str:
    h1 = 0x811C9DC5
    h2 = 0x811C9DC5
    length = len(text)
    for idx in range(length):
        h1 = ((h1 ^ ord(text[idx])) * 0x01000193) & 0xFFFFFFFF
        h2 = ((h2 ^ ord(text[length - 1 - idx])) * 0x01000193) & 0xFFFFFFFF
    return f"{length:x}-{h1:08x}{h2:08x}"


def compute_mission_revision_fingerprint(
    mission_id: str,
    artifact: dict[str, Any] | None,
) -> str:
    """Compute the exact revisionFingerprint string used by Mission Control OutputPage."""
    if not artifact:
        return mission_id
    art_id = str(artifact.get("artifact_id") or "")
    art_type = str(artifact.get("artifact_type") or "generated_code")
    raw_sha = artifact.get("digest_sha256")
    if isinstance(raw_sha, str) and len(raw_sha.strip()) >= 8:
        digest = raw_sha.strip()
    else:
        digest = _fnv_fallback_digest(str(artifact.get("artifact_text") or ""))
    return f"{mission_id}:{art_id}:{art_type}:{digest}"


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
    if m + n > 1400:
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


def _format_single_comment_block(idx: int, item: dict[str, Any], fpath: str) -> str:
    start_l = max(1, int(item.get("start_line") or 1))
    end_l = max(start_l, int(item.get("end_line") or start_l))
    severity = str(item.get("severity") or "must_fix").strip().lower()
    clean_instr = redact_pii(str(item.get("instruction") or "").strip()[:1200])[0]
    dom_ctx = item.get("dom_context")
    dom_summary = ""
    if isinstance(dom_ctx, dict) and dom_ctx.get("selector"):
        sel = redact_pii(str(dom_ctx.get("selector"))[:200])[0]
        dom_summary = (
            f"\nDOM Element Context: selector={sel!r}, "
            f"contrast={dom_ctx.get('contrast_ratio')!r}, styles={dom_ctx.get('computed_styles')!r}"
        )
    wrapped = wrap_untrusted_content(
        f"[{severity.upper()}] {fpath} lines {start_l}-{end_l}: {clean_instr}{dom_summary}",
        source=f"cto_review:{fpath}:{start_l}-{end_l}",
        kind="cto_inline_review",
    )
    return f"Comment #{idx}:\n{wrapped}"


def _format_review_directives_for_prompt(
    comments: list[dict[str, Any]],
) -> tuple[str, list[str], set[str]]:
    target_files: list[str] = []
    tester_test_files: set[str] = set()
    blocks: list[str] = []
    advisory_notes: list[str] = []
    seen_mentions: set[str] = set()

    for idx, item in enumerate(comments[:30], start=1):
        fpath = sanitize_rel_path(str(item.get("file_path") or ""))
        if not fpath:
            continue
        if fpath not in target_files:
            target_files.append(fpath)
        mention = str(item.get("mention_agent_id") or "").strip().upper()
        if mention == "AGENT-10-TESTER":
            tester_test_files.add(fpath)
        if mention in _ADVISORY_MENTION_DIRECTIVES and mention not in seen_mentions:
            seen_mentions.add(mention)
            advisory_notes.append(f"- {mention}: {_ADVISORY_MENTION_DIRECTIVES[mention]}")
        blocks.append(_format_single_comment_block(idx, item, fpath))

    header = "\n".join(advisory_notes)
    combined = (f"Specialist Review Guardrails:\n{header}\n\n" if header else "") + "\n\n".join(blocks)
    if check_outbound_prompt(combined, "cto_inline_review"):
        combined = sanitize_outbound_prompt(combined)
    return combined, target_files, tester_test_files


def _merge_cto_repair_bundle(
    original_files: list[dict[str, str]],
    repaired_text: str,
    tester_test_files: set[str],
    fallback_target: str | None,
) -> list[dict[str, str]]:
    orig_code = serialize_file_tree(original_files)
    merged_str = merge_repaired_files(
        orig_code,
        repaired_text,
        original_files=original_files,
        fallback_target_path=fallback_target,
    )
    merged_files = parse_file_tree(merged_str)
    if not tester_test_files:
        return merged_files

    rep_by_path = {
        sanitize_rel_path(f["path"]): f["content"] for f in parse_file_tree(repaired_text)
    }
    updated: list[dict[str, str]] = []
    for entry in merged_files:
        norm = sanitize_rel_path(entry["path"])
        if norm in tester_test_files and norm in rep_by_path:
            candidate = rep_by_path[norm]
            if "contains_truncation_marker" not in detect_truncated_source(norm, candidate):
                updated.append({"path": norm, "content": candidate})
                continue
        updated.append(entry)
    return updated


def _read_workspace_files_and_baselines(
    ws: Any,
    baselines: dict[str, str],
) -> list[dict[str, str]]:
    ws_files: list[dict[str, str]] = []
    for entry in ws.list_files():
        p = sanitize_rel_path(entry["path"])
        if not p:
            continue
        # Text-only bundle: a lossy decode here would be written back and committed.
        # Files left out of the bundle stay untouched in the workspace.
        try:
            (ws.workspace_dir / p).read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        ws_files.append({"path": p, "content": ws.read_file(p)})
        try:
            baselines[p] = ws.read_file(p, revision=ws.base_commit)
        except FileNotFoundError:
            baselines.setdefault(p, "")
    return ws_files


def _extract_current_files_and_baselines(
    mission: Any,
    metadata: dict[str, Any],
    primary_artifact: dict[str, Any] | None,
    settings: Any,
) -> tuple[list[dict[str, str]], dict[str, str]]:
    baselines: dict[str, str] = {}
    raw_src = metadata.get("source_code")
    if isinstance(raw_src, str) and raw_src.strip():
        for item in parse_file_tree(raw_src):
            baselines[sanitize_rel_path(item["path"])] = item["content"]

    ws = workspace_from_mission_metadata(metadata, settings=settings)
    if ws is not None:
        ws_files = _read_workspace_files_and_baselines(ws, baselines)
        if ws_files:
            return ws_files, baselines

    raw_gen = metadata.get("generated_output")
    gen: dict[str, Any] = raw_gen if isinstance(raw_gen, dict) else {}
    raw_code = str(gen.get("generated_code") or gen.get("code") or "")
    if not raw_code and primary_artifact:
        raw_code = str(primary_artifact.get("artifact_text") or "")
    parsed = parse_file_tree(raw_code)
    if parsed:
        return parsed, baselines
    fallback_name = str(
        gen.get("filename")
        or (primary_artifact or {}).get("artifact_id")
        or f"main.{mission.requested_target_language or 'py'}"
    )
    single = [{"path": sanitize_rel_path(fallback_name) or "main.py", "content": raw_code}]
    return (single if raw_code else []), baselines


async def _invoke_specialist_review_repair(
    *,
    mission: Any,
    metadata: dict[str, Any],
    current_files: list[dict[str, str]],
    comments: list[dict[str, Any]],
    target_language: str,
) -> list[dict[str, str]]:
    from . import mission_flow_v2 as mf2_pkg  # noqa: PLC0415

    prompt_directives, target_files, tester_files = _format_review_directives_for_prompt(comments)
    if not target_files:
        return current_files

    specialist_id = str(
        metadata.get("assigned_specialist_agent_id")
        or resolve_specialist_agent_id(target_language)
    )
    full_code = serialize_file_tree(current_files)
    focused_code, prioritized_targets = _prioritize_repair_files(current_files, target_files, [])
    repair_context = {
        "attempt": 1,
        "max_attempts": 1,
        "exit_code": 1,
        "stderr_preview": f"CTO Inline Code Review Directives:\n{prompt_directives}"[:4000],
        "stdout_preview": "",
        "previous_code": focused_code,
        "file_tree_manifest": [f["path"] for f in current_files],
        "failing_files": prioritized_targets,
        "related_files": [],
        "symbol_index_summary": summarize_bundle_symbols(full_code),
    }
    mission_ctx = {
        "mission_id": mission.mission_id,
        "prompt": mission.prompt,
        "requested_target_language": target_language,
        "feature_contract": metadata.get("feature_contract"),
        "specialist_plan": metadata.get("specialist_plan"),
        "runtime_qc_repair_context": repair_context,
    }
    raw_mc = metadata.get("mission_contract")
    reply = await mf2_pkg.generate_code_from_contract(
        mission_context=mission_ctx,
        specialist_agent_id=specialist_id,
        mission_contract=raw_mc if isinstance(raw_mc, dict) else {},
        logicnodes=[],
        target_language=target_language,
    )
    rep_text = str((reply or {}).get("generated_code") or "") if isinstance(reply, dict) else ""
    if not rep_text.strip():
        return current_files
    fallback_path = target_files[0] if len(target_files) == 1 else None
    return _merge_cto_repair_bundle(current_files, rep_text, tester_files, fallback_path)


def _apply_file_hunk_reverts(
    files_list: list[dict[str, str]],
    baselines: dict[str, str],
    hunk_reverts: list[dict[str, Any]] | None,
) -> tuple[list[dict[str, str]], int]:
    reverts_by_file: dict[str, set[str]] = {}
    for rev in hunk_reverts or []:
        if isinstance(rev, dict) and rev.get("file_path") and rev.get("hunk_id"):
            reverts_by_file.setdefault(sanitize_rel_path(str(rev["file_path"])), set()).add(
                str(rev["hunk_id"])
            )
    updated_files: list[dict[str, str]] = []
    for entry in files_list:
        norm_p = sanitize_rel_path(entry["path"])
        if norm_p in reverts_by_file:
            reverted_txt = apply_hunk_reverts_to_text(
                baselines.get(norm_p, ""), entry["content"], reverts_by_file[norm_p]
            )
            updated_files.append({"path": norm_p, "content": reverted_txt})
        else:
            updated_files.append(entry)
    return updated_files, sum(len(v) for v in reverts_by_file.values())


async def _run_post_review_verification(
    *,
    mission_id: str,
    metadata: dict[str, Any],
    new_gen: dict[str, Any],
    new_digest: str,
    target_lang: str,
    settings: Any,
) -> tuple[str, dict[str, Any]]:
    qc_verdict = "SKIPPED"
    serialized = str(new_gen.get("generated_code") or "")
    if bool(getattr(settings, "rqca_agent_enabled", False)) and serialized.strip():
        raw_manifest = metadata.get("testdata_manifest")
        manifest: dict[str, Any] = dict(raw_manifest) if isinstance(raw_manifest, dict) else {}
        raw_tests = metadata.get("integration_tests")
        tests_dict: dict[str, Any] | None = raw_tests if isinstance(raw_tests, dict) else None
        execution = await run_runtime_qc(
            mission_id=mission_id,
            generated_output=new_gen,
            testdata_manifest=manifest,
            integration_tests=tests_dict,
            language=target_lang,
            settings=settings,
        )
        execution["artifact_digest"] = new_digest
        qc_verdict = str(execution.get("verdict") or "PASS").upper()
        preservation = await _evaluate_workspace_preservation(
            metadata=metadata,
            settings=settings,
            enforcement_enabled=bool(getattr(settings, "rqca_enforcement_enabled", False)),
        )
        metadata["runtime_qc_report"] = {
            **execution,
            "qc_assessment": {"qc_verdict": "PASS" if qc_verdict == "PASS" else "FAIL"},
            "harness_version": RQCA_HARNESS_VERSION,
            **({"preservation_report": preservation} if isinstance(preservation, dict) else {}),
        }

    fc = metadata.get("feature_contract")
    mc = metadata.get("mission_contract")
    rqc = metadata.get("runtime_qc_report")
    prev_val = metadata.get("requirement_validation_report")
    val_report = run_independent_requirement_validation(
        mission_id=mission_id,
        generated_output=new_gen,
        feature_contract=fc if isinstance(fc, dict) else None,
        mission_contract=mc if isinstance(mc, dict) else None,
        runtime_qc_report=rqc if isinstance(rqc, dict) else None,
        previous_validation=prev_val if isinstance(prev_val, dict) else None,
        build_tier=str(metadata.get("build_tier") or "full_v1"),
    )
    metadata["requirement_validation_report"] = val_report
    # The push gate needs a scan of the revised code, not of the one it replaced.
    metadata["security_compliance_report"] = build_security_compliance_report(
        mission_id=mission_id,
        metadata=metadata,
        enforcement_enabled=bool(
            getattr(settings, "mission_security_compliance_enforcement_enabled", False)
        ),
    )
    return qc_verdict, val_report


async def _persist_review_batch_safe(
    *,
    settings: Any,
    mission_id: str,
    base_fp: str,
    new_fp: str,
    old_digest: str,
    new_digest: str,
    qc_verdict: str,
    hunk_reverts: list[dict[str, Any]] | None,
    comments: list[dict[str, Any]],
    report: dict[str, Any],
    operator_id: str,
    batch_id: str,
) -> None:
    try:
        await asyncio.to_thread(
            storage_epics.insert_mission_review_batch,
            settings,
            mission_id=mission_id,
            base_revision_fingerprint=base_fp,
            new_revision_fingerprint=new_fp,
            old_artifact_digest=old_digest,
            new_artifact_digest=new_digest,
            status="applied" if qc_verdict in {"PASS", "SKIPPED"} else "blocked",
            hunk_reverts=list(hunk_reverts or []),
            comments=comments,
            result=report,
            created_by=operator_id,
            review_batch_id=batch_id,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("failed to persist mission_review_batches row for %s: %s", mission_id, exc)


def _select_primary_code_artifact(artifacts: list[dict[str, Any]]) -> dict[str, Any] | None:
    return next(
        (a for a in artifacts if str(a.get("artifact_type") or "") == "generated_code"),
        artifacts[0] if artifacts else None,
    )


def _rollback_workspace_head(ws: Any, prev_head: str | None) -> None:
    if ws is None or not prev_head:
        return
    try:
        _run_git(ws.workspace_dir, ["reset", "--hard", prev_head], check=False)
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("failed rolling back workspace %s to %s: %s", ws.workspace_id, prev_head, exc)


async def apply_cto_review_batch(
    *,
    app: Any,
    settings: Any,
    mission_id: str,
    base_revision_fingerprint: str,
    hunk_reverts: list[dict[str, Any]] | None = None,
    comments: list[dict[str, Any]] | None = None,
    max_repair_attempts: int = 2,
    operator_id: str = "operator",
) -> dict[str, Any]:
    """Apply hunk reverts + inline ``@specialist`` comments, rotate digests, and re-verify QC."""
    del max_repair_attempts
    review_lock = _get_mission_review_lock(mission_id)
    async with review_lock:
        return await _apply_cto_review_batch_locked(
            app=app,
            settings=settings,
            mission_id=mission_id,
            base_revision_fingerprint=base_revision_fingerprint,
            hunk_reverts=hunk_reverts,
            comments=comments,
            operator_id=operator_id,
        )


async def _apply_cto_review_batch_locked(
    *,
    app: Any,
    settings: Any,
    mission_id: str,
    base_revision_fingerprint: str,
    hunk_reverts: list[dict[str, Any]] | None,
    comments: list[dict[str, Any]] | None,
    operator_id: str,
) -> dict[str, Any]:
    mission = await asyncio.to_thread(storage.fetch_mission, settings, mission_id)
    if mission is None:
        raise KeyError(f"Mission {mission_id!r} not found")
    if mission.state not in {MissionState.complete, MissionState.verified}:
        raise ValueError(
            f"Mission {mission_id} is in state {mission.state.value}; "
            "inline CTO review applies only to COMPLETE or parked VERIFIED missions."
        )

    artifacts = await asyncio.to_thread(storage.list_build_artifacts, settings, mission_id, 25)
    primary_art = _select_primary_code_artifact(artifacts)
    live_fp = compute_mission_revision_fingerprint(mission_id, primary_art)
    if str(base_revision_fingerprint).strip() != live_fp:
        raise RevisionConflictError(
            f"Stale revisionFingerprint {base_revision_fingerprint!r} != current {live_fp!r}"
        )

    metadata = with_chain_defaults(copy.deepcopy(mission.metadata), mission.requested_target_language)
    raw_old_gen = metadata.get("generated_output")
    old_gen: dict[str, Any] = dict(raw_old_gen) if isinstance(raw_old_gen, dict) else {}
    target_lang = str(
        mission.requested_target_language or old_gen.get("language") or "python"
    ).strip().lower()
    files_list, baselines = await asyncio.to_thread(
        _extract_current_files_and_baselines, mission, metadata, primary_art, settings
    )
    old_digest = compute_artifact_digest(old_gen) if old_gen else str((primary_art or {}).get("digest_sha256") or "")

    updated_files, revert_count = _apply_file_hunk_reverts(files_list, baselines, hunk_reverts)
    clean_comments = [c for c in (comments or []) if isinstance(c, dict) and str(c.get("instruction") or "").strip()]
    if clean_comments:
        updated_files = await _invoke_specialist_review_repair(
            mission=mission,
            metadata=metadata,
            current_files=updated_files,
            comments=clean_comments,
            target_language=target_lang,
        )

    serialized = serialize_file_tree(updated_files) if len(updated_files) > 1 else (
        updated_files[0]["content"] if updated_files else ""
    )
    new_gen: dict[str, Any] = {
        **old_gen,
        "language": target_lang,
        "filename": str(old_gen.get("filename") or (updated_files[0]["path"] if updated_files else "main.py")),
        "generated_code": serialized,
        "code": serialized,
        "code_length_chars": len(serialized),
        "files": updated_files,
        "file_count": len(updated_files),
        "generated_at": datetime.now(UTC).isoformat(),
    }
    new_digest = compute_artifact_digest(new_gen)
    metadata["generated_output"] = new_gen
    metadata.pop("equivalence_report", None)
    metadata.pop("security_compliance_report", None)

    ws_before = await asyncio.to_thread(workspace_from_mission_metadata, metadata, settings=settings)
    prev_head = await asyncio.to_thread(ws_before.current_head) if ws_before is not None else None
    await asyncio.to_thread(
        sync_generated_output_to_workspace,
        mission_id,
        metadata,
        new_gen,
        commit_message=f"mission {mission_id}: cto inline review revision",
        settings=settings,
    )
    try:
        qc_verdict, val_report = await _run_post_review_verification(
            mission_id=mission_id,
            metadata=metadata,
            new_gen=new_gen,
            new_digest=new_digest,
            target_lang=target_lang,
            settings=settings,
        )
    except Exception:
        await asyncio.to_thread(_rollback_workspace_head, ws_before, prev_head)
        raise

    specialist_id = str(
        metadata.get("assigned_specialist_agent_id") or resolve_specialist_agent_id(target_lang)
    )
    append_chain_event(
        metadata,
        event_type="MISSION_CTO_REVIEW_APPLIED",
        agent_id=specialist_id,
        details={
            "comment_count": len(clean_comments),
            "hunk_revert_count": revert_count,
            "old_artifact_digest": old_digest,
            "new_artifact_digest": new_digest,
            "qc_verdict": qc_verdict,
        },
    )
    persisted = await asyncio.to_thread(
        storage.update_mission_metadata, settings, mission_id, metadata
    ) or mission
    persisted.metadata = metadata
    if build_artifact_support.mission_requires_build_artifact(metadata):
        persisted = await _ensure_verified_build_artifact(app=app, settings=settings, mission=persisted)

    new_artifacts = await asyncio.to_thread(storage.list_build_artifacts, settings, mission_id, 25)
    new_fp = compute_mission_revision_fingerprint(mission_id, _select_primary_code_artifact(new_artifacts))
    batch_id = f"revbatch-{uuid.uuid4().hex[:12]}"
    report = {
        "schema_version": REVIEW_REVISION_SCHEMA_VERSION,
        "review_batch_id": batch_id,
        "mission_id": mission_id,
        "base_revision_fingerprint": base_revision_fingerprint,
        "new_revision_fingerprint": new_fp,
        "old_artifact_digest": old_digest,
        "new_artifact_digest": new_digest,
        "applied_comment_count": len(clean_comments),
        "reverted_hunk_count": revert_count,
        "qc_verdict": qc_verdict,
        "receipts_verified_count": int(val_report.get("verified_count") or 0),
        "stale_evidence_invalidated": bool(val_report.get("stale_evidence_invalidated")),
    }
    await _persist_review_batch_safe(
        settings=settings,
        mission_id=mission_id,
        base_fp=base_revision_fingerprint,
        new_fp=new_fp,
        old_digest=old_digest,
        new_digest=new_digest,
        qc_verdict=qc_verdict,
        hunk_reverts=hunk_reverts,
        comments=clean_comments,
        report=report,
        operator_id=operator_id,
        batch_id=batch_id,
    )
    if app is not None:
        await record_audit_event(
            app,
            mission_id=mission_id,
            mission=persisted,
            agent_id=specialist_id,
            service_name="orchestrator",
            event_type="MISSION_CTO_REVIEW_APPLIED",
            object_type="review_batch",
            object_id=batch_id,
            payload_summary={
                "applied_comment_count": len(clean_comments),
                "reverted_hunk_count": revert_count,
                "qc_verdict": qc_verdict,
            },
            content_hash_source=report,
        )
    return {"mission": persisted, "report": report}
