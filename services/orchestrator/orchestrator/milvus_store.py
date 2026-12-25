from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from .knowledge_embeddings import _fit_dimensions, payload_embedding_metadata, vector_for_content
from .settings import Settings

LOGGER = logging.getLogger(__name__)

try:
    from pymilvus import MilvusClient
except Exception:  # pragma: no cover - exercised in environments without pymilvus installed.
    MilvusClient = None

_COLLECTION_CACHE: set[str] = set()
_CLIENT_CACHE: dict[str, Any] = {}


def _cache_key(settings: Settings) -> str:
    return (
        f"{settings.milvus_uri.rstrip('/')}:"
        f"{settings.milvus_collection}:"
        f"{settings.milvus_vector_size}"
    )


def _client(settings: Settings) -> Any:
    if MilvusClient is None:
        raise RuntimeError("pymilvus dependency is not installed")

    cache_key = _cache_key(settings)
    client = _CLIENT_CACHE.get(cache_key)
    if client is not None:
        return client

    kwargs: dict[str, Any] = {"uri": settings.milvus_uri}
    if settings.milvus_token:
        kwargs["token"] = settings.milvus_token
    if settings.milvus_timeout_seconds > 0:
        kwargs["timeout"] = settings.milvus_timeout_seconds
    client = MilvusClient(**kwargs)
    _CLIENT_CACHE[cache_key] = client
    return client


def _vector_for_content(
    settings: Settings,
    mission_id: str,
    knowledge_id: str,
    content: dict[str, Any],
) -> list[float]:
    return vector_for_content(
        settings,
        mission_id=mission_id,
        knowledge_id=knowledge_id,
        content=content,
        vector_size=settings.milvus_vector_size,
    )


def _point_id(mission_id: str, knowledge_id: str) -> int:
    digest = hashlib.sha256(f"{mission_id}:{knowledge_id}".encode("utf-8")).digest()
    # Milvus default ID schema is signed INT64; mask to 63 bits [0, 2^63 - 1].
    return int.from_bytes(digest[:8], byteorder="big", signed=False) & ((1 << 63) - 1)


def _escape_filter_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _payload_to_record(payload: dict[str, Any]) -> dict[str, Any]:
    content = payload.get("content")
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
            content_dict = parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            content_dict = {}
    elif isinstance(content, dict):
        content_dict = content
    else:
        content_dict = {}

    return {
        "mission_id": str(payload.get("mission_id", "")),
        "knowledge_id": str(payload.get("knowledge_id", "")),
        "content": content_dict,
        "created_at": str(payload.get("created_at", "")),
    }


def _rpc_timeout(settings: Settings) -> float | None:
    timeout = float(getattr(settings, "milvus_timeout_seconds", 0.0) or 0.0)
    return timeout if timeout > 0 else None


def ensure_collection(settings: Settings) -> None:
    if not settings.milvus_enabled:
        return

    cache_key = _cache_key(settings)
    if cache_key in _COLLECTION_CACHE:
        return

    client = _client(settings)
    timeout = _rpc_timeout(settings)
    has_kwargs: dict[str, Any] = {"collection_name": settings.milvus_collection}
    if timeout is not None:
        has_kwargs["timeout"] = timeout
    if not client.has_collection(**has_kwargs):
        create_kwargs: dict[str, Any] = {
            "collection_name": settings.milvus_collection,
            "dimension": settings.milvus_vector_size,
            "metric_type": "COSINE",
            "consistency_level": "Strong",
        }
        if timeout is not None:
            create_kwargs["timeout"] = timeout
        client.create_collection(**create_kwargs)
    _COLLECTION_CACHE.add(cache_key)


def milvus_ready(settings: Settings) -> bool:
    if not settings.milvus_enabled:
        return False
    cache_key = _cache_key(settings)
    was_cached = cache_key in _COLLECTION_CACHE
    try:
        ensure_collection(settings)
        # Keep readiness live after cache warmup by probing the existing collection
        # and verifying its load state when the client supports get_load_state.
        if was_cached:
            client = _client(settings)
            timeout = _rpc_timeout(settings)
            has_kwargs: dict[str, Any] = {"collection_name": settings.milvus_collection}
            if timeout is not None:
                has_kwargs["timeout"] = timeout
            if not client.has_collection(**has_kwargs):
                _COLLECTION_CACHE.discard(cache_key)
                return False
            get_load_state = getattr(client, "get_load_state", None)
            if callable(get_load_state):
                load_kwargs: dict[str, Any] = {"collection_name": settings.milvus_collection}
                if timeout is not None:
                    load_kwargs["timeout"] = timeout
                state_info = get_load_state(**load_kwargs)
                state_val = state_info.get("state") if isinstance(state_info, dict) else state_info
                state_str = str(getattr(state_val, "name", state_val) or "").strip().lower()
                if state_str in {"notload", "notexist", "unloaded"}:
                    _COLLECTION_CACHE.discard(cache_key)
                    return False
    except Exception as exc:
        LOGGER.warning(
            "milvus_ready probe failed for collection %s: %s",
            settings.milvus_collection,
            exc,
            exc_info=True,
        )
        _COLLECTION_CACHE.discard(cache_key)
        _CLIENT_CACHE.pop(cache_key, None)
        return False
    return True


_MILVUS_MAX_CONTENT_BYTES = 48_000


def _compact_milvus_content(content: dict[str, Any], *, max_bytes: int = _MILVUS_MAX_CONTENT_BYTES) -> str:
    """Serialize *content* strictly under Milvus's 64 KB dynamic-field limit."""
    encoded = json.dumps(content, sort_keys=True)
    if len(encoded.encode("utf-8")) <= max_bytes:
        return encoded
    compact: dict[str, Any] = {
        k: content[k]
        for k in ("language", "category", "kind", "mission_id", "topic", "hash", "library")
        if k in content
    }
    compact["_milvus_truncated"] = True
    raw_text = str(content.get("combined_text") or content.get("summary") or encoded)
    budget = max(512, max_bytes - len(json.dumps(compact, sort_keys=True).encode("utf-8")) - 256)
    trimmed = raw_text.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
    compact["combined_text"] = trimmed
    result = json.dumps(compact, sort_keys=True)
    while len(result.encode("utf-8")) > max_bytes and len(trimmed) > 64:
        trimmed = trimmed[: int(len(trimmed) * 0.75)]
        compact["combined_text"] = trimmed
        result = json.dumps(compact, sort_keys=True)
    return result


def upsert_knowledge(
    settings: Settings,
    mission_id: str,
    knowledge_id: str,
    content: dict[str, Any],
    created_at: str,
    *,
    vector: list[float] | None = None,
) -> None:
    ensure_collection(settings)
    client = _client(settings)
    timeout = _rpc_timeout(settings)
    fitted_vector = (
        _fit_dimensions(list(vector), settings.milvus_vector_size)
        if vector is not None
        else _vector_for_content(settings, mission_id, knowledge_id, content)
    )
    upsert_kwargs: dict[str, Any] = {
        "collection_name": settings.milvus_collection,
        "data": [
            {
                "id": _point_id(mission_id, knowledge_id),
                "vector": fitted_vector,
                "mission_id": mission_id,
                "knowledge_id": knowledge_id,
                "content": _compact_milvus_content(content),
                "created_at": created_at,
                **payload_embedding_metadata(settings, vector_size=settings.milvus_vector_size),
            }
        ],
    }
    if timeout is not None:
        upsert_kwargs["timeout"] = timeout
    client.upsert(**upsert_kwargs)


def point_exists(settings: Settings, mission_id: str, knowledge_id: str) -> bool:
    """Return True if the record can be read back from Milvus."""
    if not settings.milvus_enabled:
        return False
    ensure_collection(settings)
    client = _client(settings)
    timeout = _rpc_timeout(settings)
    query_kwargs: dict[str, Any] = {
        "collection_name": settings.milvus_collection,
        "filter": (
            f'mission_id == "{_escape_filter_value(mission_id)}" '
            f'and knowledge_id == "{_escape_filter_value(knowledge_id)}"'
        ),
        "output_fields": ["knowledge_id"],
        "limit": 1,
    }
    if timeout is not None:
        query_kwargs["timeout"] = timeout
    try:
        rows = client.query(**query_kwargs)
    except Exception as exc:
        LOGGER.warning(
            "milvus point_exists query failed for %s/%s: %s",
            mission_id,
            knowledge_id,
            exc,
            exc_info=True,
        )
        return False
    return bool(rows)


def list_knowledge(settings: Settings, mission_id: str, limit: int) -> list[dict[str, Any]]:
    ensure_collection(settings)
    client = _client(settings)
    query_limit = max(1, min(limit, 500))
    timeout = _rpc_timeout(settings)
    query_kwargs: dict[str, Any] = {
        "collection_name": settings.milvus_collection,
        "filter": f'mission_id == "{_escape_filter_value(mission_id)}"',
        "output_fields": ["mission_id", "knowledge_id", "content", "created_at"],
        "limit": query_limit,
    }
    if timeout is not None:
        query_kwargs["timeout"] = timeout
    rows = client.query(**query_kwargs)

    records: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        record = _payload_to_record(row)
        if not record["mission_id"]:
            record["mission_id"] = mission_id
        records.append(record)

    records.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return records[:query_limit]


def search_knowledge(
    settings: Settings,
    query_vector: list[float],
    *,
    mission_id: str | None = None,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Cosine vector search over the mirrored Milvus knowledge collection."""
    if not settings.milvus_enabled or not query_vector:
        return []
    ensure_collection(settings)
    client = _client(settings)
    timeout = _rpc_timeout(settings)
    limit = max(1, min(int(top_k or 5), 50))
    vec_size = int(getattr(settings, "milvus_vector_size", 0) or 0)
    fitted_query = _fit_dimensions(list(query_vector), vec_size) if vec_size > 0 else list(query_vector)
    search_kwargs: dict[str, Any] = {
        "collection_name": settings.milvus_collection,
        "data": [fitted_query],
        "limit": limit,
        "output_fields": ["mission_id", "knowledge_id", "content", "created_at"],
    }
    if mission_id:
        search_kwargs["filter"] = f'mission_id == "{_escape_filter_value(mission_id)}"'
    if timeout is not None:
        search_kwargs["timeout"] = timeout
    raw_results = client.search(**search_kwargs)
    hits = raw_results[0] if raw_results else []
    records: list[dict[str, Any]] = []
    for hit in hits:
        if not (isinstance(hit, dict) or hasattr(hit, "get")):
            continue
        raw_entity = hit.get("entity")
        entity = raw_entity if isinstance(raw_entity, dict) else dict(hit)
        record = _payload_to_record(entity)
        score = hit.get("distance")
        if score is None:
            score = hit.get("score", 0.0)
        records.append(
            {
                "mission_id": record["mission_id"],
                "knowledge_id": record["knowledge_id"],
                "content": record["content"],
                "created_at": record["created_at"],
                "score": float(score or 0.0),
                "backend": "milvus",
            }
        )
    return records
