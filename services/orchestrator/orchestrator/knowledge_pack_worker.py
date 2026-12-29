"""Durable mirror worker, embedding reuse cache, and hybrid scoped pack retrieval.

Implements Build Step 4 of ``knowledge/INGESTION_DESIGN.md`` (``KL-09``, ``KL-14``, ``KL-20``):
- ``EmbeddingReuseCache`` caches vectors by ``(scope, owner, normalized_sha256, provider, model)``
  so Qdrant + Milvus writes and retries reuse the approved embedding with zero extra spend.
- ``process_pending_jobs`` drains queued / retryable failed jobs from PostgreSQL, rechecking
  revocation before every write and transitioning exhausted jobs to ``dead_letter``.
- ``ScopedResultCache`` caches ONLY result IDs keyed by ``(auth_epoch, snapshot_id, scope,
  owner, agent_id, query, language, index_profile)`` and rechecks authorization on every hit.
- ``hybrid_query_packs`` combines PostgreSQL lexical search with Qdrant (primary) or
  Milvus (fallback when Qdrant is unavailable) via Reciprocal Rank Fusion without ever
  widening scope or returning revoked content.
"""

from __future__ import annotations

import logging
import time  # noqa: F401 - re-exported for clock monkeypatching in tests
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from .knowledge_lake import reciprocal_rank_fusion
from .knowledge_pack_caches import EmbeddingReuseCache, ScopedResultCache
from .knowledge_pack_service import KnowledgePackService, KnowledgePackStore

LOGGER = logging.getLogger(__name__)


def _default_embed_sync(
    text: str,
    settings: Any,
    *,
    doc: dict[str, Any] | None = None,
    task_type: str = "RETRIEVAL_DOCUMENT",
) -> list[float] | None:
    if settings is None:
        return None
    from .knowledge_embeddings import vector_for_content

    qdrant_dim = int(getattr(settings, "qdrant_vector_size", 256) or 256)
    milvus_dim = int(getattr(settings, "milvus_vector_size", 64) or 64)
    target_dim = max(qdrant_dim, milvus_dim, 64)
    mission_key = f"pack:{doc['pack_key']}" if doc and doc.get("pack_key") else "pack:default"
    knowledge_key = str((doc or {}).get("doc_version_id") or "query")
    content = {"combined_text": str(text or "")}
    return vector_for_content(
        settings,
        mission_id=mission_key,
        knowledge_id=knowledge_key,
        content=content,
        vector_size=target_dim,
        task_type=task_type,
    )


def _embedding_profile(settings: Any) -> tuple[str, str]:
    if settings is None:
        return "none", "default"
    provider = str(getattr(settings, "knowledge_embedding_provider", "none") or "none").strip().lower()
    model = str(getattr(settings, "knowledge_embedding_model", "") or "default").strip()
    return provider, model


def _semantic_provider_enabled(settings: Any) -> bool:
    if settings is None:
        return False
    provider, _ = _embedding_profile(settings)
    return provider in {"gemini", "openai"}


def _build_pack_vector_payload(
    doc: dict[str, Any],
    *,
    text: str,
    chunk: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "language": doc.get("language", "general"),
        "library": doc.get("library", ""),
        "kind": "knowledge_pack",
        "scope": doc.get("scope", "organization"),
        "owner": doc.get("owner", "default"),
        "pack_key": doc["pack_key"],
        "logical_doc_id": doc["logical_doc_id"],
        "doc_version_id": doc["doc_version_id"],
        "revision_id": doc.get("revision_id") or "",
        "normalized_sha256": doc["normalized_sha256"],
        "title": doc.get("title", ""),
        "source": doc.get("source", ""),
        "url": doc.get("url", ""),
        "agents": doc.get("agents", []),
        "deliverable": doc.get("deliverable", ""),
        "summary": doc.get("summary", ""),
        "combined_text": text,
    }
    if chunk is not None:
        payload["chunk_id"] = str(chunk.get("chunk_id") or "")
        payload["section_path"] = str(chunk.get("section_path") or "")
        payload["chunk_seq"] = int(chunk.get("seq") or 0)
    return payload


def _default_qdrant_upsert(
    settings: Any,
    doc: dict[str, Any],
    vector: list[float],
    *,
    chunk: dict[str, Any] | None = None,
) -> bool:
    if settings is None:
        return False
    from . import qdrant_store

    mission_id = f"pack:{doc['pack_key']}"
    knowledge_id = str(chunk["chunk_id"]) if chunk and chunk.get("chunk_id") else doc["doc_version_id"]
    text = str(chunk.get("chunk_text") or "") if chunk is not None else str(doc.get("full_text") or "")
    payload = _build_pack_vector_payload(doc, text=text, chunk=chunk)
    qdrant_store.upsert_knowledge(
        settings,
        mission_id,
        knowledge_id,
        payload,
        datetime.now(UTC).isoformat(),
        vector=vector,
    )
    return bool(qdrant_store.point_exists(settings, mission_id, knowledge_id))


def _default_milvus_upsert(
    settings: Any,
    doc: dict[str, Any],
    vector: list[float],
    *,
    chunk: dict[str, Any] | None = None,
) -> bool:
    if settings is None:
        return False
    from . import milvus_store

    mission_id = f"pack:{doc['pack_key']}"
    knowledge_id = str(chunk["chunk_id"]) if chunk and chunk.get("chunk_id") else doc["doc_version_id"]
    text = str(chunk.get("chunk_text") or "") if chunk is not None else str(doc.get("full_text") or "")
    payload = _build_pack_vector_payload(doc, text=text, chunk=chunk)
    milvus_store.upsert_knowledge(
        settings,
        mission_id,
        knowledge_id,
        payload,
        datetime.now(UTC).isoformat(),
        vector=vector,
    )
    return bool(milvus_store.point_exists(settings, mission_id, knowledge_id))


def _map_vector_hits(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        raw_content = rec.get("content")
        content: dict[str, Any] = raw_content if isinstance(raw_content, dict) else {}
        if content.get("kind") != "knowledge_pack":
            continue
        hits.append(
            {
                "doc_version_id": content.get("doc_version_id") or rec.get("knowledge_id"),
                "logical_doc_id": content.get("logical_doc_id"),
                "score": float(rec.get("score") or 0.0),
            }
        )
    return hits


def _build_default_qdrant_search(
    settings: Any,
) -> Callable[[str, str, str, int], list[dict[str, Any]]] | None:
    if not _semantic_provider_enabled(settings) or not getattr(settings, "qdrant_enabled", False):
        return None
    from . import qdrant_store

    def _search(query: str, scope: str, owner: str, top_k: int) -> list[dict[str, Any]]:
        vec = _default_embed_sync(query, settings, task_type="RETRIEVAL_QUERY")
        if not vec:
            return []
        records = qdrant_store.search_knowledge(
            settings,
            vec,
            scope=scope,
            owner=owner,
            kind="knowledge_pack",
            top_k=top_k,
        )
        return _map_vector_hits(records)

    return _search


def _build_default_milvus_search(
    settings: Any,
) -> Callable[[str, str, str, int], list[dict[str, Any]]] | None:
    if not _semantic_provider_enabled(settings) or not getattr(settings, "milvus_enabled", False):
        return None
    from . import milvus_store

    def _search(query: str, scope: str, owner: str, top_k: int) -> list[dict[str, Any]]:
        vec = _default_embed_sync(query, settings, task_type="RETRIEVAL_QUERY")
        if not vec:
            return []
        records = milvus_store.search_knowledge(
            settings,
            vec,
            scope=scope,
            owner=owner,
            kind="knowledge_pack",
            top_k=top_k,
        )
        return _map_vector_hits(records)

    return _search


def _default_neo4j_upsert(settings: Any, doc: dict[str, Any]) -> bool:
    if settings is None:
        return False
    from . import neo4j_store

    neo4j_store.upsert_knowledge(
        settings,
        f"pack:{doc['pack_key']}",
        doc["doc_version_id"],
        {
            "pack_key": doc["pack_key"],
            "logical_doc_id": doc["logical_doc_id"],
            "language": doc.get("language", "general"),
            "normalized_sha256": doc["normalized_sha256"],
            "title": doc.get("title", ""),
        },
        datetime.now(UTC).isoformat(),
    )
    return True


def _default_sigma_notify(settings: Any, job: dict[str, Any]) -> bool:
    if settings is None:
        return False
    from .knowledge_lake import broadcast_knowledge_ready

    return bool(
        broadcast_knowledge_ready(
            settings=settings,
            languages=["general"],
            mission_id=f"pack-rev:{job['revision_id']}",
        )
    )


def _collect_pending_jobs(
    store: KnowledgePackStore,
    *,
    worker_id: str,
    revision_id: str | None,
    limit: int,
    max_retries: int,
    lease_seconds: int,
) -> list[dict[str, Any]]:
    claim_fn = getattr(store, "claim_pending_jobs", None)
    if callable(claim_fn):
        return list(
            claim_fn(
                worker_id=worker_id,
                revision_id=revision_id,
                limit=max(1, int(limit)),
                max_retries=max_retries,
                lease_seconds=lease_seconds,
            )
        )
    pending = list(store.list_jobs(revision_id=revision_id, state="queued"))
    failed_retryable = [
        job
        for job in store.list_jobs(revision_id=revision_id, state="failed")
        if int(job.get("retry_count") or 0) < max_retries
    ]
    return (pending + failed_retryable)[: max(1, int(limit))]


def _execute_simple_mirror_job(
    store: KnowledgePackStore,
    job: dict[str, Any],
    *,
    fn: Callable[[], bool],
    verified_digest: str | None,
    max_retries: int,
    stats: dict[str, int],
) -> None:
    try:
        if fn():
            if verified_digest is not None:
                store.update_job_state(str(job["job_id"]), state="verified", verified_digest=verified_digest)
            else:
                store.update_job_state(str(job["job_id"]), state="verified")
            stats["verified"] += 1
        else:
            stats["skipped"] += 1
            _record_job_failure(
                store,
                job,
                RuntimeError("mirror_write_skipped"),
                max_retries=max_retries,
                stats=stats,
            )
    except Exception as exc:  # noqa: BLE001
        _record_job_failure(store, job, exc, max_retries=max_retries, stats=stats)


def _mirror_chunks_to_vector_store(
    chunks: list[dict[str, Any]],
    doc: dict[str, Any],
    target: str,
    *,
    settings: Any,
    cache: EmbeddingReuseCache,
    provider: str,
    model: str,
    stats: dict[str, int],
) -> tuple[bool, str | None]:
    last_cache_key: str | None = None
    upsert_fn = _default_qdrant_upsert if target == "qdrant" else _default_milvus_upsert
    for chunk in chunks:
        chunk_text = str(chunk.get("chunk_text") or "").strip()
        if not chunk_text:
            continue
        digest = str(chunk.get("text_digest") or doc["normalized_sha256"])
        ckey = cache.key_for(
            scope=str(doc["scope"]),
            owner=str(doc["owner"]),
            normalized_sha256=digest,
            provider=provider,
            model=model,
        )
        last_cache_key = cache.format_key(ckey)
        vec = cache.get(ckey)
        if vec is not None:
            stats["embedding_cache_hits"] += 1
        else:
            vec = _default_embed_sync(chunk_text, settings, doc=doc)
            if vec is None:
                return False, last_cache_key
            stats["embedding_calls"] += 1
            cache.put(ckey, vec)
        if not upsert_fn(settings, doc, vec, chunk=chunk):
            return False, last_cache_key
    return True, last_cache_key


def _run_chunk_mirror_job(
    store: KnowledgePackStore,
    job: dict[str, Any],
    doc: dict[str, Any],
    target: str,
    chunks: list[dict[str, Any]],
    *,
    settings: Any,
    cache: EmbeddingReuseCache,
    provider: str,
    model: str,
    max_retries: int,
    stats: dict[str, int],
) -> None:
    try:
        ok, ckey_str = _mirror_chunks_to_vector_store(
            chunks, doc, target, settings=settings, cache=cache,
            provider=provider, model=model, stats=stats,
        )
    except Exception as exc:  # noqa: BLE001
        _record_job_failure(store, job, exc, max_retries=max_retries, stats=stats)
        return
    if ok:
        store.update_job_state(
            str(job["job_id"]),
            state="verified",
            verified_digest=str(doc["normalized_sha256"]),
            embedding_cache_key=ckey_str,
        )
        stats["verified"] += 1
        return
    stats["skipped"] += 1
    _record_job_failure(
        store, job, RuntimeError("chunk_mirror_skipped"),
        max_retries=max_retries, stats=stats, embedding_cache_key=ckey_str,
    )


def _resolve_doc_vector_for_mirror(
    store: KnowledgePackStore,
    job: dict[str, Any],
    doc: dict[str, Any],
    cache_key: tuple[str, str, str, str, str],
    *,
    settings: Any,
    cache: EmbeddingReuseCache,
    embed_fn: Callable[[str], list[float] | None] | None,
    max_retries: int,
    stats: dict[str, int],
) -> list[float] | None:
    vector = cache.get(cache_key)
    if vector is not None:
        stats["embedding_cache_hits"] += 1
        return vector
    try:
        vector = (
            embed_fn(str(doc["full_text"]))
            if embed_fn is not None
            else _default_embed_sync(str(doc["full_text"]), settings, doc=doc)
        )
        if embed_fn is not None or vector is not None:
            stats["embedding_calls"] += 1
    except Exception as exc:  # noqa: BLE001
        _record_job_failure(store, job, exc, max_retries=max_retries, stats=stats)
        return None
    if vector is None:
        stats["skipped"] += 1
        _record_job_failure(
            store, job, RuntimeError("embedding_unavailable"),
            max_retries=max_retries, stats=stats, embedding_cache_key=cache.format_key(cache_key),
        )
        return None
    cache.put(cache_key, vector)
    return vector


def _execute_vector_mirror_job(
    store: KnowledgePackStore,
    job: dict[str, Any],
    doc: dict[str, Any],
    target: str,
    *,
    settings: Any,
    cache: EmbeddingReuseCache,
    provider: str,
    model: str,
    embed_fn: Callable[[str], list[float] | None] | None,
    qdrant_upsert: Callable[[dict[str, Any], list[float]], bool] | None,
    milvus_upsert: Callable[[dict[str, Any], list[float]], bool] | None,
    max_retries: int,
    stats: dict[str, int],
) -> None:
    if (
        embed_fn is None
        and qdrant_upsert is None
        and milvus_upsert is None
        and callable(getattr(store, "list_document_chunks", None))
    ):
        chunks = store.list_document_chunks(str(doc["doc_version_id"]))  # type: ignore[attr-defined]
        if chunks:
            _run_chunk_mirror_job(
                store, job, doc, target, chunks,
                settings=settings, cache=cache, provider=provider,
                model=model, max_retries=max_retries, stats=stats,
            )
            return

    cache_key = cache.key_for(
        scope=str(doc["scope"]),
        owner=str(doc["owner"]),
        normalized_sha256=str(doc["normalized_sha256"]),
        provider=provider,
        model=model,
    )
    vector = _resolve_doc_vector_for_mirror(
        store, job, doc, cache_key,
        settings=settings, cache=cache, embed_fn=embed_fn,
        max_retries=max_retries, stats=stats,
    )
    if vector is None:
        return

    try:
        if target == "qdrant":
            ok = qdrant_upsert(doc, vector) if qdrant_upsert is not None else _default_qdrant_upsert(settings, doc, vector)
        else:
            ok = milvus_upsert(doc, vector) if milvus_upsert is not None else _default_milvus_upsert(settings, doc, vector)
        if ok:
            store.update_job_state(
                str(job["job_id"]),
                state="verified",
                verified_digest=str(doc["normalized_sha256"]),
                embedding_cache_key=cache.format_key(cache_key),
            )
            stats["verified"] += 1
            return
        stats["skipped"] += 1
        _record_job_failure(
            store, job, RuntimeError("mirror_write_skipped"),
            max_retries=max_retries, stats=stats, embedding_cache_key=cache.format_key(cache_key),
        )
    except Exception as exc:  # noqa: BLE001
        _record_job_failure(store, job, exc, max_retries=max_retries, stats=stats, embedding_cache_key=cache.format_key(cache_key))


def _is_disabled_mirror_target(
    target: str, settings: Any, qdrant_fn: Any, milvus_fn: Any, neo4j_fn: Any
) -> bool:
    if settings is None:
        return False
    checks = {"milvus": (milvus_fn, "milvus_enabled"), "neo4j": (neo4j_fn, "neo4j_enabled"), "qdrant": (qdrant_fn, "qdrant_enabled")}
    entry = checks.get(target)
    return bool(entry is not None and entry[0] is None and not getattr(settings, entry[1], True))


def _dispatch_doc_mirror_job(
    store: KnowledgePackStore,
    job: dict[str, Any],
    target: str,
    *,
    settings: Any,
    cache: EmbeddingReuseCache,
    provider: str,
    model: str,
    embed_fn: Any,
    qdrant_upsert: Any,
    milvus_upsert: Any,
    neo4j_upsert: Any,
    max_retries: int,
    stats: dict[str, int],
) -> None:
    job_id, doc_vid = str(job["job_id"]), job.get("doc_version_id")
    if not doc_vid:
        store.update_job_state(job_id, state="disabled", error_class="missing_doc_version")
        stats["skipped"] += 1
        return
    doc = store.get_document_version(str(doc_vid))
    if not doc or doc.get("revoked"):
        store.update_job_state(job_id, state="disabled", error_class="revoked_or_missing")
        stats["skipped"] += 1
        return
    if target == "neo4j":
        def _run_neo4j(d: dict[str, Any] = doc) -> bool:
            return bool(neo4j_upsert(d)) if neo4j_upsert is not None else _default_neo4j_upsert(settings, d)

        _execute_simple_mirror_job(
            store, job, fn=_run_neo4j, verified_digest=str(doc["normalized_sha256"]), max_retries=max_retries, stats=stats,
        )
    elif target in {"qdrant", "milvus"}:
        _execute_vector_mirror_job(
            store, job, doc, target, settings=settings, cache=cache, provider=provider, model=model,
            embed_fn=embed_fn, qdrant_upsert=qdrant_upsert, milvus_upsert=milvus_upsert, max_retries=max_retries, stats=stats,
        )
    else:
        stats["skipped"] += 1


def process_pending_jobs(
    store: KnowledgePackStore,
    *,
    settings: Any = None,
    embed_fn: Callable[[str], list[float] | None] | None = None,
    qdrant_upsert: Callable[[dict[str, Any], list[float]], bool] | None = None,
    milvus_upsert: Callable[[dict[str, Any], list[float]], bool] | None = None,
    neo4j_upsert: Callable[[dict[str, Any]], bool] | None = None,
    sigma_notify: Callable[[dict[str, Any]], bool] | None = None,
    embedding_cache: EmbeddingReuseCache | None = None,
    revision_id: str | None = None,
    limit: int = 50,
    max_retries: int = 5,
    worker_id: str = "orchestrator-worker",
    lease_seconds: int = 120,
) -> dict[str, int]:
    """Drain queued and retryable failed Knowledge Lake mirror jobs."""
    cache = embedding_cache if embedding_cache is not None else EmbeddingReuseCache()
    provider, model = _embedding_profile(settings)
    if embed_fn is not None and provider == "none":
        provider = "custom"
    candidates = _collect_pending_jobs(
        store, worker_id=worker_id, revision_id=revision_id, limit=limit, max_retries=max_retries, lease_seconds=lease_seconds
    )
    stats = {
        "processed": 0,
        "verified": 0,
        "failed": 0,
        "dead_letter": 0,
        "skipped": 0,
        "embedding_calls": 0,
        "embedding_cache_hits": 0,
    }
    for job in candidates:
        target = str(job.get("target_store") or "")
        if _is_disabled_mirror_target(target, settings, qdrant_upsert, milvus_upsert, neo4j_upsert):
            stats["skipped"] += 1
            continue
        stats["processed"] += 1
        if target == "sigma":
            def _run_sigma(j: dict[str, Any] = job) -> bool:
                return bool(sigma_notify(j)) if sigma_notify is not None else _default_sigma_notify(settings, j)

            _execute_simple_mirror_job(
                store, job, fn=_run_sigma, verified_digest=None, max_retries=max_retries, stats=stats,
            )
            continue
        _dispatch_doc_mirror_job(
            store, job, target, settings=settings, cache=cache, provider=provider, model=model,
            embed_fn=embed_fn, qdrant_upsert=qdrant_upsert, milvus_upsert=milvus_upsert,
            neo4j_upsert=neo4j_upsert, max_retries=max_retries, stats=stats,
        )
    return stats


def _record_job_failure(
    store: KnowledgePackStore,
    job: dict[str, Any],
    exc: Exception,
    *,
    max_retries: int,
    stats: dict[str, int],
    embedding_cache_key: str | None = None,
) -> None:
    next_retries = int(job.get("retry_count") or 0) + 1
    new_state = "dead_letter" if next_retries >= max_retries else "failed"
    LOGGER.warning(
        "knowledge_pack_worker job %s (%s) %s attempt=%d: %s",
        job["job_id"],
        job.get("target_store"),
        new_state,
        next_retries,
        type(exc).__name__,
    )
    store.update_job_state(
        str(job["job_id"]),
        state=new_state,
        error_class=type(exc).__name__,
        embedding_cache_key=embedding_cache_key,
        increment_retry=True,
    )
    if new_state == "dead_letter":
        stats["dead_letter"] += 1
    else:
        stats["failed"] += 1


def _scope_auth_epoch(store: KnowledgePackStore, docs: list[dict[str, Any]]) -> int:
    epoch = 0
    seen: set[str] = set()
    for doc in docs:
        pkey = str(doc.get("pack_key") or "")
        if not pkey or pkey in seen:
            continue
        seen.add(pkey)
        pack = store.get_pack(pkey)
        if pack:
            epoch = max(epoch, int(pack.get("auth_epoch") or 1))
    return epoch


def _run_semantic_pack_search(
    *,
    query: str,
    scope: str,
    owner: str,
    top_k: int,
    qdrant_search: Callable[[str, str, str, int], list[dict[str, Any]]] | None,
    milvus_search: Callable[[str, str, str, int], list[dict[str, Any]]] | None,
    qdrant_available: bool,
    milvus_available: bool,
    eligible_by_vid: dict[str, dict[str, Any]],
    eligible_by_id: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], str]:
    fetch_k = max(top_k * 2, 10)
    if qdrant_available and qdrant_search is not None:
        try:
            hits = _filter_semantic_to_eligible(qdrant_search(query, scope, owner, fetch_k), eligible_by_vid, eligible_by_id)
            if hits:
                return hits, "hybrid_qdrant"
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Qdrant pack search failed; attempting Milvus fallback: %s", exc)
    if milvus_available and milvus_search is not None:
        try:
            hits = _filter_semantic_to_eligible(milvus_search(query, scope, owner, fetch_k), eligible_by_vid, eligible_by_id)
            if hits:
                return hits, "hybrid_milvus_fallback"
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Milvus pack search fallback failed: %s", exc)
    return [], "postgres_lexical"


def _fuse_hybrid_hits(
    semantic_hits: list[dict[str, Any]],
    lex_hits: list[dict[str, Any]],
    top_k: int,
) -> list[dict[str, Any]]:
    if semantic_hits and lex_hits:
        lex_rrf = [{**h, "knowledge_id": h["id"]} for h in lex_hits]
        sem_rrf = [{**h, "knowledge_id": h["id"]} for h in semantic_hits]
        fused = reciprocal_rank_fusion([sem_rrf, lex_rrf], k=60, top_k=top_k)
        return [{k: v for k, v in item.items() if k != "knowledge_id"} for item in fused]
    return (semantic_hits or lex_hits)[:top_k]


def _rehydrate_cached_docs(
    cached_ids: list[str],
    eligible_by_id: dict[str, dict[str, Any]],
    top_k: int,
) -> list[dict[str, Any]]:
    return [
        {
            "id": d["logical_doc_id"],
            "doc_version_id": d["doc_version_id"],
            "pack_key": d["pack_key"],
            "revision_id": d.get("revision_id"),
            "language": d.get("language", "general"),
            "title": d.get("title", ""),
            "summary": d.get("summary", ""),
            "deliverable": d.get("deliverable", ""),
            "source": d.get("source", ""),
            "url": d.get("url", ""),
            "agents": d.get("agents", []),
            "full_text": d.get("full_text", ""),
        }
        for cid in cached_ids
        if (d := eligible_by_id.get(cid)) is not None and not d.get("revoked")
    ][:top_k]


def _resolve_scope_auth_epoch(
    store: KnowledgePackStore,
    *,
    scope: str,
    owner: str,
    eligible_docs: list[dict[str, Any]] | None = None,
) -> int:
    epoch_fn = getattr(store, "get_scope_auth_epoch", None)
    if callable(epoch_fn):
        return int(epoch_fn(scope=scope, owner=owner) or 0)
    if eligible_docs is not None:
        return _scope_auth_epoch(store, eligible_docs)
    return 0


def _try_rehydrate_cache_hit(
    service: KnowledgePackService,
    *,
    cached_ids: list[str],
    scope: str,
    owner: str,
    snapshot_id: str | None,
    top_k: int,
) -> tuple[list[dict[str, Any]], int]:
    fetch_by_ids = getattr(service.store, "get_documents_by_logical_ids", None)
    if callable(fetch_by_ids):
        docs = fetch_by_ids(
            scope=scope,
            owner=owner,
            logical_ids=cached_ids,
            snapshot_id=snapshot_id,
        )
        by_id = {str(d["logical_doc_id"]): d for d in docs}
        return _rehydrate_cached_docs(cached_ids, by_id, top_k), len(docs)
    eligible_docs = service.store.list_eligible_documents(
        scope=scope, owner=owner, snapshot_id=snapshot_id
    )
    by_id = {str(d["logical_doc_id"]): d for d in eligible_docs}
    return _rehydrate_cached_docs(cached_ids, by_id, top_k), len(eligible_docs)


def hybrid_query_packs(
    service: KnowledgePackService,
    *,
    query: str,
    scope: str = "organization",
    owner: str = "default",
    language: str = "general",
    agent_id: str | None = None,
    top_k: int = 5,
    snapshot_id: str | None = None,
    qdrant_search: Callable[[str, str, str, int], list[dict[str, Any]]] | None = None,
    milvus_search: Callable[[str, str, str, int], list[dict[str, Any]]] | None = None,
    qdrant_available: bool = True,
    milvus_available: bool = True,
    result_cache: ScopedResultCache | None = None,
    authorize_fn: Callable[[str, str], bool] | None = None,
) -> dict[str, Any]:
    """Hybrid lexical + Qdrant/Milvus-fallback retrieval with strict scope & epoch checks."""
    if authorize_fn is not None and not authorize_fn(scope, owner):
        return {
            "query": query,
            "scope": scope,
            "owner": owner,
            "language": language,
            "snapshot_id": snapshot_id,
            "eligible_doc_count": 0,
            "backend_used": "denied",
            "cache_hit": False,
            "results": [],
        }

    # Check ScopedResultCache BEFORE loading the full PostgreSQL corpus.
    cache_key: tuple[Any, ...] | None = None
    current_epoch = _resolve_scope_auth_epoch(service.store, scope=scope, owner=owner)
    if result_cache is not None:
        cache_key = result_cache.build_key(
            auth_epoch=current_epoch, snapshot_id=snapshot_id, scope=scope, owner=owner,
            agent_id=agent_id, query=query, language=language,
        )
        cached_ids = result_cache.get(cache_key, current_auth_epoch=current_epoch)
        if cached_ids is not None:
            rehydrated, eligible_count = _try_rehydrate_cache_hit(
                service,
                cached_ids=cached_ids,
                scope=scope,
                owner=owner,
                snapshot_id=snapshot_id,
                top_k=top_k,
            )
            return {
                "query": query, "scope": scope, "owner": owner, "language": language,
                "snapshot_id": snapshot_id, "eligible_doc_count": eligible_count,
                "backend_used": "cache", "cache_hit": True,
                "results": rehydrated,
            }

    eligible_docs = service.store.list_eligible_documents(scope=scope, owner=owner, snapshot_id=snapshot_id)
    eligible_by_id = {str(d["logical_doc_id"]): d for d in eligible_docs}
    eligible_by_vid = {str(d["doc_version_id"]): d for d in eligible_docs}
    if current_epoch == 0:
        current_epoch = _scope_auth_epoch(service.store, eligible_docs)
        if result_cache is not None:
            cache_key = result_cache.build_key(
                auth_epoch=current_epoch, snapshot_id=snapshot_id, scope=scope, owner=owner,
                agent_id=agent_id, query=query, language=language,
            )

    lex_resp = service.query(
        query, scope=scope, owner=owner, language=language,
        agent_id=agent_id, top_k=max(top_k * 2, 10), snapshot_id=snapshot_id,
    )
    semantic_hits, backend_used = _run_semantic_pack_search(
        query=query, scope=scope, owner=owner, top_k=top_k,
        qdrant_search=qdrant_search, milvus_search=milvus_search,
        qdrant_available=qdrant_available, milvus_available=milvus_available,
        eligible_by_vid=eligible_by_vid, eligible_by_id=eligible_by_id,
    )
    final = _fuse_hybrid_hits(semantic_hits, lex_resp.get("results") or [], top_k)

    if result_cache is not None and cache_key is not None:
        result_cache.put(
            cache_key,
            auth_epoch=current_epoch,
            doc_ids=[str(item["id"]) for item in final if item.get("id")],
        )

    return {
        "query": query, "scope": scope, "owner": owner, "language": language,
        "snapshot_id": snapshot_id, "eligible_doc_count": len(eligible_docs),
        "backend_used": backend_used, "cache_hit": False, "results": final,
    }


def _filter_semantic_to_eligible(
    raw_hits: list[dict[str, Any]],
    eligible_by_vid: dict[str, dict[str, Any]],
    eligible_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    filtered: list[dict[str, Any]] = []
    seen: set[str] = set()
    for hit in raw_hits or []:
        if not isinstance(hit, dict):
            continue
        vid = str(hit.get("doc_version_id") or "")
        lid = str(hit.get("id") or hit.get("logical_doc_id") or "")
        doc = eligible_by_vid.get(vid) or eligible_by_id.get(lid)
        if not doc or doc.get("revoked"):
            continue
        doc_id = str(doc["logical_doc_id"])
        if doc_id in seen:
            continue
        seen.add(doc_id)
        filtered.append(
            {
                "id": doc_id,
                "doc_version_id": doc["doc_version_id"],
                "pack_key": doc["pack_key"],
                "revision_id": doc.get("revision_id"),
                "score": float(hit.get("score") or 0.0),
                "language": doc.get("language", "general"),
                "title": doc.get("title", ""),
                "summary": doc.get("summary", ""),
                "deliverable": doc.get("deliverable", ""),
                "source": doc.get("source", ""),
                "url": doc.get("url", ""),
                "agents": doc.get("agents", []),
                "full_text": doc.get("full_text", ""),
            }
        )
    return filtered


__all__ = [
    "EmbeddingReuseCache",
    "ScopedResultCache",
    "_build_default_milvus_search",
    "_build_default_qdrant_search",
    "hybrid_query_packs",
    "process_pending_jobs",
]
