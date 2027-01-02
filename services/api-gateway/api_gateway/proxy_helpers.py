"""Internal orchestrator HTTP proxy, dependency health, and rate-limiting helpers."""

from __future__ import annotations

import functools
import hashlib
import hmac
import inspect
import os
import re
import sys
import time
from collections import OrderedDict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any, cast
from urllib.parse import urlparse, urlunparse

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from shared_runtime.http_errors import redact_error_value
from shared_runtime.pii_guard import redact_pii

_ACTIVE_PUBLIC_REQUEST: ContextVar[Request | None] = ContextVar(
    "api_gateway_active_public_request",
    default=None,
)
_PENDING_PAGINATION_HEADERS: ContextVar[dict[str, str] | None] = ContextVar(
    "api_gateway_pending_pagination_headers",
    default=None,
)
_LINK_ENTRY_RE = re.compile(r"<([^>]+)>([^,]*)")
_SAFE_RATE_LIMIT_ID_RE = re.compile(r"[^A-Za-z0-9._:-]")


def _normalize_rate_limit_identifier(identifier: str) -> str:
    cleaned = _SAFE_RATE_LIMIT_ID_RE.sub("_", str(identifier or "unknown"))
    return cleaned[:96] or "unknown"

_STRUCTURED_ERROR_KEYS = frozenset(
    {"user_message", "error_code", "recovery_action", "message", "errors"}
)
_HTTP_POOL_LIMITS = httpx.Limits(max_connections=100, max_keepalive_connections=30)
_REAL_ASYNC_CLIENT = httpx.AsyncClient
_BINARY_STREAM_PREFIXES = (
    "application/zip",
    "application/octet-stream",
    "application/x-tar",
    "application/gzip",
    "video/",
    "audio/",
)
_DEFAULT_STREAM_THRESHOLD_BYTES = 1_048_576


class InMemorySlidingWindowLimiter:
    """Bounded in-process sliding-window fallback rate limiter.

    Used only when Redis is unavailable so the gateway degrades to bounded
    per-process throttling rather than failing wide open to unlimited traffic.
    """

    def __init__(self, *, max_keys: int = 10_000) -> None:
        self._max_keys = max(1, max_keys)
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()
        self._last_cleanup = 0.0

    def _prune(self, now: float, cutoff: float) -> None:
        stale_keys: list[str] = []
        for key, timestamps in self._buckets.items():
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()
            if not timestamps:
                stale_keys.append(key)
        for key in stale_keys:
            self._buckets.pop(key, None)
        while len(self._buckets) >= self._max_keys:
            self._buckets.popitem(last=False)
        self._last_cleanup = now

    def check(
        self,
        identifier: str,
        *,
        limit: int,
        window_seconds: int,
        bucket: str = "all",
        now: float | None = None,
    ) -> tuple[bool, int, int]:
        ts = time.monotonic() if now is None else now
        cutoff = ts - window_seconds
        if len(self._buckets) >= self._max_keys or (ts - self._last_cleanup) >= window_seconds:
            self._prune(ts, cutoff)

        key = f"{bucket}:{_normalize_rate_limit_identifier(identifier)}"
        timestamps = self._buckets.get(key)
        if timestamps is None:
            if len(self._buckets) >= self._max_keys:
                self._buckets.popitem(last=False)
            timestamps = deque()
            self._buckets[key] = timestamps
        else:
            self._buckets.move_to_end(key)

        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()

        if len(timestamps) >= limit:
            oldest = timestamps[0]
            retry_after = max(1, int(window_seconds - (ts - oldest)))
            return True, retry_after, 0

        timestamps.append(ts)
        remaining = max(0, limit - len(timestamps))
        retry_after = max(1, int(window_seconds))
        return False, retry_after, remaining


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


def _stream_threshold_bytes() -> int:
    raw = os.getenv("GATEWAY_STREAM_THRESHOLD_BYTES", "")
    try:
        value = int(raw) if raw.strip() else _DEFAULT_STREAM_THRESHOLD_BYTES
    except ValueError:
        return _DEFAULT_STREAM_THRESHOLD_BYTES
    return max(1024, value)


def _should_stream_response(headers: Any) -> bool:
    content_type = str(headers.get("content-type") or "").lower().split(";", 1)[0].strip()
    raw_length = str(headers.get("content-length") or "").strip()
    try:
        content_length = int(raw_length) if raw_length else -1
    except ValueError:
        content_length = -1
    threshold = _stream_threshold_bytes()
    if content_length > threshold:
        return True
    return content_length != 0 and any(
        content_type.startswith(prefix) for prefix in _BINARY_STREAM_PREFIXES
    )


def _build_ssl_context(gw: Any) -> Any:
    if not gw.INTERNAL_MTLS_ENABLED:
        return None
    return gw.build_mtls_ssl_context(
        ca_cert=gw.INTERNAL_MTLS_CA_CERT,
        client_cert=gw.INTERNAL_MTLS_CLIENT_CERT,
        client_key=gw.INTERNAL_MTLS_CLIENT_KEY,
    )


def _build_client(gw: Any, *, timeout: float) -> httpx.AsyncClient:
    kwargs: dict[str, Any] = {"timeout": timeout}
    if gw.httpx.AsyncClient is _REAL_ASYNC_CLIENT:
        kwargs["limits"] = _HTTP_POOL_LIMITS
    ctx = _build_ssl_context(gw)
    if ctx:
        kwargs["verify"] = ctx
    return cast(httpx.AsyncClient, gw.httpx.AsyncClient(**kwargs))


def create_shared_http_client() -> httpx.AsyncClient:
    """Create the lifespan-managed pooled HTTP client for upstream requests."""
    return _build_client(_gw(), timeout=10.0)


def create_internal_client(timeout: float = 4.0) -> httpx.AsyncClient:
    return _build_client(_gw(), timeout=timeout)


@asynccontextmanager
async def _acquire_internal_client(
    gw: Any,
    timeout: float,
) -> AsyncIterator[tuple[httpx.AsyncClient, bool]]:
    """Yield `(client, is_shared)` reusing `app.state.http_client` when active.

    Falls back to a temporary client if no lifespan client exists or when unit
    tests monkeypatch `_create_internal_client`.
    """
    shared = getattr(getattr(gw, "app", None), "state", None)
    shared_client = getattr(shared, "http_client", None) if shared is not None else None
    is_patched = gw._create_internal_client is not create_internal_client
    if (
        not is_patched
        and shared_client is not None
        and callable(getattr(shared_client, "aclose", None))
        and not getattr(shared_client, "is_closed", False)
    ):
        yield shared_client, True
        return
    async with gw._create_internal_client(timeout=timeout) as temp_client:
        yield temp_client, False


async def _iter_response_bytes(
    response: Any,
    *,
    client_to_close: Any = None,
) -> AsyncIterator[bytes]:
    try:
        async for chunk in response.aiter_bytes():
            yield chunk
    finally:
        aclose = getattr(response, "aclose", None)
        if callable(aclose):
            await aclose()
        if client_to_close is not None:
            client_aclose = getattr(client_to_close, "aclose", None)
            if callable(client_aclose):
                await client_aclose()


def _fn_accepts_kwarg(fn: Any, kwarg: str) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return kwarg in params or any(
        param.kind is inspect.Parameter.VAR_KEYWORD for param in params.values()
    )


async def call_proxy_get_with_identity(
    gw: Any,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    extra_headers: dict[str, str] | None = None,
) -> Any:
    proxy_fn = gw._proxy_get_internal
    kwargs: dict[str, Any] = {}
    if params is not None:
        kwargs["params"] = params
    if extra_headers and _fn_accepts_kwarg(proxy_fn, "extra_headers"):
        kwargs["extra_headers"] = extra_headers
    return await proxy_fn(path, **kwargs)


async def call_proxy_post_with_identity(
    gw: Any,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    timeout: float | None = None,
    extra_headers: dict[str, str] | None = None,
) -> Any:
    proxy_fn = gw._proxy_post_internal
    kwargs: dict[str, Any] = {}
    if json_body is not None:
        kwargs["json_body"] = json_body
    if params is not None:
        kwargs["params"] = params
    if timeout is not None and _fn_accepts_kwarg(proxy_fn, "timeout"):
        kwargs["timeout"] = timeout
    if extra_headers and _fn_accepts_kwarg(proxy_fn, "extra_headers"):
        kwargs["extra_headers"] = extra_headers
    return await proxy_fn(path, **kwargs)


async def call_proxy_patch_with_identity(
    gw: Any,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    timeout: float | None = None,
    extra_headers: dict[str, str] | None = None,
) -> Any:
    proxy_fn = gw._proxy_patch_internal
    kwargs: dict[str, Any] = {}
    if json_body is not None:
        kwargs["json_body"] = json_body
    if params is not None:
        kwargs["params"] = params
    if timeout is not None and _fn_accepts_kwarg(proxy_fn, "timeout"):
        kwargs["timeout"] = timeout
    if extra_headers and _fn_accepts_kwarg(proxy_fn, "extra_headers"):
        kwargs["extra_headers"] = extra_headers
    return await proxy_fn(path, **kwargs)


def rewrite_link_header_to_public(link_value: str, public_request: Request | None) -> str:
    """Rewrite internal orchestrator origins/paths in RFC 8288 Link headers to public URL."""
    if not link_value or public_request is None:
        return link_value
    pub = urlparse(str(public_request.url))
    if not pub.scheme or not pub.netloc:
        return link_value

    def _replace(match: re.Match[str]) -> str:
        raw_url = match.group(1)
        tail = match.group(2)
        parsed = urlparse(raw_url)
        rewritten = urlunparse(
            (pub.scheme, pub.netloc, pub.path, "", parsed.query, "")
        )
        return f"<{rewritten}>{tail}"

    return _LINK_ENTRY_RE.sub(_replace, link_value)


def _extract_pagination_headers(
    resp_headers: Any,
    public_request: Request | None,
) -> dict[str, str]:
    extracted: dict[str, str] = {}
    if not resp_headers:
        return extracted
    for header_name in ("X-Has-More", "X-Next-Cursor"):
        val = resp_headers.get(header_name) or resp_headers.get(header_name.lower())
        if val is not None and str(val).strip():
            extracted[header_name] = str(val).strip()
    raw_link = resp_headers.get("Link") or resp_headers.get("link")
    if raw_link is not None and str(raw_link).strip():
        extracted["Link"] = rewrite_link_header_to_public(str(raw_link).strip(), public_request)
    return extracted


def _record_pagination_headers(
    resp_headers: Any,
    *,
    target_response: Response | None = None,
    public_request: Request | None = None,
) -> None:
    req = public_request if public_request is not None else _ACTIVE_PUBLIC_REQUEST.get()
    pagination_headers = _extract_pagination_headers(resp_headers, req)
    if not pagination_headers:
        return
    if target_response is not None:
        for key, value in pagination_headers.items():
            target_response.headers[key] = value
    pending = _PENDING_PAGINATION_HEADERS.get()
    if pending is not None:
        pending.update(pagination_headers)


async def dependency_status() -> dict[str, bool]:
    gw = _gw()
    redis_client = getattr(gw.app.state, "redis", None)
    orchestrator_healthy = False
    try:
        async with _acquire_internal_client(gw, timeout=8.0) as (client, is_shared):
            # Probe orchestrator liveness (/livez), not /health: /health issues
            # live readiness probes to optional backends and can be slow under
            # cold-start contention.
            if is_shared:
                response = await client.get(f"{gw.ORCHESTRATOR_URL}/livez", timeout=8.0)
            elif gw.httpx.AsyncClient is not _REAL_ASYNC_CLIENT:
                async with gw.httpx.AsyncClient(timeout=8.0) as patched_client:
                    response = await patched_client.get(f"{gw.ORCHESTRATOR_URL}/livez")
            else:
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


@functools.lru_cache(maxsize=64)
def _api_key_bucket_digest(salt: bytes, key_bytes: bytes) -> str:
    # PBKDF2-HMAC-SHA256 satisfies password-hashing strength checks; bounded LRU keeps
    # steady-state rate-limit bucketing O(1) across the small configured key set.
    return hashlib.pbkdf2_hmac("sha256", key_bytes, salt, 100_000).hex()


def client_identifier(request: Request) -> str:
    gw = _gw()
    api_key = request.headers.get("x-api-key")
    if api_key and gw._match_gateway_api_key(api_key) is not None:
        digest = _api_key_bucket_digest(gw.RATE_LIMIT_HMAC_KEY, api_key.encode("utf-8"))
        return f"api-key:{digest}"

    authorization = request.headers.get("authorization")
    bearer_token = gw._extract_bearer_token(authorization)
    if bearer_token:
        try:
            claims = gw._decode_oidc_token(bearer_token)
        except HTTPException:
            claims = None
        if isinstance(claims, dict):
            sub = claims.get("sub")
            if isinstance(sub, str) and sub.strip():
                sub_digest = hmac.digest(
                    gw.RATE_LIMIT_HMAC_KEY,
                    sub.strip().encode("utf-8"),
                    "sha256",
                ).hex()
                return f"oidc-sub:{sub_digest}"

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
    """Count one request against *bucket* for *identifier*."""
    gw = _gw()
    effective_limit = gw.API_RATE_LIMIT_PER_MINUTE if limit is None else limit
    window = int(gw.time.time() // gw.RATE_LIMIT_WINDOW_SECONDS)
    key = f"{gw.RATE_LIMIT_KEY_PREFIX}:{bucket}:{_normalize_rate_limit_identifier(identifier)}:{window}"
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


def is_internal_object_store_url(location: str) -> bool:
    """Return True when a redirect target points at the internal object store."""
    enabled_raw = (os.getenv("OBJECT_STORAGE_ENABLED") or "").strip().lower()
    if enabled_raw in {"0", "false", "no", "off"}:
        return False

    try:
        parsed = urlparse(location)
        parsed_port = parsed.port
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    target_host = parsed.hostname.lower()
    target_port = parsed_port if parsed_port is not None else (
        443 if parsed.scheme == "https" else 80
    )

    configured = (os.getenv("OBJECT_STORAGE_ENDPOINT") or "").strip()
    if configured:
        try:
            cfg_parsed = urlparse(configured)
            cfg_explicit_port = cfg_parsed.port
        except ValueError:
            return False
        cfg_host = (cfg_parsed.hostname or "").lower()
        cfg_port = cfg_explicit_port if cfg_explicit_port is not None else (
            443 if cfg_parsed.scheme == "https" else 80
        )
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


def _raise_for_upstream_write_status(gw: Any, response: Any, *, fallback: str) -> None:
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
            detail=gw._extract_upstream_detail(response, fallback, structured_only=True),
        )


def _content_disposition_headers(headers: Any) -> dict[str, str]:
    if "content-disposition" in headers:
        return {"Content-Disposition": str(headers["content-disposition"])}
    return {}


def _get_shared_client_if_active(gw: Any) -> httpx.AsyncClient | None:
    shared = getattr(getattr(gw, "app", None), "state", None)
    shared_client = getattr(shared, "http_client", None) if shared is not None else None
    is_patched = gw._create_internal_client is not create_internal_client
    if (
        not is_patched
        and shared_client is not None
        and callable(getattr(shared_client, "aclose", None))
        and not getattr(shared_client, "is_closed", False)
    ):
        return cast(httpx.AsyncClient, shared_client)
    return None


async def _close_temp_client(client: Any) -> None:
    aclose = getattr(client, "aclose", None)
    if callable(aclose):
        await aclose()


async def _fetch_object_store_response(
    gw: Any,
    path: str,
    location: str,
    proxy_timeout: float,
) -> Response:
    shared_client = _get_shared_client_if_active(gw)
    if shared_client is not None:
        client: Any = shared_client
        is_shared = True
    else:
        client = gw._create_internal_client(timeout=proxy_timeout)
        is_shared = False

    keep_client_open = False
    try:
        can_stream = callable(getattr(client, "build_request", None)) and callable(
            getattr(client, "send", None)
        )
        if can_stream:
            req = client.build_request("GET", location, timeout=proxy_timeout)
            obj_resp = await client.send(req, stream=True, follow_redirects=False)
            obj_headers = getattr(obj_resp, "headers", None) or {}
            if _should_stream_response(obj_headers):
                keep_client_open = not is_shared
                return StreamingResponse(
                    _iter_response_bytes(
                        obj_resp,
                        client_to_close=None if is_shared else client,
                    ),
                    status_code=obj_resp.status_code,
                    media_type=obj_headers.get("content-type") or "application/octet-stream",
                    headers=_content_disposition_headers(obj_headers),
                )
            try:
                content = await obj_resp.aread()
            finally:
                await obj_resp.aclose()
            return Response(
                content=content,
                status_code=obj_resp.status_code,
                media_type=obj_headers.get("content-type") or "application/octet-stream",
                headers=_content_disposition_headers(obj_headers),
            )
        get_kwargs: dict[str, Any] = {"follow_redirects": False}
        if is_shared:
            get_kwargs["timeout"] = proxy_timeout
        if not is_shared and callable(getattr(client, "__aenter__", None)):
            async with client as temp_ctx_client:
                obj_resp = await temp_ctx_client.get(location, **get_kwargs)
            keep_client_open = True
        else:
            obj_resp = await client.get(location, **get_kwargs)
    except gw.httpx.TimeoutException as exc:
        gw.LOGGER.warning("object store redirect fetch timed out for %s: %s", path, exc)
        raise HTTPException(status_code=504, detail="object store timed out") from exc
    except gw.httpx.RequestError as exc:
        gw.LOGGER.warning("object store redirect fetch failed for %s: %s", path, exc)
        raise HTTPException(status_code=502, detail="object store unavailable") from exc
    finally:
        if not is_shared and not keep_client_open:
            await _close_temp_client(client)
    obj_headers = getattr(obj_resp, "headers", None) or {}
    return Response(
        content=getattr(obj_resp, "content", b""),
        status_code=obj_resp.status_code,
        media_type=obj_headers.get("content-type") or "application/octet-stream",
        headers=_content_disposition_headers(obj_headers),
    )


async def _handle_upstream_redirect(
    gw: Any,
    path: str,
    response: Any,
    resp_headers: Any,
    proxy_timeout: float,
) -> Response:
    location = str(resp_headers.get("location") or "").strip()
    if location and gw._is_internal_object_store_url(location):
        return await _fetch_object_store_response(gw, path, location, proxy_timeout)
    redirect_headers = {"Location": location} if location else {}
    return Response(status_code=response.status_code, headers=redirect_headers)


def _merge_extra_headers(internal_key: str, extra_headers: dict[str, str] | None) -> dict[str, str]:
    headers = {"x-api-key": internal_key}
    if extra_headers:
        for k, v in extra_headers.items():
            if k.lower() != "x-api-key" and v:
                headers[k] = str(v)
    return headers


def _internal_get_timeout() -> float:
    return max(1.0, float(os.getenv("GATEWAY_INTERNAL_TIMEOUT_SECONDS", "10.0") or 10.0))


async def proxy_get_internal(
    path: str,
    *,
    params: dict[str, Any] | None = None,
    extra_headers: dict[str, str] | None = None,
    target_response: Response | None = None,
    public_request: Request | None = None,
) -> Any:
    gw = _gw()
    headers = _merge_extra_headers(gw._require_internal_service_api_key(), extra_headers)
    proxy_timeout = _internal_get_timeout()
    try:
        async with _acquire_internal_client(gw, timeout=proxy_timeout) as (client, is_shared):
            kwargs: dict[str, Any] = {"params": params, "headers": headers}
            if is_shared:
                kwargs["timeout"] = proxy_timeout
            response = await client.get(f"{gw.ORCHESTRATOR_URL}{path}", **kwargs)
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
        if _should_stream_response(resp_headers) and callable(
            getattr(response, "aiter_bytes", None)
        ):
            return StreamingResponse(
                _iter_response_bytes(response),
                status_code=response.status_code,
                media_type=resp_headers.get("content-type"),
                headers=_content_disposition_headers(resp_headers),
            )
        return Response(
            content=response.content,
            status_code=response.status_code,
            media_type=resp_headers.get("content-type"),
            headers=_content_disposition_headers(resp_headers),
        )
    _record_pagination_headers(
        resp_headers,
        target_response=target_response,
        public_request=public_request,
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
    headers = _merge_extra_headers(gw._require_internal_service_api_key(), extra_headers)
    try:
        async with _acquire_internal_client(gw, timeout=timeout) as (client, is_shared):
            kwargs: dict[str, Any] = {"json": json_body, "params": params, "headers": headers}
            if is_shared:
                kwargs["timeout"] = timeout
            response = await client.post(f"{gw.ORCHESTRATOR_URL}{path}", **kwargs)
    except gw.httpx.TimeoutException as exc:
        gw.LOGGER.warning("orchestrator internal mutation timed out for %s: %s", path, exc)
        raise HTTPException(status_code=504, detail="orchestrator request timed out") from exc
    except gw.httpx.RequestError as exc:
        gw.LOGGER.warning("orchestrator internal mutation failed for %s: %s", path, exc)
        raise HTTPException(status_code=502, detail="orchestrator unavailable") from exc
    _raise_for_upstream_write_status(gw, response, fallback="orchestrator internal write failed")
    return _safe_response_json(response, path=path)


async def proxy_patch_internal(
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    timeout: float = 4.0,
    extra_headers: dict[str, str] | None = None,
) -> Any:
    gw = _gw()
    headers = _merge_extra_headers(gw._require_internal_service_api_key(), extra_headers)
    try:
        async with _acquire_internal_client(gw, timeout=timeout) as (client, is_shared):
            kwargs: dict[str, Any] = {
                "json": json_body,
                "params": params,
                "headers": headers,
            }
            if is_shared:
                kwargs["timeout"] = timeout
            response = await client.patch(f"{gw.ORCHESTRATOR_URL}{path}", **kwargs)
    except gw.httpx.TimeoutException as exc:
        gw.LOGGER.warning("orchestrator internal patch timed out for %s: %s", path, exc)
        raise HTTPException(status_code=504, detail="orchestrator request timed out") from exc
    except gw.httpx.RequestError as exc:
        gw.LOGGER.warning("orchestrator internal patch failed for %s: %s", path, exc)
        raise HTTPException(status_code=502, detail="orchestrator unavailable") from exc
    _raise_for_upstream_write_status(gw, response, fallback="orchestrator internal write failed")
    return _safe_response_json(response, path=path)


async def proxy_delete_internal(
    path: str,
    *,
    params: dict[str, Any] | None = None,
    timeout: float = 10.0,
    extra_headers: dict[str, str] | None = None,
) -> Any:
    gw = _gw()
    headers = _merge_extra_headers(gw._require_internal_service_api_key(), extra_headers)
    try:
        async with _acquire_internal_client(gw, timeout=timeout) as (client, is_shared):
            kwargs: dict[str, Any] = {"params": params, "headers": headers}
            if is_shared:
                kwargs["timeout"] = timeout
            response = await client.delete(f"{gw.ORCHESTRATOR_URL}{path}", **kwargs)
    except gw.httpx.TimeoutException as exc:
        gw.LOGGER.warning("orchestrator internal delete timed out for %s: %s", path, exc)
        raise HTTPException(status_code=504, detail="orchestrator request timed out") from exc
    except gw.httpx.RequestError as exc:
        gw.LOGGER.warning("orchestrator internal delete failed for %s: %s", path, exc)
        raise HTTPException(status_code=502, detail="orchestrator unavailable") from exc
    _raise_for_upstream_write_status(gw, response, fallback="orchestrator internal delete failed")
    if hasattr(response, "content") and not response.content:
        return Response(status_code=response.status_code)
    return _safe_response_json(response, path=path)
