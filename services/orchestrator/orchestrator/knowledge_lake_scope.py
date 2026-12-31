"""Tenant/project partition scoping and authorized search helpers for Knowledge Lake."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Callable
from typing import Any

from shared_runtime.pii_guard import redact_pii
from shared_runtime.prompt_guard import check_prompt

LOGGER = logging.getLogger(__name__)
_WORD_TOK_RE = re.compile(r"\w+")

# Sentinel mission_id used for global Knowledge Lake entries (shared across missions).
KNOWLEDGE_LAKE_ID = "__knowledge_lake__"


def optional_scope_kwargs(
    *,
    mission_id: str | None = None,
    project_id: str | None = None,
    tenant_id: str | None = None,
    scope_id: str | None = None,
) -> dict[str, Any]:
    """Return scope keyword dict when any scoping argument is provided."""
    if not (mission_id or project_id or tenant_id or scope_id):
        return {}
    return {
        "mission_id": mission_id,
        "project_id": project_id,
        "tenant_id": tenant_id,
        "scope_id": scope_id,
    }


def lesson_scope_id(
    *,
    mission_id: str,
    project_id: str | None = None,
    tenant_id: str | None = None,
) -> str:
    """Partition mission lessons by tenant/project — never global ``__knowledge_lake__``."""
    clean_tenant = str(tenant_id or "").strip()
    clean_project = str(project_id or "").strip()
    if clean_tenant and clean_project:
        return f"tenant:{clean_tenant}:project:{clean_project}"
    if clean_tenant:
        return f"tenant:{clean_tenant}:mission:{mission_id}"
    if clean_project:
        return f"project:{clean_project}"
    return f"mission:{mission_id}"


def authorized_vector_scopes(
    *,
    mission_id: str | None = None,
    project_id: str | None = None,
    tenant_id: str | None = None,
    scope_id: str | None = None,
) -> list[str]:
    """Return global ``__knowledge_lake__`` plus strictly authorized tenant/project scopes."""
    scopes: list[str] = [KNOWLEDGE_LAKE_ID]
    clean_scope = str(scope_id or "").strip()
    clean_tenant = str(tenant_id or "").strip()
    clean_project = str(project_id or "").strip()
    clean_mission = str(mission_id or "").strip()
    if clean_scope and clean_scope != KNOWLEDGE_LAKE_ID:
        if clean_tenant and not clean_scope.startswith(f"tenant:{clean_tenant}:"):
            return scopes
        scopes.append(clean_scope)
    if clean_project or clean_tenant or clean_mission:
        if clean_project:
            scopes.append(
                lesson_scope_id(
                    mission_id=clean_mission or "unknown",
                    project_id=clean_project,
                    tenant_id=clean_tenant or None,
                )
            )
        if clean_mission:
            scopes.append(
                lesson_scope_id(
                    mission_id=clean_mission,
                    project_id=None,
                    tenant_id=clean_tenant or None,
                )
            )
    return list(dict.fromkeys(scopes))


def is_record_authorized(
    record: dict[str, Any],
    *,
    mission_id: str | None = None,
    project_id: str | None = None,
    tenant_id: str | None = None,
    scope_id: str | None = None,
) -> bool:
    """Enforce strict tenant/project isolation on non-global mission lesson hits."""
    raw_content = record.get("content")
    content = raw_content if isinstance(raw_content, dict) else {}
    rec_partition = str(record.get("mission_id") or "").strip()
    kind = str(content.get("kind") or "").strip().lower()
    if rec_partition == KNOWLEDGE_LAKE_ID or kind == "documentation":
        return True
    # Untyped legacy records with no lesson/tenant/scope markers stay readable only if global.
    rec_tenant = str(content.get("tenant_id") or "").strip()
    rec_scope = str(content.get("scope_id") or "").strip()
    rec_pid = str(content.get("project_id") or "").strip()
    rec_mid = str(content.get("mission_id") or rec_partition).strip()
    clean_tenant = str(tenant_id or "").strip()
    clean_project = str(project_id or "").strip()
    clean_mission = str(mission_id or "").strip()
    if not rec_partition and not rec_tenant and not rec_scope and not rec_pid and not rec_mid:
        return True
    # Strict tenant boundary: never cross tenants or expose tenant-owned lessons to untennanted reads.
    if rec_tenant != clean_tenant:
        return False
    allowed_scopes = set(
        authorized_vector_scopes(
            mission_id=mission_id,
            project_id=project_id,
            tenant_id=tenant_id,
            scope_id=scope_id,
        )
    )
    allowed_scopes.discard(KNOWLEDGE_LAKE_ID)
    if not allowed_scopes:
        return False
    if rec_scope and rec_scope in allowed_scopes:
        return True
    if rec_partition and rec_partition in allowed_scopes:
        return True
    if clean_mission and rec_mid == clean_mission:
        return True
    return bool(clean_project and rec_pid == clean_project)


def append_authorized_batch(
    records: list[dict[str, Any]],
    seen_keys: set[tuple[str, str]],
    batch: Any,
    default_partition: str,
    scope_kwargs: dict[str, Any],
) -> None:
    """Append deduplicated, tenant-authorized records from *batch* into *records*."""
    if not isinstance(batch, list):
        return
    for rec in batch:
        if not isinstance(rec, dict):
            continue
        part = str(rec.get("mission_id") or default_partition).strip()
        kid = str(rec.get("knowledge_id") or "").strip()
        key = (part, kid)
        if kid and key in seen_keys:
            continue
        enriched = rec if rec.get("mission_id") else {**rec, "mission_id": part}
        if not is_record_authorized(enriched, **scope_kwargs):
            continue
        if kid:
            seen_keys.add(key)
        records.append(enriched)


def resolve_project_mission_ids(
    storage_mod: Any,
    settings: Any,
    project_id: str,
    tenant_id: str | None,
) -> list[str]:
    """Return up to 20 recent mission IDs belonging to *project_id*/*tenant_id*."""
    try:
        summaries = storage_mod.list_missions_summary(
            settings,
            project_id=project_id,
            tenant_id=str(tenant_id or "").strip() or None,
            limit=20,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("knowledge_lake project mission lookup skipped: %s", exc)
        return []
    mids: list[str] = []
    for m_row in summaries:
        mid = (
            str(m_row.get("mission_id") or "").strip()
            if isinstance(m_row, dict)
            else str(getattr(m_row, "mission_id", None) or "").strip()
        )
        if mid and mid != KNOWLEDGE_LAKE_ID:
            mids.append(mid)
    return mids


def collect_keyword_records(
    *,
    settings: Any,
    scan_limit: int,
    list_knowledge_fn: Callable[..., list[dict[str, Any]]],
    default_list_knowledge: Callable[..., list[dict[str, Any]]],
    storage_mod: Any,
    mission_id: str | None = None,
    project_id: str | None = None,
    tenant_id: str | None = None,
    scope_id: str | None = None,
) -> list[dict[str, Any]]:
    """Collect global lake rows plus authorized tenant/project/mission lesson rows."""
    scope_kwargs = optional_scope_kwargs(
        mission_id=mission_id, project_id=project_id, tenant_id=tenant_id, scope_id=scope_id
    )
    records: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    append_authorized_batch(
        records,
        seen_keys,
        list_knowledge_fn(settings, KNOWLEDGE_LAKE_ID, limit=scan_limit),
        KNOWLEDGE_LAKE_ID,
        scope_kwargs,
    )

    lesson_partitions: list[str] = []
    clean_mid = str(mission_id or "").strip()
    if clean_mid and clean_mid != KNOWLEDGE_LAKE_ID:
        lesson_partitions.append(clean_mid)
    clean_pid = str(project_id or "").strip()
    if clean_pid and list_knowledge_fn is default_list_knowledge:
        lesson_partitions.extend(resolve_project_mission_ids(storage_mod, settings, clean_pid, tenant_id))

    for part_id in dict.fromkeys(lesson_partitions):
        try:
            append_authorized_batch(
                records,
                seen_keys,
                list_knowledge_fn(settings, part_id, limit=min(scan_limit, 200)),
                part_id,
                scope_kwargs,
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("knowledge_lake lesson scan skipped for %s: %s", part_id, exc)
    return records


def merge_milvus_scope_hits(
    settings: Any,
    milvus_search: Callable[..., list[dict[str, Any]]],
    query_vector: list[float],
    scopes: list[str],
    top_k: int,
    scope_kwargs: dict[str, Any],
) -> list[dict[str, Any]]:
    """Query Milvus across authorized *scopes*, deduplicate, filter, and sort by score."""
    rows: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    for target_scope in scopes:
        for item in milvus_search(settings, query_vector, mission_id=target_scope, top_k=max(top_k * 2, top_k)):
            if not isinstance(item, dict):
                continue
            rec_key = (str(item.get("mission_id") or target_scope), str(item.get("knowledge_id") or ""))
            if rec_key in seen_keys:
                continue
            enriched = item if item.get("mission_id") else {**item, "mission_id": target_scope}
            if not is_record_authorized(enriched, **scope_kwargs):
                continue
            seen_keys.add(rec_key)
            rows.append(enriched)
    rows.sort(key=lambda r: float(r.get("score") or 0.0), reverse=True)
    return rows


def parse_qdrant_hits(results: Any, scope_kwargs: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse Qdrant hit payloads and drop unauthorized cross-tenant mission lessons."""
    if not isinstance(results, list) or not results:
        return []
    output: list[dict[str, Any]] = []
    for hit in results:
        if not isinstance(hit, dict):
            continue
        payload = hit.get("payload") or {}
        content = payload.get("content") or {}
        if isinstance(content, str):
            try:
                content = json.loads(content)
            except Exception:  # noqa: BLE001
                content = {}
        rec = {
            "mission_id": str(payload.get("mission_id", "")),
            "knowledge_id": str(payload.get("knowledge_id", "")),
            "content": content,
        }
        if not is_record_authorized(rec, **scope_kwargs):
            continue
        output.append(
            {
                "knowledge_id": rec["knowledge_id"],
                "content": content,
                "score": float(hit.get("score", 0.0)),
            }
        )
    return output


def redact_lesson_details(details: Any) -> Any:
    """Recursively redact PII in nested mission-lesson detail dicts/lists/strings."""
    if isinstance(details, str):
        return redact_pii(details)[0]
    if isinstance(details, dict):
        return {str(k): redact_lesson_details(v) for k, v in details.items()}
    if isinstance(details, list):
        return [redact_lesson_details(item) for item in details]
    return details


def build_lesson_record(
    *,
    mission_id: str,
    category: str,
    topic: str,
    language: str,
    summary: str,
    details: dict[str, Any] | None = None,
    project_id: str | None = None,
    tenant_id: str | None = None,
) -> tuple[str, str, dict[str, Any]] | None:
    """Validate, redact, and package a scoped mission lesson; returns None if blocked/empty."""
    cat = str(category or "lesson").strip().lower().replace(" ", "_")
    lang = str(language or "general").strip().lower()
    slug = (
        "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in str(topic or mission_id))[:48].strip("_")
        or "item"
    )
    knowledge_id = f"lesson.{cat}.{lang}.{mission_id[:16]}.{slug}"
    raw_text = str(summary or "").strip()
    if not raw_text:
        return None
    inj = check_prompt(raw_text)
    if inj.is_suspicious and inj.risk_level in {"high", "critical"}:
        LOGGER.warning(
            "knowledge_lake.index_mission_lesson blocked suspicious payload (%s) for %s",
            inj.summary,
            knowledge_id,
        )
        return None
    combined_text, _ = redact_pii(raw_text)
    scope_id = lesson_scope_id(mission_id=mission_id, project_id=project_id, tenant_id=tenant_id)
    payload: dict[str, Any] = {
        "language": lang,
        "category": cat,
        "kind": "mission_lesson",
        "mission_id": mission_id,
        "project_id": str(project_id or mission_id),
        "tenant_id": str(tenant_id or ""),
        "scope_id": scope_id,
        "topic": slug,
        "combined_text": combined_text[:4000],
        "details": redact_lesson_details(details) if isinstance(details, dict) else {},
        "hash": hashlib.sha256(combined_text.encode("utf-8")).hexdigest()[:16],
    }
    return knowledge_id, scope_id, payload


def score_keyword_records(
    records: list[dict[str, Any]],
    *,
    language_key: str,
    concept_key: str,
    top_k: int,
) -> list[dict[str, Any]]:
    """Score and rank records matching *language_key* by token/symbol overlap."""
    scored: list[tuple[float, dict[str, Any]]] = []
    concept_lower = concept_key.lower().strip()
    concept_tokens = set(_WORD_TOK_RE.findall(concept_lower))
    denom = max(len(concept_tokens), 1)
    for record in records:
        if not isinstance(record, dict):
            continue
        content = record.get("content") or {}
        if not isinstance(content, dict) or str(content.get("language") or "").lower() != language_key:
            continue
        combined_text = str(content.get("combined_text") or "").lower()
        knowledge_id = str(record.get("knowledge_id") or "").lower()
        overlap = len(concept_tokens & set(_WORD_TOK_RE.findall(combined_text)))
        id_overlap = len(concept_tokens & set(_WORD_TOK_RE.findall(knowledge_id)))
        exact_bonus = 3.0 if concept_lower and (concept_lower in combined_text or concept_lower in knowledge_id) else 0.0
        score = (overlap + id_overlap * 2 + exact_bonus) / denom
        if score > 0:
            scored.append((score, {"knowledge_id": record.get("knowledge_id", ""), "content": content, "score": round(score, 4)}))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored[:top_k]]
