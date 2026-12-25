"""Internal orchestrator HTTP proxy, dependency health, and rate-limiting helpers."""

from __future__ import annotations

import hashlib
import hmac
import os
import sys
from typing import Any, cast
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import Response

from shared_runtime.http_errors import redact_error_value
from shared_runtime.pii_guard import redact_pii

_STRUCTURED_ERROR_KEYS = frozenset(
    {"user_message", "error_code", "recovery_action", "message", "errors"}
)


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


async def dependency_status() -> dict[str, bool]:
    gw = _gw()
    redis_client = getattr(gw.app.state, "redis", None)
    orchestrator_healthy = False
    try:
        async with gw.httpx.AsyncClient(timeout=8.0) as client:
            # Probe orchestrator liveness (/livez), not /health: /health issues
            # live readiness probes to optional backends and can be slow under
            # cold-start contention, which would make this gateway's own health
            # inherit that latency. /livez returns 200 as soon as the process can
            # serve. Deep readiness remains available via the orchestrator /readyz.
            response = await client.get(f"{gw.ORCHESTRATOR_URL}/livez")
            orchestrator_healthy = response.status_code == 200
    except gw.httpx.RequestError as exc:
        gw.LOGGER.warning("orchestrator liveness check failed: %s", exc)
        orchestrator_healthy = False

    redis_healthy = False
    if redis_client is not None:
        try:
            redis_healthy = bool(await redis_client.ping())
            gw.app.state.redis_ready = redis_healthy
        except Exception as exc:
            gw.LOGGER.warning("redis ping failed: %s", exc)
            redis_healthy = False
            gw.app.state.redis_ready = False

    return {"orchestrator_healthy": orchestrator_healthy, "redis_healthy": redis_healthy}


def client_identifier(request: Request) -> str:
    gw = _gw()
    api_key = request.headers.get("x-api-key")
    if api_key and gw._match_gateway_api_key(api_key) is not None:
        # HMAC-SHA256 is intentional here: this is a rate-limit bucket key, not password storage.
        # Fast, deterministic, keyed hashing is required — bcrypt/argon2 would break rate limiting
        # (non-deterministic salts) and add unacceptable per-request latency.
        digest = hmac.digest(
            gw.RATE_LIMIT_HMAC_KEY, api_key.encode("utf-8"), "sha256"
        ).hex()
        return f"api-key:{digest}"

    forwarded_for = (
        request.headers.get("x-forwarded-for", "") if gw.GATEWAY_TRUST_PROXY_HEADERS else ""
    )
    if forwarded_for:
        client_ip = forwarded_for.split(",")[0].strip()
    else:
        client_ip = request.client.host if request.client is not None else "unknown"
    return f"ip:{client_ip}"


async def check_rate_limit(
    redis_client: Any,
    identifier: str,
    *,
    limit: int | None = None,
    bucket: str = "all",
) -> tuple[bool, int, int]:
    """Count one request against *bucket* for *identifier*.

    Read and write traffic use separate buckets so they cannot starve each
    other. Mission Control polls ~13 read requests per cycle on the same
    credential the rest of the system uses, which exhausted a single shared
    120/min budget and made mission creation return 429 -- an open browser tab
    denied service to every other client, including the live test suite.
    """
    gw = _gw()
    # Resolved here, not as a default argument: a default binds at definition
    # time, so a reconfigured or monkeypatched module constant would be ignored.
    effective_limit = gw.API_RATE_LIMIT_PER_MINUTE if limit is None else limit
    window = int(gw.time.time() // gw.RATE_LIMIT_WINDOW_SECONDS)
    identifier_hash = hashlib.sha256(identifier.encode("utf-8")).hexdigest()
    key = f"{gw.RATE_LIMIT_KEY_PREFIX}:{bucket}:{identifier_hash}:{window}"
    ttl = gw.RATE_LIMIT_WINDOW_SECONDS + 5
    pipeline_fn = getattr(redis_client, "pipeline", None)
    if callable(pipeline_fn):
        async with pipeline_fn(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, ttl, nx=True)
            results = await pipe.execute()
        current = int(results[0])
    else:
        current = int(await redis_client.incr(key))
        if current == 1:
            await redis_client.expire(key, ttl)

    retry_after = gw.RATE_LIMIT_WINDOW_SECONDS - int(gw.time.time() % gw.RATE_LIMIT_WINDOW_SECONDS)
    remaining = max(0, effective_limit - current)
    return current > effective_limit, retry_after, remaining


def create_internal_client(timeout: float = 4.0) -> httpx.AsyncClient:
    gw = _gw()
    if gw.INTERNAL_MTLS_ENABLED:
        ctx = gw.build_mtls_ssl_context(
            ca_cert=gw.INTERNAL_MTLS_CA_CERT,
            client_cert=gw.INTERNAL_MTLS_CLIENT_CERT,
            client_key=gw.INTERNAL_MTLS_CLIENT_KEY,
        )
        if ctx:
            return cast(httpx.AsyncClient, gw.httpx.AsyncClient(timeout=timeout, verify=ctx))
    return cast(httpx.AsyncClient, gw.httpx.AsyncClient(timeout=timeout))


def is_internal_object_store_url(location: str) -> bool:
    """Return True when a redirect target points at the internal object store."""
    parsed = urlparse(location)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    target_host = parsed.hostname.lower()
    target_port = parsed.port or (443 if parsed.scheme == "https" else 80)

    configured = (os.getenv("OBJECT_STORAGE_ENDPOINT") or "").strip()
    if configured:
        cfg_parsed = urlparse(configured)
        cfg_host = (cfg_parsed.hostname or "").lower()
        cfg_port = cfg_parsed.port or (443 if cfg_parsed.scheme == "https" else 80)
        if cfg_host and target_host == cfg_host and target_port == cfg_port:
            return True

    return target_host == "object-store" and target_port == 9000


def extract_upstream_detail(
    response: Any,
    fallback: str,
    *,
    structured_only: bool = False,
) -> Any:
    """Extract and redact upstream error ``detail`` without flattening dicts/lists."""
    try:
        payload = response.json()
    except ValueError:
        return fallback
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if isinstance(detail, dict) and (_STRUCTURED_ERROR_KEYS & detail.keys()):
        if structured_only and "user_message" not in detail:
            return fallback
        return redact_error_value(detail)
    if structured_only:
        return fallback
    if isinstance(detail, list):
        return redact_error_value(detail)
    if isinstance(detail, str) and detail.strip():
        cleaned, _ = redact_pii(detail.strip())
        return cleaned
    return fallback


def _safe_response_json(response: Any, *, path: str) -> Any:
    gw = _gw()
    try:
        return response.json()
    except (ValueError, TypeError) as exc:
        gw.LOGGER.warning("orchestrator returned invalid JSON for %s: %s", path, exc)
        raise HTTPException(status_code=502, detail="orchestrator returned invalid JSON") from exc


def _raise_for_upstream_get_status(gw: Any, response: Any) -> None:
    if response.status_code == 404:
        raise HTTPException(
            status_code=404,
            detail=gw._extract_upstream_detail(response, "resource not found", structured_only=True),
        )
    if response.status_code in {401, 403}:
        raise HTTPException(status_code=502, detail="orchestrator internal auth rejected request")
    if 400 <= response.status_code < 500:
        raise HTTPException(
            status_code=response.status_code,
            detail=gw._extract_upstream_detail(response, "orchestrator rejected request"),
        )
    if response.status_code >= 500:
        raise HTTPException(
            status_code=502,
            detail=gw._extract_upstream_detail(
                response,
                "orchestrator internal query failed",
                structured_only=True,
            ),
        )


def _content_disposition_headers(headers: Any) -> dict[str, str]:
    if "content-disposition" in headers:
        return {"Content-Disposition": str(headers["content-disposition"])}
    return {}


async def _handle_upstream_redirect(
    gw: Any,
    path: str,
    response: Any,
    resp_headers: Any,
    proxy_timeout: float,
) -> Response:
    location = str(resp_headers.get("location") or "").strip()
    if location and gw._is_internal_object_store_url(location):
        try:
            async with gw._create_internal_client(timeout=proxy_timeout) as client:
                obj_resp = await client.get(location, follow_redirects=False)
        except gw.httpx.TimeoutException as exc:
            gw.LOGGER.warning("object store redirect fetch timed out for %s: %s", path, exc)
            raise HTTPException(status_code=504, detail="object store timed out") from exc
        except gw.httpx.RequestError as exc:
            gw.LOGGER.warning("object store redirect fetch failed for %s: %s", path, exc)
            raise HTTPException(status_code=502, detail="object store unavailable") from exc
        obj_headers = getattr(obj_resp, "headers", None) or {}
        return Response(
            content=getattr(obj_resp, "content", b""),
            status_code=obj_resp.status_code,
            media_type=obj_headers.get("content-type") or "application/octet-stream",
            headers=_content_disposition_headers(obj_headers),
        )
    redirect_headers = {"Location": location} if location else {}
    return Response(status_code=response.status_code, headers=redirect_headers)


async def proxy_get_internal(path: str, *, params: dict[str, Any] | None = None) -> Any:
    gw = _gw()
    internal_key = gw._require_internal_service_api_key()
    proxy_timeout = max(1.0, float(os.getenv("GATEWAY_INTERNAL_TIMEOUT_SECONDS", "10.0") or 10.0))
    try:
        async with gw._create_internal_client(timeout=proxy_timeout) as client:
            response = await client.get(
                f"{gw.ORCHESTRATOR_URL}{path}",
                params=params,
                headers={"x-api-key": internal_key},
            )
    except gw.httpx.TimeoutException as exc:
        gw.LOGGER.warning("orchestrator internal query timed out for %s: %s", path, exc)
        raise HTTPException(status_code=504, detail="orchestrator request timed out") from exc
    except gw.httpx.RequestError as exc:
        gw.LOGGER.warning("orchestrator internal query failed for %s: %s", path, exc)
        raise HTTPException(status_code=502, detail="orchestrator unavailable") from exc
    _raise_for_upstream_get_status(gw, response)
    resp_headers = getattr(response, "headers", None) or {}
    if 300 <= response.status_code < 400:
        return await _handle_upstream_redirect(gw, path, response, resp_headers, proxy_timeout)
    content_type = str(resp_headers.get("content-type") or "").lower()
    if content_type and "application/json" not in content_type and hasattr(response, "content"):
        return Response(
            content=response.content,
            status_code=response.status_code,
            media_type=resp_headers.get("content-type"),
            headers=_content_disposition_headers(resp_headers),
        )
    if hasattr(response, "content") and not response.content:
        return Response(status_code=response.status_code)
    return _safe_response_json(response, path=path)


async def proxy_post_internal(
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    timeout: float = 4.0,
    extra_headers: dict[str, str] | None = None,
) -> Any:
    gw = _gw()
    internal_key = gw._require_internal_service_api_key()
    headers = {"x-api-key": internal_key}
    if extra_headers:
        for k, v in extra_headers.items():
            if k.lower() != "x-api-key" and v:
                headers[k] = str(v)
    try:
        async with gw._create_internal_client(timeout=timeout) as client:
            response = await client.post(
                f"{gw.ORCHESTRATOR_URL}{path}",
                json=json_body,
                params=params,
                headers=headers,
            )
    except gw.httpx.TimeoutException as exc:
        gw.LOGGER.warning("orchestrator internal mutation timed out for %s: %s", path, exc)
        raise HTTPException(status_code=504, detail="orchestrator request timed out") from exc
    except gw.httpx.RequestError as exc:
        gw.LOGGER.warning("orchestrator internal mutation failed for %s: %s", path, exc)
        raise HTTPException(status_code=502, detail="orchestrator unavailable") from exc
    if response.status_code in {401, 403}:
        raise HTTPException(status_code=502, detail="orchestrator internal auth rejected request")
    if 400 <= response.status_code < 500:
        raise HTTPException(
            status_code=response.status_code,
            detail=gw._extract_upstream_detail(response, "orchestrator rejected request"),
        )
    if response.status_code >= 500:
        raise HTTPException(
            status_code=502,
            detail=gw._extract_upstream_detail(
                response,
                "orchestrator internal write failed",
                structured_only=True,
            ),
        )
    return _safe_response_json(response, path=path)


async def proxy_patch_internal(
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    timeout: float = 4.0,
) -> Any:
    gw = _gw()
    internal_key = gw._require_internal_service_api_key()
    try:
        async with gw._create_internal_client(timeout=timeout) as client:
            response = await client.patch(
                f"{gw.ORCHESTRATOR_URL}{path}",
                json=json_body,
                params=params,
                headers={"x-api-key": internal_key},
            )
    except gw.httpx.TimeoutException as exc:
        gw.LOGGER.warning("orchestrator internal patch timed out for %s: %s", path, exc)
        raise HTTPException(status_code=504, detail="orchestrator request timed out") from exc
    except gw.httpx.RequestError as exc:
        gw.LOGGER.warning("orchestrator internal patch failed for %s: %s", path, exc)
        raise HTTPException(status_code=502, detail="orchestrator unavailable") from exc
    if response.status_code in {401, 403}:
        raise HTTPException(status_code=502, detail="orchestrator internal auth rejected request")
    if 400 <= response.status_code < 500:
        raise HTTPException(
            status_code=response.status_code,
            detail=gw._extract_upstream_detail(response, "orchestrator rejected request"),
        )
    if response.status_code >= 500:
        raise HTTPException(
            status_code=502,
            detail=gw._extract_upstream_detail(
                response,
                "orchestrator internal write failed",
                structured_only=True,
            ),
        )
    return _safe_response_json(response, path=path)
