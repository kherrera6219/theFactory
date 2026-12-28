"""knowledge_lake.py — PostgreSQL-backed query layer for the Knowledge Lake.

PostgreSQL (``mission_knowledge``) is the source of truth; Qdrant and Milvus
provide optional semantic similarity search when a real embedding provider is
configured. Mission lessons are tenant/project-partitioned, PII-redacted,
prompt-injection checked, and returned inside ``<untrusted_external_content>``.
"""
from __future__ import annotations

import logging
import os
from typing import Any
from urllib.request import urlopen  # noqa: S310 — patched in tests; only http/https used

from shared_runtime.agent_auth import agent_hmac_secret, sign_agent_message
from shared_runtime.pii_guard import redact_pii
from shared_runtime.prompt_guard import check_prompt

# PostgreSQL is the source of truth for knowledge reads/writes. ``get_knowledge``,
# ``list_knowledge`` and ``upsert_knowledge`` are re-exported into this module's
# namespace so the query functions below resolve them as module globals.
from .storage import get_knowledge, list_knowledge, upsert_knowledge

_DEFAULT_LIST_KNOWLEDGE = list_knowledge

LOGGER = logging.getLogger(__name__)

# Sentinel mission_id used for global Knowledge Lake entries (shared across missions)
_KNOWLEDGE_LAKE_ID = "__knowledge_lake__"

# Maximum characters returned by get_language_context to avoid bloating prompts
_MAX_CONTEXT_CHARS = 8_000


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _lookup_bootstrap_record(settings: Any, knowledge_id: str) -> dict[str, Any] | None:
    """Query a bootstrap doc by explicit ``knowledge_id`` (avoids ``limit=100`` starvation)."""
    if list_knowledge is _DEFAULT_LIST_KNOWLEDGE:
        return get_knowledge(settings, _KNOWLEDGE_LAKE_ID, knowledge_id)
    records = list_knowledge(settings, _KNOWLEDGE_LAKE_ID, limit=100)
    for record in records:
        if isinstance(record, dict) and record.get("knowledge_id") == knowledge_id:
            return record
    return None


def is_stocked(
    *,
    settings: Any,
    mission_id: str | None = None,
    language: str | None = None,
) -> bool:
    """Return True if the Knowledge Lake has entries for the given scope.

    Reads from PostgreSQL (``mission_knowledge``).  When *language* is provided,
    checks the global lake for that language's bootstrap doc by explicit
    ``knowledge_id`` (no ``limit=100`` scan starvation).  When only
    *mission_id* is provided, checks whether the mission has any knowledge rows.
    """
    try:
        if language:
            knowledge_id = f"docs.{language.strip().lower()}.bootstrap"
            return _lookup_bootstrap_record(settings, knowledge_id) is not None
        scope_id = mission_id or _KNOWLEDGE_LAKE_ID
        records = list_knowledge(settings, scope_id, limit=1)
        return any(isinstance(r, dict) for r in records)
    except Exception as exc:
        LOGGER.warning(
            "knowledge_lake.is_stocked error for mission=%s language=%s: %s",
            mission_id,
            language,
            exc,
            exc_info=True,
        )
        return False


def reciprocal_rank_fusion(
    ranked_lists: list[list[dict[str, Any]]],
    k: int = 60,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Combine multiple ranked candidate lists using Reciprocal Rank Fusion (RRF).

    Formula for each candidate item:
        RRF_Score(d) = sum(1.0 / (k + rank_i(d)))
    where rank_i(d) is 1-based rank in candidate list i.

    Items appearing across multiple lists (e.g. both dense vector similarity
    and sparse keyword match) receive cumulative score boosts.
    """
    scores: dict[str, float] = {}
    doc_map: dict[str, dict[str, Any]] = {}

    for rlist in ranked_lists:
        if not isinstance(rlist, list):
            continue
        for rank, item in enumerate(rlist, start=1):
            if not isinstance(item, dict):
                continue
            kid = str(item.get("knowledge_id") or "")
            if not kid:
                continue
            if kid not in doc_map:
                doc_map[kid] = item
            scores[kid] = scores.get(kid, 0.0) + (1.0 / (k + rank))

    fused: list[dict[str, Any]] = []
    for kid, rrf_score in sorted(scores.items(), key=lambda kv: kv[1], reverse=True):
        candidate = dict(doc_map[kid])
        candidate["score"] = round(rrf_score, 6)
        fused.append(candidate)

    return fused[:top_k]


def search_hybrid(
    *,
    settings: Any,
    language: str,
    concept: str,
    top_k: int = 5,
    k: int = 60,
) -> list[dict[str, Any]]:
    """Reciprocal Rank Fusion (RRF) hybrid search over Knowledge Lake docs.

    Executes dense vector search (when semantic embeddings are enabled in Qdrant)
    and sparse lexical search (PostgreSQL token/keyword overlap), fusing the
    ranked lists via RRF.

    When only one modality is available or non-empty, falls back smoothly to that
    modality. When both produce hits, fuses them according to:
        RRF_Score(d) = 1/(k + rank_dense) + 1/(k + rank_sparse)
    """
    language_key = language.strip().lower()
    concept_key = concept.strip().lower()

    vector_results: list[dict[str, Any]] = []
    if _semantic_search_enabled(settings):
        vector_results = _vector_search(
            settings=settings,
            language_key=language_key,
            concept_key=concept_key,
            top_k=top_k * 2,
        )

    keyword_results = _keyword_search(
        settings=settings,
        language_key=language_key,
        concept_key=concept_key,
        top_k=top_k * 2,
    )

    if vector_results and keyword_results:
        return reciprocal_rank_fusion([vector_results, keyword_results], k=k, top_k=top_k)
    if vector_results:
        return vector_results[:top_k]
    return keyword_results[:top_k]


def query_documentation(
    *,
    settings: Any,
    language: str,
    concept: str,
    top_k: int = 5,
    hybrid: bool = False,
) -> list[dict[str, Any]]:
    """Semantic search over Knowledge Lake docs for *language* and *concept*.

    Returns a list of matching records ordered by relevance (descending).
    Each record: ``{"knowledge_id": str, "content": dict, "score": float}``.

    When *hybrid* is True, uses ``search_hybrid`` with Reciprocal Rank Fusion (RRF).
    When *hybrid* is False (default), attempts vector similarity search first and
    falls back to PostgreSQL keyword filter.
    """
    if hybrid:
        return search_hybrid(
            settings=settings,
            language=language,
            concept=concept,
            top_k=top_k,
        )

    language_key = language.strip().lower()
    concept_key = concept.strip().lower()

    # Attempt vector similarity search first, but only when a real embedding
    # provider is configured AND Qdrant is enabled — otherwise the vectors are
    # deterministic hashes and similarity is meaningless, so skip straight to
    # PostgreSQL keyword search.
    if _semantic_search_enabled(settings):
        results = _vector_search(
            settings=settings,
            language_key=language_key,
            concept_key=concept_key,
            top_k=top_k,
        )
        if results:
            return results

    # PostgreSQL keyword search over the global knowledge lake.
    return _keyword_search(
        settings=settings,
        language_key=language_key,
        concept_key=concept_key,
        top_k=top_k,
    )


def index_documentation(
    *,
    settings: Any,
    language: str,
    library: str,
    content: str,
) -> bool:
    """Upsert a documentation chunk into the Knowledge Lake.

    PostgreSQL is the source of truth, so the chunk is always written there.
    When a real embedding provider is configured AND Qdrant is enabled, the
    same chunk is also mirrored to Qdrant for semantic similarity search.

    Returns True when the PostgreSQL write succeeds, False on failure. The
    Qdrant mirror is best-effort and never fails the call.
    """
    language_key = language.strip().lower()
    library_key = library.strip().lower().replace(" ", "_")
    knowledge_id = f"docs.{language_key}.{library_key}"

    import hashlib
    from datetime import UTC, datetime

    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
    payload = {
        "language": language_key,
        "library": library_key,
        "kind": "documentation",
        "combined_text": content,
        "hash": content_hash,
    }
    created_at = datetime.now(UTC).isoformat()
    try:
        upsert_knowledge(
            settings,
            _KNOWLEDGE_LAKE_ID,
            knowledge_id,
            payload,
            created_at,
        )
        LOGGER.debug("knowledge_lake.index_documentation: upserted %s", knowledge_id)
    except Exception as exc:
        LOGGER.warning(
            "knowledge_lake.index_documentation failed for %s/%s: %s",
            language,
            library,
            exc,
            exc_info=True,
        )
        return False

    _mirror_to_qdrant(
        settings=settings,
        knowledge_id=knowledge_id,
        payload=payload,
        created_at=created_at,
    )
    _mirror_to_milvus(
        settings=settings,
        knowledge_id=knowledge_id,
        payload=payload,
        created_at=created_at,
    )
    return True


def _lesson_scope_id(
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


def _redact_lesson_details(details: Any) -> Any:
    if isinstance(details, str):
        return redact_pii(details)[0]
    if isinstance(details, dict):
        return {str(k): _redact_lesson_details(v) for k, v in details.items()}
    if isinstance(details, list):
        return [_redact_lesson_details(item) for item in details]
    return details


def index_mission_lesson(
    *,
    settings: Any,
    mission_id: str,
    category: str,
    topic: str,
    language: str,
    summary: str,
    details: dict[str, Any] | None = None,
    project_id: str | None = None,
    tenant_id: str | None = None,
) -> bool:
    """Persist a sanitized, tenant/project-partitioned mission lesson.

    Redacts PII and blocks prompt-injection payloads before persistence, and
    scopes writes to the mission's own partition (never global
    ``__knowledge_lake__``) to prevent cross-tenant leakage and poisoning.
    """
    import hashlib
    from datetime import UTC, datetime

    cat = str(category or "lesson").strip().lower().replace(" ", "_")
    lang = str(language or "general").strip().lower()
    slug = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in str(topic or mission_id))[:48].strip("_") or "item"
    knowledge_id = f"lesson.{cat}.{lang}.{mission_id[:16]}.{slug}"
    raw_text = str(summary or "").strip()
    if not raw_text:
        return False

    inj = check_prompt(raw_text)
    if inj.is_suspicious and inj.risk_level in {"high", "critical"}:
        LOGGER.warning(
            "knowledge_lake.index_mission_lesson blocked suspicious payload (%s) for %s",
            inj.summary,
            knowledge_id,
        )
        return False

    combined_text, _ = redact_pii(raw_text)
    safe_details = _redact_lesson_details(details) if isinstance(details, dict) else {}
    scope_id = _lesson_scope_id(
        mission_id=mission_id,
        project_id=project_id,
        tenant_id=tenant_id,
    )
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
        "details": safe_details,
        "hash": hashlib.sha256(combined_text.encode("utf-8")).hexdigest()[:16],
    }
    created_at = datetime.now(UTC).isoformat()
    try:
        upsert_knowledge(
            settings,
            mission_id,
            knowledge_id,
            payload,
            created_at,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "knowledge_lake.index_mission_lesson failed for %s: %s",
            knowledge_id,
            exc,
            exc_info=True,
        )
        return False

    _mirror_to_qdrant(
        settings=settings,
        knowledge_id=knowledge_id,
        payload=payload,
        created_at=created_at,
        scope_id=scope_id,
    )
    _mirror_to_milvus(
        settings=settings,
        knowledge_id=knowledge_id,
        payload=payload,
        created_at=created_at,
        scope_id=scope_id,
    )
    return True


def query_agent_context(
    *,
    settings: Any,
    language: str,
    query: str,
    categories: list[str] | None = None,
    top_k: int = 4,
    max_chars: int = 1800,
) -> str:
    """Return compact, untrusted-delimited Knowledge Lake guidance for Support Ring agents."""
    if settings is None or not str(query or "").strip():
        return ""
    try:
        hits = query_documentation(
            settings=settings,
            language=str(language or "general"),
            concept=str(query),
            top_k=max(1, min(int(top_k or 4), 10)),
            hybrid=True,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("knowledge_lake.query_agent_context error: %s", exc)
        return ""
    allowed_cats = {c.strip().lower() for c in categories} if categories else None
    lines: list[str] = []
    for item in hits:
        if not isinstance(item, dict):
            continue
        raw_content = item.get("content")
        content: dict[str, Any] = raw_content if isinstance(raw_content, dict) else {}
        if allowed_cats is not None:
            cat = str(content.get("category") or content.get("kind") or "").strip().lower()
            if cat and cat not in allowed_cats and content.get("kind") != "documentation":
                continue
        text = str(content.get("combined_text") or "").strip()
        if not text:
            continue
        kid = str(item.get("knowledge_id") or "")
        snippet = text[:420] + ("..." if len(text) > 420 else "")
        lines.append(f"- [{kid}] {snippet}")
    merged = "\n".join(lines)
    if not merged:
        return ""
    if len(merged) > max_chars:
        merged = merged[:max_chars] + "..."
    from .tools_types import wrap_untrusted_content

    return wrap_untrusted_content(
        merged,
        source=f"knowledge_lake:{str(language or 'general').strip().lower()}",
        kind="knowledge_context",
    )


def _collect_bootstrap_parts(records: list[Any], knowledge_id: str) -> list[str]:
    parts: list[str] = []
    for record in records:
        if not isinstance(record, dict) or record.get("knowledge_id") != knowledge_id:
            continue
        content = record.get("content")
        if not isinstance(content, dict):
            continue
        text = str(content.get("combined_text") or "").strip()
        if text:
            parts.append(text)
    return parts


def _append_extra_hybrid_parts(
    parts: list[str],
    *,
    settings: Any,
    language_key: str,
    knowledge_id: str,
    query: str,
) -> None:
    try:
        extra_docs = search_hybrid(
            settings=settings,
            language=language_key,
            concept=query.strip(),
            top_k=3,
        )
        for item in extra_docs:
            if item.get("knowledge_id") == knowledge_id:
                continue
            item_content = item.get("content") or {}
            if isinstance(item_content, dict):
                extra_text = str(item_content.get("combined_text") or "").strip()
                if extra_text and extra_text not in parts:
                    parts.append(extra_text)
    except Exception as exc:
        LOGGER.debug("knowledge_lake.get_language_context extra docs lookup error: %s", exc)


def get_language_context(
    *,
    settings: Any,
    language: str,
    query: str | None = None,
) -> str | None:
    """Return merged documentation text for *language* suitable for prompt injection.

    Queries the global Knowledge Lake (PostgreSQL ``mission_knowledge``) for
    bootstrap docs of the target language and returns a truncated string.
    When *query* is provided, additionally retrieves targeted documentation
    via hybrid search and appends relevant excerpts.
    Returns None when nothing is indexed or storage is unavailable.
    """
    language_key = language.strip().lower()
    knowledge_id = f"docs.{language_key}.bootstrap"

    try:
        record = _lookup_bootstrap_record(settings, knowledge_id)
    except Exception as exc:
        LOGGER.warning("knowledge_lake.get_language_context lookup error: %s", exc, exc_info=True)
        return None

    parts = _collect_bootstrap_parts([record] if record is not None else [], knowledge_id)
    if query and query.strip():
        _append_extra_hybrid_parts(
            parts,
            settings=settings,
            language_key=language_key,
            knowledge_id=knowledge_id,
            query=query,
        )

    if not parts:
        return None

    merged = "\n\n".join(parts)
    if len(merged) > _MAX_CONTEXT_CHARS:
        merged = merged[:_MAX_CONTEXT_CHARS] + "\n...[truncated]"
    return merged


# Agent identity used when the IS-Agent broadcasts on the Sigma lane. Must match
# the Protocol Bus AGENT_ID_PATTERN (^AGENT-\d{2}-[A-Z0-9-]+$) and is echoed in
# the X-Agent-Id header, which the bus requires to equal the envelope sender.
_IS_AGENT_ID = "AGENT-06-IS"


def broadcast_knowledge_ready(
    *,
    settings: Any,
    languages: list[str],
    mission_id: str,
) -> bool:
    """Publish a Protocol Sigma knowledge_ready event to the Protocol Bus.

    Sends a schema-valid ``SendMessageRequest`` whose ``payload`` conforms to the
    bus ``SigmaPayload`` model (``schema_version``/``knowledge_type``/
    ``embedding_ref``/``relevance_scope``/``content``). The IS-Agent broadcasts on
    the ``protocol:sigma:broadcast`` lane so any subscriber (e.g. the orchestrator
    Sigma consumer) can react to freshly-stocked knowledge.

    Returns True if the event was accepted (HTTP < 300).  The mission proceeds
    regardless — this is fire-and-forget telemetry.
    """
    if not languages:
        return False

    bus_url = _protocol_bus_url(settings)
    if not bus_url:
        LOGGER.debug(
            "knowledge_lake.broadcast_knowledge_ready: Protocol Bus URL not configured, skipping"
        )
        return False

    import json
    import uuid
    from datetime import UTC, datetime
    from urllib.request import Request

    ordered_languages = sorted(languages)
    sigma_payload = {
        "schema_version": "v1",
        "knowledge_type": "documentation",
        # embedding_ref is reserved for future semantic routing; today it carries
        # the global Knowledge Lake scope id so consumers can locate the source.
        "embedding_ref": _KNOWLEDGE_LAKE_ID,
        "relevance_scope": f"mission:{mission_id}",
        "content": {
            "mission_id": mission_id,
            "languages": ordered_languages,
            "knowledge_ready": True,
            "vector_store_ref": _KNOWLEDGE_LAKE_ID,
            "content_summary": (
                f"Bootstrap docs indexed for: {', '.join(ordered_languages)}"
            ),
            "indexed_at": datetime.now(UTC).isoformat(),
        },
    }
    request_body = {
        "schema_version": "v1",
        "protocol": "sigma",
        "sender": _IS_AGENT_ID,
        "recipient": "broadcast",
        "correlation_id": f"sigma-{mission_id}-{uuid.uuid4()}",
        "priority": "normal",
        "payload": sigma_payload,
    }

    try:
        body = json.dumps(request_body, separators=(",", ":")).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-API-Key": _protocol_bus_api_key(settings),
            "X-Agent-Id": _IS_AGENT_ID,
        }
        secret = agent_hmac_secret(_IS_AGENT_ID)
        if secret:
            headers["X-Agent-Signature"] = sign_agent_message(_IS_AGENT_ID, secret, sigma_payload)
        req = Request(
            f"{bus_url.rstrip('/')}/send",
            data=body,
            method="POST",
            headers=headers,
        )
        with urlopen(req, timeout=5.0) as resp:  # nosec B310
            status = resp.status
        if status < 300:
            LOGGER.info(
                "knowledge_lake: Sigma knowledge_ready published for mission %s languages=%s",
                mission_id, ordered_languages,
            )
            return True
        LOGGER.warning(
            "knowledge_lake: Sigma publish returned HTTP %s for mission %s",
            status, mission_id,
        )
        return False
    except Exception as exc:
        LOGGER.warning(
            "knowledge_lake: Sigma publish failed for mission %s: %s",
            mission_id,
            exc,
            exc_info=True,
        )
        return False


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _qdrant_enabled(settings: Any) -> bool:
    return bool(getattr(settings, "qdrant_enabled", False))


def _embedding_provider(settings: Any) -> str:
    """Return the configured embedding provider, normalized to lower-case.

    ``none`` and the legacy ``deterministic`` value both mean "no real
    embeddings" — only ``gemini`` / ``openai`` produce semantically meaningful
    vectors worth indexing in Qdrant.
    """
    provider = str(
        getattr(settings, "knowledge_embedding_provider", "none") or "none"
    ).strip().lower()
    return provider


def _embedding_key_available(settings: Any) -> bool:
    """Return True when a non-empty API key exists for the configured provider."""
    dedicated = str(getattr(settings, "knowledge_embedding_api_key", "") or "").strip()
    if dedicated:
        return True
    provider = _embedding_provider(settings)
    if provider == "gemini":
        return bool(os.getenv("GEMINI_API_KEY", "").strip())
    if provider == "openai":
        return bool(os.getenv("OPENAI_API_KEY", "").strip())
    return False


def _semantic_search_enabled(settings: Any) -> bool:
    """True when a real embedding provider, API key, and Qdrant or Milvus are available."""
    vector_backend_enabled = _qdrant_enabled(settings) or bool(
        getattr(settings, "milvus_enabled", False)
    )
    return (
        vector_backend_enabled
        and _embedding_provider(settings) in {"gemini", "openai"}
        and _embedding_key_available(settings)
    )


async def embed_text(text: str, settings: Any) -> list[float] | None:
    """Return a real embedding vector for *text*, or None when unavailable.

    Provider is selected by ``KNOWLEDGE_EMBEDDING_PROVIDER``:

    - ``gemini`` → Gemini embedding API
    - ``openai`` → OpenAI embedding API
    - ``none`` / ``deterministic`` (default) → returns None (Qdrant indexing is
      skipped and callers fall back to PostgreSQL keyword search)

    Network calls are delegated to ``knowledge_embeddings`` and run in a thread
    so this coroutine never blocks the event loop. Returns None on any failure.
    """
    provider = _embedding_provider(settings)
    if provider not in {"gemini", "openai"}:
        return None

    cleaned = str(text or "").strip()
    if not cleaned:
        return None

    vector_size = int(getattr(settings, "qdrant_vector_size", 64) or 64)
    try:
        import asyncio

        from .knowledge_embeddings import _gemini_embedding, _openai_embedding

        embed_fn = _gemini_embedding if provider == "gemini" else _openai_embedding
        vector = await asyncio.to_thread(
            embed_fn, settings, text=cleaned, dimensions=vector_size
        )
        return vector or None
    except Exception as exc:
        LOGGER.warning("knowledge_lake.embed_text (%s) failed: %s", provider, exc, exc_info=True)
        return None


def _mirror_to_qdrant(
    *,
    settings: Any,
    knowledge_id: str,
    payload: dict[str, Any],
    created_at: str,
    scope_id: str = _KNOWLEDGE_LAKE_ID,
) -> None:
    """Best-effort mirror of a knowledge chunk to Qdrant for semantic search.

    Only runs when a real embedding provider is configured and Qdrant is
    enabled. Never raises — Qdrant is a secondary index, not the source of
    truth, so a mirror failure must not fail the PostgreSQL write.
    """
    if not (_qdrant_enabled(settings) and _semantic_search_enabled(settings)):
        return
    try:
        from .qdrant_store import upsert_knowledge as qdrant_upsert

        qdrant_upsert(settings, scope_id, knowledge_id, payload, created_at)
        LOGGER.debug("knowledge_lake: mirrored %s to Qdrant (%s)", knowledge_id, scope_id)
    except Exception as exc:
        LOGGER.warning(
            "knowledge_lake: Qdrant mirror failed for %s: %s",
            knowledge_id,
            exc,
            exc_info=True,
        )


def _mirror_to_milvus(
    *,
    settings: Any,
    knowledge_id: str,
    payload: dict[str, Any],
    created_at: str,
    scope_id: str = _KNOWLEDGE_LAKE_ID,
) -> None:
    """Best-effort mirror of a knowledge chunk to Milvus for redundant vector search."""
    if not (bool(getattr(settings, "milvus_enabled", False)) and _semantic_search_enabled(settings)):
        return
    try:
        from .milvus_store import upsert_knowledge as milvus_upsert

        milvus_upsert(settings, scope_id, knowledge_id, payload, created_at)
        LOGGER.debug("knowledge_lake: mirrored %s to Milvus (%s)", knowledge_id, scope_id)
    except Exception as exc:
        LOGGER.warning(
            "knowledge_lake: Milvus mirror failed for %s: %s",
            knowledge_id,
            exc,
            exc_info=True,
        )


def _protocol_bus_url(settings: Any) -> str | None:
    """Resolve the Protocol Bus base URL.

    Prefers ``protocol_bus_url`` and falls back to the legacy ``mcp_url`` attr so
    callers and tests that still set the old name keep working.
    """
    url = str(
        getattr(settings, "protocol_bus_url", "")
        or getattr(settings, "mcp_url", "")
        or ""
    ).strip()
    return url or None


def _protocol_bus_api_key(settings: Any) -> str:
    """Resolve the Protocol Bus shared API key (``protocol_bus_api_key``).

    Falls back to the legacy ``mcp_api_key`` attr for backward compatibility.
    """
    return str(
        getattr(settings, "protocol_bus_api_key", "")
        or getattr(settings, "mcp_api_key", "")
        or ""
    )


def _milvus_vector_search(
    *,
    settings: Any,
    language_key: str,
    concept_key: str,
    top_k: int,
) -> list[dict[str, Any]]:
    """Fallback vector search over mirrored Milvus knowledge collection."""
    if not getattr(settings, "milvus_enabled", False):
        return []
    try:
        from .knowledge_embeddings import vector_for_content
        from .milvus_store import search_knowledge as milvus_search

        vec_size = int(getattr(settings, "milvus_vector_size", 0) or getattr(settings, "qdrant_vector_size", 768))
        query_vector = vector_for_content(
            settings,
            mission_id=_KNOWLEDGE_LAKE_ID,
            knowledge_id=f"query.{language_key}.{concept_key}",
            content={"combined_text": concept_key},
            vector_size=vec_size,
            task_type="RETRIEVAL_QUERY",
        )
        if not query_vector:
            return []
        rows = milvus_search(
            settings,
            query_vector,
            mission_id=_KNOWLEDGE_LAKE_ID,
            top_k=max(top_k * 2, top_k),
        )
        filtered: list[dict[str, Any]] = []
        for item in rows:
            raw_content = item.get("content")
            content: dict[str, Any] = raw_content if isinstance(raw_content, dict) else {}
            item_lang = str(content.get("language") or "").strip().lower()
            if language_key and item_lang and item_lang != language_key:
                continue
            filtered.append(
                {
                    "knowledge_id": str(item.get("knowledge_id", "")),
                    "content": content,
                    "score": float(item.get("score", 0.0)),
                    "backend": "milvus",
                }
            )
            if len(filtered) >= top_k:
                break
        return filtered
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("knowledge_lake._milvus_vector_search error: %s", exc, exc_info=True)
        return []


def _vector_search(
    *,
    settings: Any,
    language_key: str,
    concept_key: str,
    top_k: int,
) -> list[dict[str, Any]]:
    """Query Qdrant /points/search, falling back to Milvus when disabled/empty/failing."""
    if getattr(settings, "qdrant_enabled", False):
        try:
            from .knowledge_embeddings import vector_for_content
            from .qdrant_store import _request_json, ensure_collection

            ensure_collection(settings)
            query_vector = vector_for_content(
                settings,
                mission_id=_KNOWLEDGE_LAKE_ID,
                knowledge_id=f"query.{language_key}.{concept_key}",
                content={"combined_text": concept_key},
                vector_size=settings.qdrant_vector_size,
                task_type="RETRIEVAL_QUERY",
            )
            if not query_vector:
                return []
            response = _request_json(
                settings,
                "POST",
                f"/collections/{settings.qdrant_collection}/points/search",
                payload={
                    "vector": query_vector,
                    "limit": top_k,
                    "with_payload": True,
                    "filter": {
                        "must": [
                            {"key": "mission_id", "match": {"value": _KNOWLEDGE_LAKE_ID}},
                            {"key": "content.language", "match": {"value": language_key}},
                        ]
                    },
                },
            )
            results = response.get("result", [])
            if isinstance(results, list) and results:
                output: list[dict[str, Any]] = []
                for hit in results:
                    if not isinstance(hit, dict):
                        continue
                    payload = hit.get("payload") or {}
                    content = payload.get("content") or {}
                    if isinstance(content, str):
                        import json as _json
                        try:
                            content = _json.loads(content)
                        except Exception:
                            content = {}
                    output.append({
                        "knowledge_id": str(payload.get("knowledge_id", "")),
                        "content": content,
                        "score": float(hit.get("score", 0.0)),
                    })
                if output:
                    return output
        except Exception as exc:
            LOGGER.warning(
                "knowledge_lake._vector_search Qdrant error: %s", exc, exc_info=True
            )

    return _milvus_vector_search(
        settings=settings,
        language_key=language_key,
        concept_key=concept_key,
        top_k=top_k,
    )


def _keyword_search(
    *,
    settings: Any,
    language_key: str,
    concept_key: str,
    top_k: int,
) -> list[dict[str, Any]]:
    """Scroll-based keyword overlap fallback when vector search yields nothing."""
    try:
        scan_limit = max(200, int(os.getenv("KNOWLEDGE_LAKE_KEYWORD_SCAN_LIMIT", "2000") or 2000))
        records = list_knowledge(settings, _KNOWLEDGE_LAKE_ID, limit=scan_limit)
    except Exception as exc:
        LOGGER.debug("knowledge_lake._keyword_search list error: %s", exc)
        return []

    import re as _re
    _tok = _re.compile(r"\w+")

    scored: list[tuple[float, dict[str, Any]]] = []
    concept_tokens = set(_tok.findall(concept_key.lower()))

    for record in records:
        if not isinstance(record, dict):
            continue
        content = record.get("content") or {}
        if not isinstance(content, dict):
            continue
        if str(content.get("language") or "").lower() != language_key:
            continue

        combined_text = str(content.get("combined_text") or "").lower()
        knowledge_id = str(record.get("knowledge_id") or "").lower()
        text_tokens = set(_tok.findall(combined_text))
        overlap = len(concept_tokens & text_tokens)
        id_overlap = len(concept_tokens & set(_tok.findall(knowledge_id)))
        exact_bonus = 0.0
        if concept_key.lower().strip() and (
            concept_key.lower().strip() in combined_text
            or concept_key.lower().strip() in knowledge_id
        ):
            exact_bonus = 3.0
        score = (overlap + id_overlap * 2 + exact_bonus) / max(len(concept_tokens), 1)

        if score > 0:
            scored.append((score, {
                "knowledge_id": record.get("knowledge_id", ""),
                "content": content,
                "score": round(score, 4),
            }))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored[:top_k]]
