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
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shared_runtime.pii_guard import redact_pii

from . import build_artifacts as build_artifact_support
from . import storage, storage_epics
from .artifact_content import ArtifactContentUnavailable, load_build_artifact_with_text
from .audit_events import record_audit_event
from .cto_review_hunks import apply_hunk_reverts_to_text, build_diff_hunks
from .equivalence_verifier import build_equivalence_report, mission_requires_equivalence
from .expanded_roles import compute_artifact_digest, run_independent_requirement_validation
from .file_tree import (
    detect_truncated_source,
    parse_file_tree,
    sanitize_rel_path,
    serialize_file_tree,
)
from .lifecycle_ownership import publish_terminal_mission_marker
from .llm_cost_ledger import get_mission_spend_cap_block
from .llm_delegation import config as llm_config
from .llm_safety import check_outbound_prompt, sanitize_outbound_prompt
from .mission_attention import COMPLETION_BLOCKED_EVENT, is_completion_blocked
from .mission_flow import append_chain_event, resolve_specialist_agent_id, with_chain_defaults
from .mission_flow_v2.base import _data_classification_scope, _resolve_data_classification
from .mission_flow_v2.build_merge_helpers import (
    _contained_delivery_path,
    _ensure_verified_build_artifact,
)
from .mission_flow_v2.phases_delivery import _evaluate_behavioural_equivalence_report
from .mission_flow_v2.phases_runtime import _evaluate_workspace_preservation
from .mission_flow_v2.runtime_qc_helpers import _register_runtime_spend_policy
from .mission_vault import load_vault
from .models import MissionState
from .rqca_agent import RQCA_HARNESS_VERSION, run_runtime_qc
from .rqca_repair import _prioritize_repair_files, merge_repaired_files, summarize_bundle_symbols
from .security_compliance import build_security_compliance_report
from .tools_types import wrap_untrusted_content
from .workspace import _run_git, sync_generated_output_to_workspace, workspace_from_mission_metadata

__all__ = [
    "RevisionConflictError",
    "ReviewNotAppliedError",
    "apply_cto_review_batch",
    "apply_hunk_reverts_to_text",
    "build_diff_hunks",
    "compute_mission_revision_fingerprint",
]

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


class ReviewNotAppliedError(ValueError):
    """Raised when a review batch left the delivered revision unchanged."""


_REVIEW_APPLIED_EVENT = "MISSION_CTO_REVIEW_APPLIED"
_FAILED_QC_VERDICTS = frozenset({"FAIL", "FAILED", "BLOCKED", "ERROR", "TIMEOUT"})


@asynccontextmanager
async def _review_llm_scope(
    app: Any, settings: Any, mission: Any, vault: dict[str, Any] | None
) -> AsyncIterator[None]:
    """Give review LLM calls the mission's identity, spend cap, vault and data tier.

    Completion marks a mission terminal, which aborts its LLM calls and drops its
    spend policy, so a COMPLETE mission is reopened here and closed again on exit.
    """
    mission_id = mission.mission_id
    metadata = mission.metadata if isinstance(mission.metadata, dict) else {}
    redis_client = getattr(getattr(app, "state", None), "redis", None)
    supplied = {k: v for k, v in (vault or {}).items() if isinstance(v, str) and v}
    secrets = {**await load_vault(redis_client, mission_id), **supplied}
    mission_token = llm_config.current_mission_id.set(mission_id)
    settings_token = llm_config.current_settings.set(settings)
    vault_token = llm_config.current_vault_secrets.set(secrets)
    is_complete = mission.state == MissionState.complete
    try:
        if is_complete:
            llm_config.clear_mission_terminal(mission_id)
        _register_runtime_spend_policy(mission_id, metadata)
        with _data_classification_scope(_resolve_data_classification(mission, metadata)):
            yield
    finally:
        llm_config.current_vault_secrets.reset(vault_token)
        llm_config.current_settings.reset(settings_token)
        llm_config.current_mission_id.reset(mission_token)
        if is_complete:
            await publish_terminal_mission_marker(redis_client, mission_id)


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


def _format_single_comment_block(idx: int, item: dict[str, Any], fpath: str) -> str:
    start_l = max(1, int(item.get("start_line") or 1))
    end_l = max(start_l, int(item.get("end_line") or start_l))
    severity = str(item.get("severity") or "must_fix").strip().lower()
    clean_instr = redact_pii(str(item.get("instruction") or "").strip()[:2000])[0]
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

    for idx, item in enumerate(comments, start=1):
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
            continue  # Added by the mission: reverting it in full deletes it.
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
        # Listed artifacts carry no text. Revising "" would replace the delivery with nothing.
        try:
            loaded = load_build_artifact_with_text(settings, mission.mission_id, primary_artifact)
        except ArtifactContentUnavailable as exc:
            raise ReviewNotAppliedError(f"The delivered code could not be read: {exc}") from exc
        raw_code = str(loaded.get("artifact_text") or "")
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
        raise ReviewNotAppliedError("No review comment names a valid file, so nothing was changed.")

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
        "stderr_preview": "",
        "review_directives": prompt_directives,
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
        capped = get_mission_spend_cap_block(mission.mission_id) is not None
        raise ReviewNotAppliedError(
            "The mission spend cap blocked this revision, so nothing was changed."
            if capped
            else "The specialist model returned no revision, so nothing was changed."
        )
    fallback_path = target_files[0] if len(target_files) == 1 else None
    merged = _merge_cto_repair_bundle(current_files, rep_text, tester_files, fallback_path)
    return _keep_untouched_files(current_files, merged)


def _keep_untouched_files(
    before: list[dict[str, str]], merged: list[dict[str, str]]
) -> list[dict[str, str]]:
    """Undo the bundle round trip (trailing whitespace, dropped files) where nothing changed."""
    merged_by_path = {sanitize_rel_path(f["path"]): f for f in merged}
    kept: list[dict[str, str]] = []
    for entry in before:
        after = merged_by_path.pop(sanitize_rel_path(entry["path"]), None)
        unchanged = after is None or after["content"].rstrip() == entry["content"].rstrip()
        kept.append(entry if unchanged or after is None else after)
    return [*kept, *merged_by_path.values()]


def _apply_file_hunk_reverts(
    files_list: list[dict[str, str]],
    baselines: dict[str, str],
    hunk_reverts: list[dict[str, Any]] | None,
) -> tuple[list[dict[str, str]], int, set[str]]:
    reverts_by_file: dict[str, set[str]] = {}
    for rev in hunk_reverts or []:
        if isinstance(rev, dict) and rev.get("file_path") and rev.get("hunk_id"):
            reverts_by_file.setdefault(sanitize_rel_path(str(rev["file_path"])), set()).add(
                str(rev["hunk_id"])
            )
    updated_files: list[dict[str, str]] = []
    removed_paths: set[str] = set()
    for entry in files_list:
        norm_p = sanitize_rel_path(entry["path"])
        if norm_p in reverts_by_file:
            reverted_txt = apply_hunk_reverts_to_text(
                baselines.get(norm_p, ""), entry["content"], reverts_by_file[norm_p]
            )
            if not reverted_txt and norm_p not in baselines:
                removed_paths.add(norm_p)
                continue
            updated_files.append({"path": norm_p, "content": reverted_txt})
        else:
            updated_files.append(entry)
    return updated_files, sum(len(v) for v in reverts_by_file.values()), removed_paths


async def _rebuild_equivalence_report(
    *, mission: Any, metadata: dict[str, Any], settings: Any
) -> None:
    """Recheck equivalence for the revised code, as the completion gate does."""
    if not mission_requires_equivalence(metadata):
        return
    artifact = build_artifact_support.build_generated_output_artifact(
        mission_id=mission.mission_id,
        requested_target_language=mission.requested_target_language,
        metadata=metadata,
    )
    report = build_equivalence_report(
        mission_id=mission.mission_id,
        requested_target_language=mission.requested_target_language,
        metadata=metadata,
        build_artifacts=[artifact],
        enforcement_enabled=bool(
            getattr(settings, "mission_equivalence_enforcement_enabled", False)
        ),
    )
    metadata["equivalence_report"] = await _evaluate_behavioural_equivalence_report(
        mission=mission, metadata=metadata, settings=settings, report=report
    )


def _revision_rejection_reason(qc_verdict: str, metadata: dict[str, Any]) -> str | None:
    """Explain why a revision may not replace delivered code, or None when it may."""
    if qc_verdict in _FAILED_QC_VERDICTS:
        return f"Runtime QC returned {qc_verdict}"
    qc_report = metadata.get("runtime_qc_report")
    preservation = qc_report.get("preservation_report") if isinstance(qc_report, dict) else None
    if isinstance(preservation, dict) and preservation.get("verdict") == "REGRESSED":
        return "Existing behaviour regressed"
    for key, label in (
        ("equivalence_report", "Equivalence"),
        ("security_compliance_report", "Security compliance"),
        ("requirement_validation_report", "Requirement validation"),
    ):
        gate = metadata.get(key)
        if isinstance(gate, dict) and gate.get("blocking") is True:
            return f"{label} verification is blocking"
    return None


async def _run_post_review_verification(
    *,
    mission: Any,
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
    await _rebuild_equivalence_report(mission=mission, metadata=metadata, settings=settings)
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
    status: str | None = None,
) -> bool:
    """Record the review in the project's history; ``False`` when it could not be saved."""
    try:
        await asyncio.to_thread(
            storage_epics.insert_mission_review_batch,
            settings,
            mission_id=mission_id,
            base_revision_fingerprint=base_fp,
            new_revision_fingerprint=new_fp,
            old_artifact_digest=old_digest,
            new_artifact_digest=new_digest,
            status=status or ("applied" if qc_verdict in {"PASS", "SKIPPED"} else "blocked"),
            hunk_reverts=list(hunk_reverts or []),
            comments=comments,
            result=report,
            created_by=operator_id,
            review_batch_id=batch_id,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("failed to persist mission_review_batches row for %s: %s", mission_id, exc)
        return False
    return True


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


def _remove_delivered_files(settings: Any, mission_id: str, removed_paths: set[str]) -> None:
    """Drop reverted files from the delivery folder, which the exporter only adds to."""
    raw_dir = getattr(settings, "delivery_dir", None)
    if not removed_paths or not isinstance(raw_dir, (str, Path)) or not str(raw_dir).strip():
        return
    mission_dir = Path(raw_dir) / Path(mission_id).name
    for rel_path in sorted(removed_paths):
        try:
            _contained_delivery_path(mission_dir, rel_path).unlink(missing_ok=True)
        except (OSError, ValueError) as exc:
            LOGGER.warning("could not remove reverted file from delivery: %s", exc)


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
    vault: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply hunk reverts + inline ``@specialist`` comments, rotate digests, and re-verify QC."""
    # One paid attempt per review: the field stays only so existing clients keep working.
    del max_repair_attempts
    review_lock = _get_mission_review_lock(mission_id)
    if review_lock.locked():
        # Queueing a retry would pay for the same revision again if this one is rejected.
        raise RevisionConflictError("A review is already running for this mission.")
    async with review_lock:
        mission, primary_art = await _load_reviewable_mission(
            settings, mission_id, base_revision_fingerprint
        )
        clean_comments = [
            c
            for c in (comments or [])
            if isinstance(c, dict) and str(c.get("instruction") or "").strip()
        ]
        async with _review_llm_scope(app, settings, mission, vault):
            try:
                return await _apply_review_revision(
                    app=app,
                    settings=settings,
                    mission=mission,
                    primary_art=primary_art,
                    base_fp=str(base_revision_fingerprint).strip(),
                    hunk_reverts=hunk_reverts,
                    comments=clean_comments,
                    operator_id=operator_id,
                )
            except ReviewNotAppliedError as exc:
                await _persist_review_batch_safe(
                    settings=settings,
                    mission_id=mission_id,
                    base_fp=str(base_revision_fingerprint).strip(),
                    new_fp=str(base_revision_fingerprint).strip(),
                    old_digest=str((primary_art or {}).get("digest_sha256") or ""),
                    new_digest="",
                    qc_verdict="SKIPPED",
                    hunk_reverts=hunk_reverts,
                    comments=clean_comments,
                    report={"applied": False, "detail": str(exc)},
                    operator_id=operator_id,
                    batch_id=f"revbatch-{uuid.uuid4().hex[:12]}",
                    status="failed",
                )
                raise


async def _load_reviewable_mission(
    settings: Any, mission_id: str, base_revision_fingerprint: str
) -> tuple[Any, dict[str, Any] | None]:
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
    return mission, primary_art


async def _revise_files(
    *,
    mission: Any,
    metadata: dict[str, Any],
    primary_art: dict[str, Any] | None,
    hunk_reverts: list[dict[str, Any]] | None,
    comments: list[dict[str, Any]],
    target_lang: str,
    settings: Any,
) -> tuple[list[dict[str, str]], int, set[str]]:
    """Return the revised files, or raise when the batch would change nothing."""
    files_list, baselines = await asyncio.to_thread(
        _extract_current_files_and_baselines, mission, metadata, primary_art, settings
    )
    reverted, revert_count, removed = _apply_file_hunk_reverts(files_list, baselines, hunk_reverts)
    if hunk_reverts and reverted == files_list:
        raise ReviewNotAppliedError("None of the selected changes could be reverted.")
    updated = reverted
    if comments:
        updated = await _invoke_specialist_review_repair(
            mission=mission,
            metadata=metadata,
            current_files=reverted,
            comments=comments,
            target_language=target_lang,
        )
        if updated == reverted:
            raise ReviewNotAppliedError(
                "The specialist model made no change for these comments, so nothing was changed."
            )
    if not updated:
        raise ReviewNotAppliedError("This batch would remove every file, so nothing was changed.")
    return updated, revert_count, removed - {sanitize_rel_path(f["path"]) for f in updated}


async def _commit_and_verify(
    *,
    mission: Any,
    metadata: dict[str, Any],
    new_gen: dict[str, Any],
    new_digest: str,
    target_lang: str,
    removed_paths: set[str],
    settings: Any,
) -> tuple[str, dict[str, Any]]:
    """Commit and re-verify the revision; restore the workspace unless it may be kept."""
    mission_id = mission.mission_id
    ws_before = await asyncio.to_thread(
        workspace_from_mission_metadata, metadata, settings=settings
    )
    prev_head = await asyncio.to_thread(ws_before.current_head) if ws_before is not None else None
    try:
        await asyncio.to_thread(
            sync_generated_output_to_workspace,
            mission_id,
            metadata,
            new_gen,
            commit_message=f"mission {mission_id}: cto inline review revision",
            settings=settings,
            exact_files=True,
            removed_paths=sorted(removed_paths),
        )
        qc_verdict, val_report = await _run_post_review_verification(
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            new_gen=new_gen,
            new_digest=new_digest,
            target_lang=target_lang,
            settings=settings,
        )
        # A parked mission is still being repaired, so it keeps the attempt and stays blocked.
        reason = _revision_rejection_reason(qc_verdict, metadata)
        if reason and mission.state == MissionState.complete:
            raise ReviewNotAppliedError(
                f"{reason}, so the revision was discarded and the delivered code is unchanged."
            )
    except BaseException:
        await asyncio.to_thread(_rollback_workspace_head, ws_before, prev_head)
        raise
    return qc_verdict, val_report


def _record_review_event(
    metadata: dict[str, Any], *, state: MissionState, agent_id: str, details: dict[str, Any]
) -> None:
    """Record the review without hiding a completion block that still needs resolving."""
    was_blocked = is_completion_blocked(state, metadata) or (
        state == MissionState.verified
        and bool(metadata.get("completion_blocked"))
        and metadata.get("last_chain_event_type") == _REVIEW_APPLIED_EVENT
    )
    append_chain_event(
        metadata, event_type=_REVIEW_APPLIED_EVENT, agent_id=agent_id, details=details
    )
    if was_blocked:
        # Alerts and resolve-qc-block key off this marker; the trace keeps both events.
        metadata["last_chain_event_type"] = COMPLETION_BLOCKED_EVENT


async def _apply_review_revision(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    primary_art: dict[str, Any] | None,
    base_fp: str,
    hunk_reverts: list[dict[str, Any]] | None,
    comments: list[dict[str, Any]],
    operator_id: str,
) -> dict[str, Any]:
    mission_id = mission.mission_id
    metadata = with_chain_defaults(copy.deepcopy(mission.metadata), mission.requested_target_language)
    raw_old_gen = metadata.get("generated_output")
    old_gen: dict[str, Any] = dict(raw_old_gen) if isinstance(raw_old_gen, dict) else {}
    target_lang = str(
        mission.requested_target_language or old_gen.get("language") or "python"
    ).strip().lower()
    old_digest = (
        compute_artifact_digest(old_gen)
        if old_gen
        else str((primary_art or {}).get("digest_sha256") or "")
    )
    updated_files, revert_count, removed_paths = await _revise_files(
        mission=mission,
        metadata=metadata,
        primary_art=primary_art,
        hunk_reverts=hunk_reverts,
        comments=comments,
        target_lang=target_lang,
        settings=settings,
    )

    serialized = (
        serialize_file_tree(updated_files) if len(updated_files) > 1 else updated_files[0]["content"]
    )
    paths = {f["path"] for f in updated_files}
    old_name = str(old_gen.get("filename") or "")
    new_gen: dict[str, Any] = {
        **old_gen,
        "language": target_lang,
        "filename": (
            old_name if old_name and old_name not in removed_paths else sorted(paths)[0]
        ),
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
    qc_verdict, val_report = await _commit_and_verify(
        mission=mission,
        metadata=metadata,
        new_gen=new_gen,
        new_digest=new_digest,
        target_lang=target_lang,
        removed_paths=removed_paths,
        settings=settings,
    )

    specialist_id = str(
        metadata.get("assigned_specialist_agent_id") or resolve_specialist_agent_id(target_lang)
    )
    _record_review_event(
        metadata,
        state=mission.state,
        agent_id=specialist_id,
        details={
            "comment_count": len(comments),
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
        await asyncio.to_thread(_remove_delivered_files, settings, mission_id, removed_paths)

    new_artifacts = await asyncio.to_thread(storage.list_build_artifacts, settings, mission_id, 25)
    new_fp = compute_mission_revision_fingerprint(mission_id, _select_primary_code_artifact(new_artifacts))
    batch_id = f"revbatch-{uuid.uuid4().hex[:12]}"
    report = {
        "schema_version": REVIEW_REVISION_SCHEMA_VERSION,
        "review_batch_id": batch_id,
        "mission_id": mission_id,
        "base_revision_fingerprint": base_fp,
        "new_revision_fingerprint": new_fp,
        "old_artifact_digest": old_digest,
        "new_artifact_digest": new_digest,
        "applied_comment_count": len(comments),
        "reverted_hunk_count": revert_count,
        "qc_verdict": qc_verdict,
        "receipts_verified_count": int(val_report.get("verified_count") or 0),
        "stale_evidence_invalidated": bool(val_report.get("stale_evidence_invalidated")),
    }
    history_saved = await _persist_review_batch_safe(
        settings=settings,
        mission_id=mission_id,
        base_fp=base_fp,
        new_fp=new_fp,
        old_digest=old_digest,
        new_digest=new_digest,
        qc_verdict=qc_verdict,
        hunk_reverts=hunk_reverts,
        comments=comments,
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
            event_type=_REVIEW_APPLIED_EVENT,
            object_type="review_batch",
            object_id=batch_id,
            payload_summary={
                "applied_comment_count": len(comments),
                "reverted_hunk_count": revert_count,
                "qc_verdict": qc_verdict,
            },
            content_hash_source=report,
        )
    return {"mission": persisted, "report": {**report, "history_saved": history_saved}}
