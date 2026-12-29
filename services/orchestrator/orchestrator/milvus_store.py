from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Any

from .data_plane_metrics import (
    observe_optional_adapter_operation,
    set_optional_adapter_enabled,
    set_optional_adapter_ready,
)
from .knowledge_embeddings import _fit_dimensions, payload_embedding_metadata, vector_for_content
from .settings import Settings

LOGGER = logging.getLogger(__name__)
_ADAPTER = "milvus"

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
) -> list[float] | None:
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


def _extract_milvus_vector_dim(description: Any) -> int | None:
    if not isinstance(description, dict):
        return None
    fields = description.get("fields")
    if not isinstance(fields, list):
        return None
    for field in fields:
        if not isinstance(field, dict):
            continue
        raw_params = field.get("params")
        params: dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}
        raw_dim = params.get("dim") or field.get("dim")
        if raw_dim is not None:
            try:
                return int(raw_dim)
            except (TypeError, ValueError):
                return None
    return None


def _check_milvus_dimension_mismatch(client: Any, settings: Settings, timeout: float | None) -> None:
    describe_fn = getattr(client, "describe_collection", None)
    if not callable(describe_fn):
        return
    try:
        kwargs: dict[str, Any] = {"collection_name": settings.milvus_collection}
        if timeout is not None:
            kwargs["timeout"] = timeout
        desc = describe_fn(**kwargs)
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("milvus describe_collection skipped: %s", exc)
        return
    existing_dim = _extract_milvus_vector_dim(desc)
    if existing_dim is not None and existing_dim != int(settings.milvus_vector_size):
        LOGGER.error(
            "Milvus collection '%s' vector dimension mismatch: existing=%d configured=%d; "
            "reindex or align MILVUS_VECTOR_SIZE to avoid retrieval failures",
            settings.milvus_collection,
            existing_dim,
            settings.milvus_vector_size,
        )


def ensure_collection(settings: Settings) -> None:
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.milvus_enabled)
    if not settings.milvus_enabled:
        return

    cache_key = _cache_key(settings)
    if cache_key in _COLLECTION_CACHE:
        return

    started = time.perf_counter()
    success = False
    try:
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
        else:
            _check_milvus_dimension_mismatch(client, settings, timeout)
        _COLLECTION_CACHE.add(cache_key)
        success = True
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="ensure_collection",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )


def _probe_milvus_post_warmup(settings: Settings, cache_key: str) -> bool:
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
    return True


def milvus_ready(settings: Settings) -> bool:
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.milvus_enabled)
    if not settings.milvus_enabled:
        set_optional_adapter_ready(_ADAPTER, ready=False)
        return False
    cache_key = _cache_key(settings)
    was_cached = cache_key in _COLLECTION_CACHE
    started = time.perf_counter()
    ready = False
    try:
        ensure_collection(settings)
        ready = _probe_milvus_post_warmup(settings, cache_key) if was_cached else True
    except Exception as exc:
        LOGGER.warning(
            "milvus_ready probe failed for collection %s: %s",
            settings.milvus_collection,
            exc,
            exc_info=True,
        )
        _COLLECTION_CACHE.discard(cache_key)
        _CLIENT_CACHE.pop(cache_key, None)
        ready = False
    set_optional_adapter_ready(_ADAPTER, ready=ready)
    observe_optional_adapter_operation(
        adapter=_ADAPTER,
        operation="ready_check",
        duration_seconds=time.perf_counter() - started,
        success=ready,
    )
    return ready


_MILVUS_MAX_CONTENT_BYTES = 48_000
_MILVUS_PRESERVED_METADATA_KEYS: tuple[str, ...] = (
    "language",
    "category",
    "kind",
    "mission_id",
    "topic",
    "hash",
    "library",
    "doc_version_id",
    "logical_doc_id",
    "revision_id",
    "pack_key",
    "scope",
    "owner",
    "title",
    "source",
    "url",
    "agents",
    "deliverable",
    "summary",
)


def _compact_milvus_content(
    content: dict[str, Any], *, max_bytes: int = _MILVUS_MAX_CONTENT_BYTES
) -> str:
    """Serialize *content* strictly under Milvus's 64 KB dynamic-field limit."""
    encoded = json.dumps(content, sort_keys=True)
    if len(encoded.encode("utf-8")) <= max_bytes:
        return encoded
    compact: dict[str, Any] = {
        k: content[k] for k in _MILVUS_PRESERVED_METADATA_KEYS if k in content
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
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.milvus_enabled)
    if not settings.milvus_enabled:
        return
    started = time.perf_counter()
    success = False
    try:
        ensure_collection(settings)
        client = _client(settings)
        timeout = _rpc_timeout(settings)
        if vector is not None:
            fitted_vector: list[float] | None = _fit_dimensions(
                list(vector), settings.milvus_vector_size
            )
        else:
            fitted_vector = _vector_for_content(settings, mission_id, knowledge_id, content)
        if fitted_vector is None:
            raise RuntimeError("embedding vector unavailable for Milvus upsert")

        row_data: dict[str, Any] = {
            "id": _point_id(mission_id, knowledge_id),
            "vector": fitted_vector,
            "mission_id": mission_id,
            "knowledge_id": knowledge_id,
            "content": _compact_milvus_content(content),
            "created_at": created_at,
            **payload_embedding_metadata(settings, vector_size=settings.milvus_vector_size),
        }
        for top_key in ("scope", "owner", "pack_key", "kind", "doc_version_id", "logical_doc_id"):
            if content.get(top_key):
                row_data[top_key] = str(content[top_key])

        upsert_kwargs: dict[str, Any] = {
            "collection_name": settings.milvus_collection,
            "data": [row_data],
        }
        if timeout is not None:
            upsert_kwargs["timeout"] = timeout
        client.upsert(**upsert_kwargs)
        success = True
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="upsert_knowledge",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )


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
    started = time.perf_counter()
    success = False
    try:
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
        success = True
        return records[:query_limit]
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="list_knowledge",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )


def _build_milvus_filter(
    *,
    mission_id: str | None,
    scope: str | None,
    owner: str | None,
    pack_key: str | None,
    kind: str | None,
) -> str:
    clauses: list[str] = []
    if mission_id:
        clauses.append(f'mission_id == "{_escape_filter_value(mission_id)}"')
    if scope:
        clauses.append(f'scope == "{_escape_filter_value(scope)}"')
    if owner:
        clauses.append(f'owner == "{_escape_filter_value(owner)}"')
    if pack_key:
        clauses.append(f'pack_key == "{_escape_filter_value(pack_key)}"')
    if kind:
        clauses.append(f'kind == "{_escape_filter_value(kind)}"')
    return " and ".join(clauses)


def search_knowledge(
    settings: Settings,
    query_vector: list[float],
    *,
    mission_id: str | None = None,
    scope: str | None = None,
    owner: str | None = None,
    pack_key: str | None = None,
    kind: str | None = None,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Cosine vector search over the mirrored Milvus knowledge collection."""
    if not settings.milvus_enabled or not query_vector:
        return []
    started = time.perf_counter()
    success = False
    try:
        ensure_collection(settings)
        client = _client(settings)
        timeout = _rpc_timeout(settings)
        limit = max(1, min(int(top_k or 5), 50))
        vec_size = int(getattr(settings, "milvus_vector_size", 0) or 0)
        fitted_query = (
            _fit_dimensions(list(query_vector), vec_size)
            if vec_size > 0
            else list(query_vector)
        )
        search_kwargs: dict[str, Any] = {
            "collection_name": settings.milvus_collection,
            "data": [fitted_query],
            "limit": limit,
            "output_fields": ["mission_id", "knowledge_id", "content", "created_at"],
        }
        filter_expr = _build_milvus_filter(
            mission_id=mission_id,
            scope=scope,
            owner=owner,
            pack_key=pack_key,
            kind=kind,
        )
        if filter_expr:
            search_kwargs["filter"] = filter_expr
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
        success = True
        return records
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="search_knowledge",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )
