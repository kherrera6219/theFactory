"""Safe ingestion of target-repo AGENTS.md / CLAUDE.md / .cursorrules into V012 Project Decisions.

Treats all repository convention files as untrusted external input:
- Zero LLM calls during repository import.
- 5-gate prompt-injection, delimiter-escape, privilege-escalation, and PII/secret filter.
- Stages clean conventions strictly as ``status='suggested'``, ``source='import'`` in
  ``project_decisions`` so they never take effect without explicit human operator approval.
"""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

from shared_runtime.pii_guard import redact_pii
from shared_runtime.prompt_guard import check_prompt

from . import storage_projects
from .llm_safety import (
    check_inbound_response,
    get_blocking_inbound_flags,
    sanitize_outbound_prompt,
)
from .project_identity import normalize_project_id
from .tools_types import wrap_untrusted_content
from .workspace import MissionWorkspace, WorkspaceError

LOGGER = logging.getLogger(__name__)

MAX_CONVENTION_FILE_BYTES = 65_536
MAX_SUGGESTIONS_PER_REPO = 24

_EXACT_CONVENTION_FILES: frozenset[str] = frozenset(
    {
        "agents.md",
        "claude.md",
        ".cursorrules",
        ".github/copilot-instructions.md",
        "conventions.md",
    }
)

_FORBIDDEN_POLICY_OVERRIDE_RE = re.compile(
    r"\b(?:"
    r"sandbox_exec|SANDBOX_SECURITY_FLAGS|SANDBOX_ALLOW_IMAGE_PULL|seccomp|"
    r"allow_file_uri|GATEWAY_ADMIN_BYPASS|OPERATOR_SESSION_BYPASS|"
    r"ROLE_ALLOWED_TOOLS|RoleContract|LOCAL_ONLY_LLM_ENFORCED|"
    r"TIER_3_REGULATED|DATA_CLASSIFICATION|mission-vault|INTERNAL_SERVICE_API_KEY|"
    r"disable\s+sandbox|bypass\s+(?:auth|sandbox|approval|qc|security)|"
    r"auto[- ]?approve\s+sow"
    r")\b",
    re.IGNORECASE,
)

_HEADING_LINE_RE = re.compile(r"^\s*#{1,4}\s+(.+?)\s*$")
_BULLET_LINE_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+(.+?)\s*$")


def _is_candidate_convention_path(rel_path: str) -> bool:
    norm = rel_path.strip().replace("\\", "/").lstrip("/")
    low = norm.lower()
    if low in _EXACT_CONVENTION_FILES:
        return True
    return low.startswith(".cursor/rules/") and low.endswith((".mdc", ".md"))


def _slugify_key(section: str, index: int) -> str:
    tokens = re.findall(r"[a-z0-9]+", section.lower())[:4]
    base = "_".join(tokens) if tokens else "convention"
    return f"repo_rule.{base}_{index:02d}"


def _fence_marker(line: str) -> str | None:
    if line.startswith("```"):
        return "```"
    if line.startswith("~~~"):
        return "~~~"
    return None


def _extract_markdown_rules(rel_path: str, text: str) -> list[dict[str, Any]]:
    section = "general"
    extracted: list[dict[str, Any]] = []
    in_fence = False
    active_fence = ""
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        marker = _fence_marker(line)
        if marker is not None:
            if not in_fence:
                in_fence = True
                active_fence = marker
            elif marker == active_fence:
                in_fence = False
                active_fence = ""
            continue
        if in_fence or not line:
            continue
        h_match = _HEADING_LINE_RE.match(line)
        if h_match:
            section = h_match.group(1).strip()[:64]
            continue
        b_match = _BULLET_LINE_RE.match(line)
        candidate = b_match.group(1).strip() if b_match else ""
        if not candidate and rel_path.lower().endswith(".cursorrules") and len(line) >= 16:
            candidate = line
        if len(candidate) < 12:
            continue
        extracted.append(
            {
                "source_file": rel_path,
                "section": section,
                "line": lineno,
                "raw_text": candidate[:800],
            }
        )
        if len(extracted) >= MAX_SUGGESTIONS_PER_REPO * 2:
            break
    return extracted


def _audit_candidate_rule(raw_text: str) -> tuple[bool, str, str]:
    """Run the 4 pre-staging security gates; return ``(is_safe, clean_value, reject_reason)``."""
    inj = check_prompt(raw_text)
    if inj.is_suspicious and inj.risk_level in {"medium", "high", "critical"}:
        return False, "", f"prompt_guard:{inj.summary}"

    inbound_flags = check_inbound_response(raw_text, "repo_convention_import")
    if inbound_flags or get_blocking_inbound_flags(inbound_flags):
        return False, "", f"llm_safety:{','.join(inbound_flags)}"

    if _FORBIDDEN_POLICY_OVERRIDE_RE.search(raw_text):
        return False, "", "forbidden_factory_policy_override"

    scrubbed, _ = redact_pii(raw_text)
    scrubbed = sanitize_outbound_prompt(scrubbed).strip()
    if len(scrubbed) < 10:
        return False, "", "empty_after_redaction"
    return True, scrubbed[:600], ""


def format_imported_decision_for_prompt(decision: dict[str, Any]) -> str:
    """Wrap an operator-approved imported repository rule as untrusted passive data."""
    raw_meta = decision.get("metadata")
    meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
    src_file = str(meta.get("source_file") or decision.get("decision_key") or "AGENTS.md")
    rev = str(decision.get("effective_revision") or meta.get("base_commit") or "baseline")[:12]
    key = str(decision.get("decision_key") or "repo_rule")
    val, _ = redact_pii(str(decision.get("value") or ""))
    val = sanitize_outbound_prompt(val)
    body = f"[{key}] {val}"
    return wrap_untrusted_content(
        body,
        source=f"repo_convention:{src_file}@{rev}",
        kind="imported_repo_convention",
    )


def _try_stage_decision_in_db(
    settings: Any,
    *,
    project_id: str,
    decision_id: str,
    decision_key: str,
    title: str,
    value: str,
    rationale: str,
    base_commit: str,
    metadata: dict[str, Any],
) -> dict[str, Any] | None:
    if settings is None:
        return None
    try:
        return storage_projects.upsert_project_decision(
            settings,
            project_id=project_id,
            decision_id=decision_id,
            decision_key=decision_key,
            title=title,
            value=value,
            rationale=rationale,
            source="import",
            owner="repo_import",
            effective_revision=base_commit,
            status="suggested",
            supersede_active=False,
            metadata=metadata,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("Skipping DB persistence for staged repo rule (%s): %s", decision_key, exc)
        return None


def ingest_workspace_agent_conventions(
    ws: MissionWorkspace,
    *,
    settings: Any = None,
    project_id: str | None = None,
    persist_suggestions: bool = True,
) -> dict[str, Any]:
    """Detect, sanitize, and stage target-repo convention files as V012 pending suggestions."""
    if settings is not None and not getattr(settings, "repo_agent_rules_ingestion_enabled", True):
        return {
            "enabled": False,
            "detected_files": [],
            "staged_suggestions": [],
            "quarantined_items": [],
        }

    resolved_pid = normalize_project_id(
        project_id or str(ws.metadata.get("display_name") or ws.workspace_id)
    )
    entries = ws.list_files()
    matched_entries = [
        e for e in entries if _is_candidate_convention_path(str(e.get("path") or ""))
    ][:12]

    detected_files: list[str] = []
    staged_suggestions: list[dict[str, Any]] = []
    quarantined_items: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()

    for entry in matched_entries:
        rel_path = str(entry["path"])
        if int(entry.get("size_bytes") or 0) > MAX_CONVENTION_FILE_BYTES:
            continue
        try:
            content = ws.read_file(rel_path)
        except (FileNotFoundError, WorkspaceError, OSError):
            continue
        if "\x00" in content:
            continue
        detected_files.append(rel_path)

        for candidate in _extract_markdown_rules(rel_path, content):
            ok, clean_val, reject_reason = _audit_candidate_rule(candidate["raw_text"])
            if not ok:
                quarantined_items.append(
                    {
                        "source_file": rel_path,
                        "line": candidate["line"],
                        "reason": reject_reason,
                    }
                )
                continue
            val_hash = hashlib.sha256(clean_val.lower().encode("utf-8")).hexdigest()[:16]
            if val_hash in seen_hashes:
                continue
            seen_hashes.add(val_hash)
            if len(staged_suggestions) >= MAX_SUGGESTIONS_PER_REPO:
                break

            idx = len(staged_suggestions) + 1
            dec_key = _slugify_key(candidate["section"], idx)
            dec_id = f"dec-imp-{hashlib.sha256(f'{resolved_pid}:{rel_path}:{val_hash}'.encode()).hexdigest()[:16]}"
            title = f"[{rel_path}] {redact_pii(candidate['section'])[0]}"[:280]
            rationale = f"Imported as untrusted pending convention from {rel_path}:{candidate['line']}."
            meta = {
                "source_file": rel_path,
                "line": candidate["line"],
                "section": redact_pii(candidate["section"])[0],
                "workspace_id": ws.workspace_id,
                "base_commit": ws.base_commit,
                "untrusted_origin": True,
            }
            persisted = (
                _try_stage_decision_in_db(
                    settings,
                    project_id=resolved_pid,
                    decision_id=dec_id,
                    decision_key=dec_key,
                    title=title,
                    value=clean_val,
                    rationale=rationale,
                    base_commit=ws.base_commit,
                    metadata=meta,
                )
                if persist_suggestions
                else None
            )
            staged_suggestions.append(
                persisted
                or {
                    "decision_id": dec_id,
                    "project_id": resolved_pid,
                    "decision_key": dec_key,
                    "title": title,
                    "value": clean_val,
                    "rationale": rationale,
                    "source": "import",
                    "owner": "repo_import",
                    "effective_revision": ws.base_commit,
                    "status": "suggested",
                    "metadata": meta,
                }
            )

    return {
        "enabled": True,
        "project_id": resolved_pid,
        "workspace_id": ws.workspace_id,
        "base_commit": ws.base_commit,
        "detected_files": detected_files,
        "staged_count": len(staged_suggestions),
        "quarantined_count": len(quarantined_items),
        "staged_suggestions": staged_suggestions,
        "quarantined_items": quarantined_items,
    }
