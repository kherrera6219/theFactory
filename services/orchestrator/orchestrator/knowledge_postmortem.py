"""AGENT-06-IS post-mortem repair & CTO review distillation into V015 draft Knowledge Packs.

Clusters recurring tenant/project-scoped mission lessons and synthesizes offline-validated
custom packs under ``KNOWLEDGE_PACKS_EXTRA_DIR`` (never touching builtin ``knowledge/packs/``),
staging them via ``KnowledgePackService.stage(scope="project")`` so the V015
``stage -> approve -> publish -> rollback`` governance pipeline stays 100% intact.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from shared_runtime.pii_guard import redact_pii
from shared_runtime.prompt_guard import check_prompt

from . import storage
from .knowledge_pack_importer import preview_pack, resolve_agent_id
from .knowledge_pack_service import KnowledgePackService, PackValidationError, make_pack_key
from .llm_safety import check_outbound_prompt, sanitize_outbound_prompt
from .mission_flow import SPECIALIST_BY_LANGUAGE
from .project_identity import normalize_project_id
from .workspace import resolve_workspace_root

LOGGER = logging.getLogger(__name__)

_ELIGIBLE_LESSON_CATEGORIES: frozenset[str] = frozenset(
    {
        "rqca_verified_repair",
        "qc_repair_lesson",
        "cto_review_pattern",
        "requirement_validation",
        "security_repair",
    }
)
_SAFE_SLUG_RE = re.compile(r"[^a-z0-9-]+")


def resolve_project_pack_owner(project_id: str, tenant_id: str = "") -> str:
    """Build the tenant-ABAC-compliant V015 owner key for a project-scoped pack."""
    raw_pid = str(project_id or "").strip()
    clean_tid = str(tenant_id or "").strip()
    if ":" in raw_pid:
        prefix, rest = raw_pid.split(":", 1)
        if not clean_tid:
            clean_tid = prefix.strip()
            raw_pid = rest
        elif prefix.strip() == clean_tid:
            raw_pid = rest
    clean_pid = normalize_project_id(raw_pid)
    return f"{clean_tid}:{clean_pid}" if clean_tid else clean_pid


def resolve_custom_packs_dir(settings: Any = None) -> Path:
    """Resolve the writable custom Knowledge Packs root outside builtin ``knowledge/packs``."""
    configured = str(
        getattr(settings, "knowledge_packs_extra_dir", "")
        or os.getenv("KNOWLEDGE_PACKS_EXTRA_DIR", "")
    ).strip()
    if configured:
        out = Path(configured).resolve()
        out.mkdir(parents=True, exist_ok=True)
        return out
    try:
        ws_root = resolve_workspace_root(settings)
        if ws_root.is_dir():
            out = (ws_root / "_custom_knowledge_packs").resolve()
            out.mkdir(parents=True, exist_ok=True)
            return out
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("Fallback custom packs dir to tempdir: %s", exc)
    out = (Path(tempfile.gettempdir()) / "thefactory-custom-knowledge-packs").resolve()
    out.mkdir(parents=True, exist_ok=True)
    return out


def _project_pack_id(project_id: str, tenant_id: str = "") -> str:
    slug = _SAFE_SLUG_RE.sub("-", normalize_project_id(project_id).lower()).strip("-")[:48] or "default"
    clean_tid = str(tenant_id or "").strip()
    if clean_tid:
        owner = resolve_project_pack_owner(project_id, clean_tid)
        digest = hashlib.sha256(owner.encode("utf-8")).hexdigest()[:10]
        tenant_slug = _SAFE_SLUG_RE.sub("-", clean_tid.lower()).strip("-")[:16] or "tenant"
        return f"house-{tenant_slug}-{slug[:28]}-{digest}-playbooks"
    return f"house-{slug}-playbooks"


def _normalize_fingerprint(category: str, language: str, topic: str, summary: str) -> str:
    tokens = re.findall(r"[a-z0-9_]{3,}", f"{topic} {summary}".lower())
    filtered = [t for t in tokens if not t.startswith("mission") and not t.isdigit()][:10]
    seed = f"{category}|{language}|{' '.join(filtered) or topic}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def _agents_for_language(language: str, category: str) -> list[str]:
    nums = ["06", "10", "41", "50"]
    if "security" in category:
        nums.append("05")
    spec_id = SPECIALIST_BY_LANGUAGE.get(language.lower(), "")
    match = re.match(r"^AGENT-(\d+)-", spec_id)
    if match:
        nums.insert(0, match.group(1).zfill(2))
    valid: list[str] = []
    for num in nums:
        if resolve_agent_id(num) and num not in valid:
            valid.append(num)
    return valid or ["06", "10"]


def _sanitize_playbook_field(text: str) -> str:
    inj = check_prompt(text)
    if inj.is_suspicious and inj.risk_level in {"high", "critical"}:
        raise PackValidationError(f"Post-mortem lesson rejected by prompt_guard ({inj.summary})")
    redacted, _ = redact_pii(text)
    cleaned = sanitize_outbound_prompt(redacted)
    if check_outbound_prompt(cleaned, "postmortem_playbook_synthesis"):
        raise PackValidationError("Post-mortem lesson failed outbound secret scan")
    return cleaned.strip()


def cluster_project_lessons(
    lesson_records: list[dict[str, Any]],
    *,
    project_id: str,
    tenant_id: str = "",
    min_recurrence: int = 2,
) -> list[dict[str, Any]]:
    """Cluster sanitized project-scoped mission lessons into recurring playbook candidates."""
    clean_pid = normalize_project_id(project_id)
    clean_tid = str(tenant_id or "").strip()
    buckets: dict[str, dict[str, Any]] = {}

    for rec in lesson_records:
        content = rec.get("content") if isinstance(rec.get("content"), dict) else rec
        if not isinstance(content, dict) or content.get("kind") != "mission_lesson":
            continue
        rec_pid = normalize_project_id(str(content.get("project_id") or ""))
        rec_tid = str(content.get("tenant_id") or "").strip()
        if rec_pid != clean_pid or (clean_tid and rec_tid != clean_tid):
            continue
        cat = str(content.get("category") or "").strip().lower()
        if cat not in _ELIGIBLE_LESSON_CATEGORIES:
            continue
        lang = str(content.get("language") or "general").strip().lower()
        topic = str(content.get("topic") or "pattern").strip()
        summary = str(content.get("combined_text") or "").strip()
        if not summary:
            continue
        fp = _normalize_fingerprint(cat, lang, topic, summary)
        mission_id = str(content.get("mission_id") or "unknown")
        bucket = buckets.setdefault(
            fp,
            {
                "candidate_id": f"pmc-{fp}",
                "project_id": clean_pid,
                "tenant_id": clean_tid,
                "category": cat,
                "language": lang,
                "topic": topic,
                "summaries": [],
                "mission_ids": set(),
                "details_samples": [],
            },
        )
        bucket["mission_ids"].add(mission_id)
        if summary not in bucket["summaries"]:
            bucket["summaries"].append(summary)
        if isinstance(content.get("details"), dict) and len(bucket["details_samples"]) < 3:
            bucket["details_samples"].append(content["details"])

    candidates: list[dict[str, Any]] = []
    for _fp, bucket in sorted(buckets.items()):
        missions = sorted(bucket["mission_ids"])
        threshold = 1 if bucket["category"] == "cto_review_pattern" else max(1, min_recurrence)
        if len(missions) < threshold:
            continue
        lead_summary, _ = redact_pii(bucket["summaries"][0])
        lead_summary = sanitize_outbound_prompt(lead_summary)
        candidates.append(
            {
                "candidate_id": bucket["candidate_id"],
                "project_id": clean_pid,
                "owner": resolve_project_pack_owner(clean_pid, clean_tid),
                "pack_id": _project_pack_id(clean_pid, clean_tid),
                "category": bucket["category"],
                "language": bucket["language"],
                "topic": bucket["topic"],
                "recurrence_count": len(missions),
                "mission_ids": missions,
                "title": f"Prevent recurring {bucket['language']} {bucket['topic'].replace('_', ' ')} defects"[:140],
                "summary": lead_summary[:360],
                "agents": _agents_for_language(bucket["language"], bucket["category"]),
                "details_samples": bucket["details_samples"],
            }
        )
    candidates.sort(key=lambda c: (-int(c["recurrence_count"]), str(c["candidate_id"])))
    return candidates


def _extract_mission_summary_fields(m_row: Any) -> tuple[str, str]:
    """Extract ``(mission_id, project_id)`` from a ``MissionRecord`` or dict stub."""
    if isinstance(m_row, dict):
        raw_meta = m_row.get("metadata")
        meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
        row_pid = str(m_row.get("project_id") or meta.get("project_id") or "").strip()
        mid = str(m_row.get("mission_id") or "").strip()
        return mid, row_pid
    raw_meta = getattr(m_row, "metadata", None)
    meta = raw_meta if isinstance(raw_meta, dict) else {}
    row_pid = str(getattr(m_row, "project_id", None) or meta.get("project_id") or "").strip()
    mid = str(getattr(m_row, "mission_id", None) or "").strip()
    return mid, row_pid


def _fetch_lessons_for_missions(settings: Any, mission_ids: list[str]) -> list[dict[str, Any]]:
    """Batch-fetch mission lessons in one PG query when unpatched, else via ``list_knowledge``."""
    if not mission_ids:
        return []
    from . import storage_core, storage_logicnodes  # noqa: PLC0415

    if (
        storage.list_knowledge is storage_logicnodes.list_knowledge
        and getattr(storage_core, "_pool", None) is not None
    ):
        batch_limit = min(len(mission_ids) * 50, 2500)
        try:
            with storage_core.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT mission_id, knowledge_id, content_json, created_at
                        FROM mission_knowledge
                        WHERE mission_id = ANY(%s)
                        ORDER BY created_at DESC
                        LIMIT %s
                        """,
                        (mission_ids, batch_limit),
                    )
                    rows = cur.fetchall()
            return [
                {
                    "mission_id": row[0],
                    "knowledge_id": row[1],
                    "content": storage_core._json_to_dict(row[2]),
                    "created_at": storage_core._to_iso(row[3]),
                }
                for row in rows
            ]
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Batch lesson fetch fell back to per-mission reads: %s", exc)

    lesson_rows: list[dict[str, Any]] = []
    for mid in mission_ids:
        try:
            lesson_rows.extend(storage.list_knowledge(settings, mid, limit=50))
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Skipping lesson fetch for mission %s: %s", mid, exc)
    return lesson_rows


def discover_postmortem_candidates(
    settings: Any,
    *,
    project_id: str,
    tenant_id: str = "",
    min_recurrence: int = 2,
    mission_limit: int = 50,
) -> list[dict[str, Any]]:
    """Load project-scoped mission lessons from PostgreSQL and return recurring candidates."""
    if settings is not None and not getattr(settings, "postmortem_playbook_drafts_enabled", True):
        return []
    clean_pid = normalize_project_id(project_id)
    clean_tid = str(tenant_id or "").strip()
    summary_limit = max(50, min(int(mission_limit) * 2, 200))
    try:
        summaries = storage.list_missions_summary(
            settings,
            project_id=clean_pid,
            tenant_id=clean_tid or None,
            limit=summary_limit,
        )
    except TypeError:
        try:
            summaries = storage.list_missions_summary(settings, limit=200)
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("discover_postmortem_candidates mission scan skipped: %s", exc)
            return []
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("discover_postmortem_candidates mission scan skipped: %s", exc)
        return []

    matched_mids: list[str] = []
    for m_row in summaries:
        mid, row_pid = _extract_mission_summary_fields(m_row)
        if row_pid and normalize_project_id(row_pid) == clean_pid and mid:
            matched_mids.append(mid)
        if len(matched_mids) >= mission_limit:
            break

    lesson_rows = _fetch_lessons_for_missions(settings, matched_mids)
    return cluster_project_lessons(
        lesson_rows,
        project_id=clean_pid,
        tenant_id=clean_tid,
        min_recurrence=min_recurrence,
    )


def _render_playbook_markdown(entry_id: str, candidate: dict[str, Any]) -> str:
    title = _sanitize_playbook_field(str(candidate.get("title") or entry_id))
    summary = _sanitize_playbook_field(str(candidate.get("summary") or ""))
    lang = _sanitize_playbook_field(str(candidate.get("language") or "general"))
    topic = _sanitize_playbook_field(str(candidate.get("topic") or "repair"))
    agents = ", ".join(str(a) for a in (candidate.get("agents") or ["06", "10"]))
    missions = ", ".join(str(m) for m in (candidate.get("mission_ids") or [])[:8]) or "project-history"
    today = datetime.now(UTC).date().isoformat()

    return (
        f"# {entry_id} · {title}\n\n"
        f"**Suggested agent IDs**  {agents}  \n"
        f"**Deliverable**  Verified {lang} implementation and regression test\n\n"
        "## Quick guidance\n\n"
        f"{summary}\n\n"
        "## How to apply it\n\n"
        f"1. Before committing `{lang}` slices touching `{topic}`, run `sandbox.diagnostics` to catch "
        "interface, import, or compiler regressions immediately.\n"
        "2. Keep shared contract signatures consistent across modules and verify edge-case error paths.\n"
        "3. Add a targeted regression assertion covering this failure class so RQCA gates lock it permanently.\n\n"
        "## Worked example\n\n"
        f"Across {int(candidate.get('recurrence_count') or 1)} mission(s) ({missions}), `{topic}` required "
        f"post-build repair in `{lang}`. Applying the contract check during initial slice authoring "
        "eliminates the repair cycle.\n\n"
        "## Acceptance check\n\n"
        "`sandbox.diagnostics` and `sandbox.run_tests` exit 0 on the first RQCA pass with zero recurring "
        f"`{topic}` repair iterations.\n\n"
        "## Provenance\n\n"
        f"Distilled by `AGENT-06-IS` on {today} from verified project mission lessons ({missions}).\n"
    )


def _contain_under_root(root: Path, child_name: str) -> Path:
    """Resolve *child_name* under *root* and fail closed on path traversal."""
    root_real = os.path.realpath(str(root))
    cand_real = os.path.realpath(os.path.join(root_real, child_name))
    if not cand_real.startswith(root_real + os.sep):
        raise PackValidationError("Invalid project pack directory")
    return Path(cand_real)


def _write_validated_pack(
    pack_dir: Path, files: dict[str, str], *, base_generation: int
) -> dict[str, Any]:
    """Validate the updated pack in a temporary copy, then write *files* to *pack_dir*.

    A draft that fails validation must not damage the pack already on disk.
    """
    with tempfile.TemporaryDirectory(prefix="hgr-pack-") as tmp:
        candidate_dir = Path(tmp) / pack_dir.name
        if pack_dir.is_dir():
            shutil.copytree(pack_dir, candidate_dir)
        else:
            candidate_dir.mkdir()
        for name, text in files.items():
            (candidate_dir / name).write_text(text, encoding="utf-8")
        preview = preview_pack(candidate_dir, base_generation=base_generation)
    if not preview.get("valid"):
        raise PackValidationError(
            "Synthesized post-mortem pack failed offline validation",
            errors=preview.get("validation_errors") or [],
        )
    pack_dir.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        _contain_under_root(pack_dir, name).write_text(text, encoding="utf-8")
    return preview


def synthesize_and_stage_postmortem_pack(
    *,
    service: KnowledgePackService,
    candidate: dict[str, Any],
    project_id: str,
    tenant_id: str = "",
    operator_id: str = "operator",
    idempotency_key: str = "",
    settings: Any = None,
) -> dict[str, Any]:
    """Write/update a schema-valid custom project pack and stage it in V015 (`state='staged'`)."""
    if settings is not None and not getattr(settings, "postmortem_playbook_drafts_enabled", True):
        raise PackValidationError("Post-mortem playbook drafts are disabled by feature flag")

    clean_pid = normalize_project_id(project_id)
    owner = resolve_project_pack_owner(clean_pid, tenant_id)
    pack_id = _project_pack_id(clean_pid, tenant_id)
    custom_root = resolve_custom_packs_dir(settings)
    if custom_root not in service.extra_catalog_dirs:
        service.extra_catalog_dirs = (*service.extra_catalog_dirs, custom_root)

    pack_dir = _contain_under_root(custom_root, pack_id)

    pack_key = make_pack_key("project", owner, pack_id)
    existing_pack = service.store.get_pack(pack_key)
    expected_gen = int(existing_pack["generation"]) if existing_pack else 0

    manifest_path = _contain_under_root(pack_dir, "manifest.json")
    existing_entries: list[dict[str, Any]] = []
    if manifest_path.is_file():
        try:
            old_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(old_manifest.get("entries"), list):
                existing_entries = [e for e in old_manifest["entries"] if isinstance(e, dict)]
        except (OSError, json.JSONDecodeError):
            existing_entries = []

    cand_id = re.sub(r"[^A-Za-z0-9_-]", "", str(candidate.get("candidate_id") or "pmc"))[:80]
    # Hashed from the whole ID: the last characters alone are not unique between candidates.
    entry_id = f"PM-{hashlib.sha256(cand_id.encode()).hexdigest()[:8].upper()}"
    md_filename = f"{entry_id}-{_SAFE_SLUG_RE.sub('-', str(candidate.get('topic') or 'rule').lower()).strip('-')[:32] or 'rule'}.md"
    md_body = _render_playbook_markdown(entry_id, candidate)

    new_entry = {
        "id": entry_id,
        "file": md_filename,
        "agents": _agents_for_language(
            str(candidate.get("language") or "general"),
            str(candidate.get("category") or "rqca_verified_repair"),
        ),
        "source": "theFactory Post-Mortem • AGENT-06-IS",
        "url": f"https://thefactory.local/projects/{clean_pid}/postmortem/{cand_id}",
        "library": f"house_{_SAFE_SLUG_RE.sub('_', str(candidate.get('language') or 'general').lower())}",
        "summary": _sanitize_playbook_field(str(candidate.get("summary") or candidate.get("title") or entry_id))[:360],
        "deliverable": f"Verified {str(candidate.get('language') or 'general')} regression guard",
    }

    merged_by_id = {str(e.get("id")): e for e in existing_entries if e.get("id")}
    merged_by_id[entry_id] = new_entry
    today_date = datetime.now(UTC).date()
    review_due = (today_date + timedelta(days=90)).isoformat()
    next_patch = expected_gen + len(merged_by_id)
    manifest_obj = {
        "version": f"1.0.{next_patch}",
        "reviewed": today_date.isoformat(),
        "review_due": review_due,
        "curator": "AGENT-06-IS",
        "status": "draft_for_review",
        "entries": [merged_by_id[k] for k in sorted(merged_by_id)],
    }
    preview = _write_validated_pack(
        pack_dir,
        {md_filename: md_body, "manifest.json": json.dumps(manifest_obj, indent=2)},
        base_generation=expected_gen,
    )
    idem = idempotency_key.strip() or f"pm-stage-{pack_key}-{preview['candidate_digest'][:16]}"
    staged = service.stage(
        pack_id,
        scope="project",
        owner=owner,
        operator_id=operator_id,
        idempotency_key=idem,
        expected_digest=str(preview["candidate_digest"]),
        expected_generation=expected_gen,
    )
    return {
        "pack_id": pack_id,
        "pack_key": pack_key,
        "scope": "project",
        "owner": owner,
        "entry_id": entry_id,
        "candidate_digest": preview["candidate_digest"],
        "expected_generation": expected_gen,
        "staged_import": staged,
    }
