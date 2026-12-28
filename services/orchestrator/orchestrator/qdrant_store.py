from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .data_plane_metrics import (
    observe_optional_adapter_operation,
    set_optional_adapter_enabled,
    set_optional_adapter_ready,
)
from .knowledge_embeddings import _fit_dimensions, payload_embedding_metadata, vector_for_content
from .settings import Settings
from .storage_core import factory_json_dumps

LOGGER = logging.getLogger(__name__)
_COLLECTION_CACHE: set[str] = set()
_ADAPTER = "qdrant"


def _cache_key(settings: Settings) -> str:
    return (
        f"{settings.qdrant_url.rstrip('/')}:"
        f"{settings.qdrant_collection}:"
        f"{settings.qdrant_vector_size}"
    )


def _request_json(
    settings: Settings,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from .tracing import current_span_id, current_trace_id

    url = _validated_http_url(settings.qdrant_url, path, service="qdrant")
    body: bytes | None = None
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if settings.qdrant_api_key:
        headers["api-key"] = settings.qdrant_api_key

    trace_id = current_trace_id()
    if trace_id:
        headers["x-trace-id"] = trace_id
    span_id = current_span_id()
    if span_id:
        headers["x-span-id"] = span_id

    if payload is not None:
        body = factory_json_dumps(payload).encode("utf-8")

    request = Request(url, data=body, method=method, headers=headers)
    with urlopen(request, timeout=settings.qdrant_timeout_seconds) as response:  # nosec B310
        raw = response.read().decode("utf-8")
    if not raw:
        return {}
    data = json.loads(raw)
    return data if isinstance(data, dict) else {}


def _validated_http_url(base_url: str, path: str, *, service: str) -> str:
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{service} url must use http or https")
    if not path.startswith("/"):
        raise ValueError("request path must start with '/'")
    return f"{base_url.rstrip('/')}{path}"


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
        vector_size=settings.qdrant_vector_size,
    )


def _point_payload_to_record(payload: dict[str, Any]) -> dict[str, Any]:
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


def _extract_qdrant_vector_size(collection_info: dict[str, Any]) -> int | None:
    result = collection_info.get("result")
    if not isinstance(result, dict):
        return None
    config = result.get("config")
    params = config.get("params") if isinstance(config, dict) else None
    vectors = params.get("vectors") if isinstance(params, dict) else None
    if not isinstance(vectors, dict):
        return None
    direct_size = vectors.get("size")
    if isinstance(direct_size, int):
        return direct_size
    for value in vectors.values():
        if isinstance(value, dict) and isinstance(value.get("size"), int):
            return int(value["size"])
    return None


def _warn_if_dimension_mismatch(settings: Settings, collection_info: dict[str, Any]) -> None:
    existing_size = _extract_qdrant_vector_size(collection_info)
    if existing_size is not None and existing_size != int(settings.qdrant_vector_size):
        LOGGER.error(
            "Qdrant collection '%s' vector size mismatch: existing=%d configured=%d; "
            "reindex or align QDRANT_VECTOR_SIZE to avoid retrieval failures",
            settings.qdrant_collection,
            existing_size,
            settings.qdrant_vector_size,
        )


def ensure_collection(settings: Settings) -> None:
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.qdrant_enabled)
    if not settings.qdrant_enabled:
        return

    cache_key = _cache_key(settings)
    if cache_key in _COLLECTION_CACHE:
        return

    started = time.perf_counter()
    success = False
    path = f"/collections/{settings.qdrant_collection}"
    try:
        try:
            info = _request_json(settings, "GET", path)
            _warn_if_dimension_mismatch(settings, info)
        except Exception:
            _request_json(
                settings,
                "PUT",
                path,
                payload={"vectors": {"size": settings.qdrant_vector_size, "distance": "Cosine"}},
            )

        _ensure_payload_index(settings, "mission_id")
        _COLLECTION_CACHE.add(cache_key)
        success = True
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="ensure_collection",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )


_DEFAULT_ENSURE_COLLECTION = ensure_collection


def _is_qdrant_already_exists_error(exc: Exception) -> bool:
    if isinstance(exc, HTTPError) and exc.code == 409:
        return True
    if getattr(exc, "code", None) == 409 or getattr(exc, "status", None) == 409:
        return True
    detail = str(exc).lower()
    return "already exists" in detail or "409" in detail


def _ensure_payload_index(settings: Settings, field_name: str) -> None:
    """Create a keyword payload index on ``field_name`` (idempotent)."""
    try:
        _request_json(
            settings,
            "PUT",
            f"/collections/{settings.qdrant_collection}/index?wait=true",
            payload={"field_name": field_name, "field_schema": "keyword"},
        )
    except Exception as exc:
        if _is_qdrant_already_exists_error(exc):
            LOGGER.debug(
                "Qdrant payload index '%s' on collection '%s' already exists: %s",
                field_name,
                settings.qdrant_collection,
                exc,
            )
            return
        LOGGER.warning(
            "failed to ensure Qdrant payload index '%s' on collection '%s': %s",
            field_name,
            settings.qdrant_collection,
            exc,
        )


def qdrant_ready(settings: Settings) -> bool:
    set_optional_adapter_enabled(_ADAPTER, enabled=settings.qdrant_enabled)
    if not settings.qdrant_enabled:
        set_optional_adapter_ready(_ADAPTER, ready=False)
        return False

    cache_key = _cache_key(settings)
    was_cached = cache_key in _COLLECTION_CACHE
    started = time.perf_counter()
    try:
        ensure_collection(settings)
        # Keep readiness live after cache warmup by probing Qdrant directly.
        if was_cached and ensure_collection is _DEFAULT_ENSURE_COLLECTION:
            info = _request_json(settings, "GET", f"/collections/{settings.qdrant_collection}")
            _warn_if_dimension_mismatch(settings, info)
    except Exception as exc:
        _COLLECTION_CACHE.discard(cache_key)
        set_optional_adapter_ready(_ADAPTER, ready=False)
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="ready_check",
            duration_seconds=time.perf_counter() - started,
            success=False,
        )
        LOGGER.warning(
            "qdrant_ready probe failed for collection %s: %s",
            settings.qdrant_collection,
            exc,
            exc_info=True,
        )
        return False
    set_optional_adapter_ready(_ADAPTER, ready=True)
    observe_optional_adapter_operation(
        adapter=_ADAPTER,
        operation="ready_check",
        duration_seconds=time.perf_counter() - started,
        success=True,
    )
    return True


def _point_id(mission_id: str, knowledge_id: str) -> str:
    """Return a deterministic RFC-4122 UUID v5 accepted by Qdrant."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{mission_id}:{knowledge_id}"))


def upsert_knowledge(
    settings: Settings,
    mission_id: str,
    knowledge_id: str,
    content: dict[str, Any],
    created_at: str,
    *,
    vector: list[float] | None = None,
) -> None:
    started = time.perf_counter()
    success = False
    try:
        ensure_collection(settings)

        point_id = _point_id(mission_id, knowledge_id)
        if vector is not None:
            fitted_vector: list[float] | None = _fit_dimensions(
                list(vector), settings.qdrant_vector_size
            )
        else:
            fitted_vector = _vector_for_content(settings, mission_id, knowledge_id, content)
        if fitted_vector is None:
            raise RuntimeError("embedding vector unavailable for Qdrant upsert")

        payload: dict[str, Any] = {
            "mission_id": mission_id,
            "knowledge_id": knowledge_id,
            "content": content,
            "created_at": created_at,
            **payload_embedding_metadata(settings, vector_size=settings.qdrant_vector_size),
        }
        for top_key in ("scope", "owner", "pack_key", "kind", "doc_version_id", "logical_doc_id"):
            if content.get(top_key):
                payload[top_key] = str(content[top_key])

        _request_json(
            settings,
            "PUT",
            f"/collections/{settings.qdrant_collection}/points?wait=true",
            payload={
                "points": [
                    {
                        "id": point_id,
                        "vector": fitted_vector,
                        "payload": payload,
                    }
                ]
            },
        )
        success = True
    finally:
        observe_optional_adapter_operation(
            adapter=_ADAPTER,
            operation="upsert_knowledge",
            duration_seconds=time.perf_counter() - started,
            success=success,
        )


def point_exists(settings: Settings, mission_id: str, knowledge_id: str) -> bool:
    """Return True if the deterministic point ID can be read back from Qdrant."""
    if not settings.qdrant_enabled:
        return False
    ensure_collection(settings)
    point_id = _point_id(mission_id, knowledge_id)
    try:
        resp = _request_json(
            settings,
            "GET",
            f"/collections/{settings.qdrant_collection}/points/{point_id}",
        )
    except HTTPError as exc:
        if exc.code == 404:
            return False
        LOGGER.warning(
            "qdrant point_exists HTTP error for %s/%s: %s",
            mission_id,
            knowledge_id,
            exc,
            exc_info=True,
        )
        return False
    except Exception as exc:
        LOGGER.warning(
            "qdrant point_exists failed for %s/%s: %s",
            mission_id,
            knowledge_id,
            exc,
            exc_info=True,
        )
        return False
    result = resp.get("result")
    return isinstance(result, dict) and bool(result.get("id"))


def _build_qdrant_search_must(
    *,
    mission_id: str | None,
    scope: str | None,
    owner: str | None,
    pack_key: str | None,
    kind: str | None,
) -> list[dict[str, Any]]:
    must: list[dict[str, Any]] = []
    if mission_id:
        must.append({"key": "mission_id", "match": {"value": mission_id}})
    if scope:
        must.append({"key": "scope", "match": {"value": scope}})
    if owner:
        must.append({"key": "owner", "match": {"value": owner}})
    if pack_key:
        must.append({"key": "pack_key", "match": {"value": pack_key}})
    if kind:
        must.append({"key": "kind", "match": {"value": kind}})
    return must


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
    """Cosine vector search over the mirrored Qdrant knowledge collection."""
    if not settings.qdrant_enabled or not query_vector:
        return []
    started = time.perf_counter()
    success = False
    try:
        ensure_collection(settings)
        limit = max(1, min(int(top_k or 5), 50))
        body: dict[str, Any] = {
            "vector": _fit_dimensions(list(query_vector), settings.qdrant_vector_size),
            "limit": limit,
            "with_payload": True,
            "with_vector": False,
        }
        must = _build_qdrant_search_must(
            mission_id=mission_id,
            scope=scope,
            owner=owner,
            pack_key=pack_key,
            kind=kind,
        )
        if must:
            body["filter"] = {"must": must}
        response = _request_json(
            settings,
            "POST",
            f"/collections/{settings.qdrant_collection}/points/search",
            payload=body,
        )
        points = response.get("result", [])
        if not isinstance(points, list):
            success = True
            return []
        records: list[dict[str, Any]] = []
        for point in points:
            if not isinstance(point, dict):
                continue
            payload = point.get("payload", {})
            if not isinstance(payload, dict):
                continue
            record = _point_payload_to_record(payload)
            records.append(
                {
                    "mission_id": record["mission_id"],
                    "knowledge_id": record["knowledge_id"] or str(point.get("id", "")),
                    "content": record["content"],
                    "created_at": record["created_at"],
                    "score": float(point.get("score") or 0.0),
                    "backend": "qdrant",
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


def list_knowledge(settings: Settings, mission_id: str, limit: int) -> list[dict[str, Any]]:
    started = time.perf_counter()
    success = False
    try:
        ensure_collection(settings)

        query_limit = max(1, min(limit, 500))
        response = _request_json(
            settings,
            "POST",
            f"/collections/{settings.qdrant_collection}/points/scroll",
            payload={
                "filter": {"must": [{"key": "mission_id", "match": {"value": mission_id}}]},
                "limit": query_limit,
                "with_payload": True,
                "with_vector": False,
            },
        )
        result = response.get("result", {})
        points = result.get("points", []) if isinstance(result, dict) else []

        records: list[dict[str, Any]] = []
        for point in points:
            if not isinstance(point, dict):
                continue
            payload = point.get("payload", {})
            if not isinstance(payload, dict):
                continue
            record = _point_payload_to_record(payload)
            if not record["mission_id"]:
                record["mission_id"] = mission_id
            if not record["knowledge_id"]:
                record["knowledge_id"] = str(point.get("id", ""))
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
