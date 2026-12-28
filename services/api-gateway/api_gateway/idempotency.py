"""Universal caller-scoped ``Idempotency-Key`` ASGI middleware for mutating routes."""
from __future__ import annotations

import base64
import hashlib
import hmac
import inspect
import json
import logging
import os
import re
import threading
import time
from collections import OrderedDict
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from shared_runtime.http_errors import build_http_error_response

from .mission_helpers import derive_caller_scope

LOGGER = logging.getLogger("api_gateway.idempotency")
MUTATING_METHODS: frozenset[str] = frozenset({"POST", "PATCH", "DELETE", "PUT"})
IN_FLIGHT_TTL_SECONDS, DEFAULT_TTL_SECONDS, MIN_TTL_SECONDS = 60, 86_400, 60
MAX_CACHED_BODY_BYTES, LOCAL_CACHE_MAX_ENTRIES = 1_048_576, 10_000
MAX_REQUEST_BODY_BYTES = max(
    1024,
    int(os.getenv("GATEWAY_IDEMPOTENCY_MAX_BODY_BYTES", str(MAX_CACHED_BODY_BYTES))),
)
_NON_CACHEABLE_STATUSES: frozenset[int] = frozenset({401, 403, 429})
REDIS_KEY_PREFIX = "factory:idemp:http:v1"
_KEY_RE = re.compile(r"[\x21-\x7e]{1,128}")


class _BodyTooLargeError(Exception):
    pass


def _ttl_seconds() -> int:
    try:
        return max(MIN_TTL_SECONDS, int(os.getenv("GATEWAY_IDEMPOTENCY_TTL_SECONDS", "").strip()))
    except ValueError:
        return DEFAULT_TTL_SECONDS


def _header(headers: list[tuple[bytes, bytes]], name: bytes) -> str | None:
    return next((v.decode("latin-1") for k, v in headers if k.lower() == name), None)


def _key_and_fp(method: str, path: str, body: bytes, key: str, headers: list[tuple[bytes, bytes]]) -> tuple[str, str]:
    scope = derive_caller_scope(x_api_key=_header(headers, b"x-api-key"), authorization=_header(headers, b"authorization"))
    scope_h = (
        hmac.new(
            b"thefactory:idemp:scope:v1",
            scope.encode("utf-8"),
            digestmod=hashlib.sha256,
        ).hexdigest()
        if scope is not None
        else "anonymous"
    )
    path_h, key_h = hashlib.sha256(path.encode("utf-8")).hexdigest(), hashlib.sha256(key.encode("utf-8")).hexdigest()
    return f"{REDIS_KEY_PREFIX}:{scope_h}:{method}:{path_h}:{key_h}", hashlib.sha256(f"{method}\n{path}\n".encode() + body).hexdigest()

def _parse_record(raw: Any) -> dict[str, Any] | None:
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    if not isinstance(text, str):
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None

async def _maybe_await(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


class _LocalIdempotencyCache:
    def __init__(self, max_entries: int = LOCAL_CACHE_MAX_ENTRIES) -> None:
        self._max_entries = max(1, max_entries)
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()

    def _store_locked(self, key: str, rec: dict[str, Any], ttl: int, now: float) -> None:
        self._entries.pop(key, None)
        while self._entries:
            k, (exp, _) = next(iter(self._entries.items()))
            if exp > now and len(self._entries) < self._max_entries:
                break
            self._entries.pop(k, None)
        self._entries[key] = (now + ttl, dict(rec))

    def reserve(self, key: str, rec: dict[str, Any], ttl: int) -> tuple[bool, dict[str, Any] | None]:
        now = time.monotonic()
        with self._lock:
            existing = self._entries.get(key)
            if existing is not None and existing[0] > now:
                return False, dict(existing[1])
            self._store_locked(key, rec, ttl, now)
            return True, None

    def set(self, key: str, rec: dict[str, Any], ttl: int) -> None:
        with self._lock:
            self._store_locked(key, rec, ttl, time.monotonic())

    def delete(self, key: str) -> None:
        with self._lock:
            self._entries.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_LOCAL_CACHE = _LocalIdempotencyCache()


def clear_local_idempotency_cache() -> None:
    """Clear the bounded in-memory fallback idempotency cache."""
    _LOCAL_CACHE.clear()


def _get_redis(scope: Scope) -> Any | None:
    state = getattr(scope.get("app"), "state", None)
    client = getattr(state, "redis", None) if state is not None else None
    return None if client is None or getattr(state, "redis_ready", True) is False else client


async def _reserve(redis_client: Any | None, key: str, fingerprint: str) -> tuple[bool, dict[str, Any] | None, str]:
    pending = {"status": "in_progress", "fingerprint": fingerprint}
    if redis_client is not None:
        try:
            if await _maybe_await(redis_client.set(key, json.dumps(pending), nx=True, ex=IN_FLIGHT_TTL_SECONDS)):
                return True, None, "redis"
            return False, _parse_record(await _maybe_await(redis_client.get(key))), "redis"
        except Exception as exc:
            LOGGER.warning("idempotency redis reserve failed, using local cache: %s", exc)
    ok_local, existing = _LOCAL_CACHE.reserve(key, pending, IN_FLIGHT_TTL_SECONDS)
    return ok_local, existing, "local"

async def _finish(redis_client: Any | None, backend: str, key: str, record: dict[str, Any] | None) -> None:
    if backend == "redis" and redis_client is not None:
        try:
            op = redis_client.delete(key) if record is None else redis_client.set(key, json.dumps(record), ex=_ttl_seconds())
            await _maybe_await(op)
        except Exception as exc:
            LOGGER.warning("idempotency redis finish failed: %s", exc)
        return
    _LOCAL_CACHE.delete(key) if record is None else _LOCAL_CACHE.set(key, record, _ttl_seconds())


def _error_response(scope: Scope, status_code: int, detail: str) -> Response:
    return build_http_error_response(
        Request(scope),
        HTTPException(status_code=status_code, detail=detail),
    )


def _conflict_or_replay(scope: Scope, existing: dict[str, Any] | None, fingerprint: str) -> Response:
    if existing is None or existing.get("status") == "in_progress":
        return _error_response(scope, 409, "idempotency key request is already in progress")
    if existing.get("fingerprint") != fingerprint:
        return _error_response(scope, 409, "idempotency key reused with different request payload")
    body = base64.b64decode(str(existing.get("body_b64", "")).encode("ascii"))
    return Response(
        content=body,
        status_code=int(existing.get("status_code", 200)),
        media_type=str(existing.get("media_type") or "application/json"),
        headers={"X-Idempotency-Replayed": "true"},
    )


async def _read_body(receive: Receive, *, max_bytes: int = MAX_REQUEST_BODY_BYTES) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while (msg := await receive())["type"] != "http.disconnect":
        chunk = bytes(msg.get("body", b""))
        total += len(chunk)
        if total > max_bytes:
            raise _BodyTooLargeError("idempotent request body exceeds maximum allowed size")
        chunks.append(chunk)
        if not msg.get("more_body", False):
            break
    return b"".join(chunks)


def _content_length_exceeds(headers: list[tuple[bytes, bytes]], max_bytes: int) -> bool:
    raw = _header(headers, b"content-length")
    if not raw:
        return False
    try:
        return int(raw.strip()) > max_bytes
    except ValueError:
        return False


class _ResponseCapture:
    def __init__(self, send: Send) -> None:
        self._send, self.status, self.media_type = send, 500, "application/json"
        self.oversize, self._size, self._chunks = False, 0, list[bytes]()

    async def __call__(self, message: Message) -> None:
        if message["type"] == "http.response.start":
            self.status = int(message.get("status", 200))
            if ct := _header(list(message.get("headers") or []), b"content-type"):
                self.media_type = ct.split(";", 1)[0].strip()
        elif message["type"] == "http.response.body" and not self.oversize:
            chunk = bytes(message.get("body", b""))
            self._size += len(chunk)
            if self._size > MAX_CACHED_BODY_BYTES:
                self.oversize, self._chunks = True, []
            elif chunk:
                self._chunks.append(chunk)
        await self._send(message)

    def to_record(self, fp: str) -> dict[str, Any] | None:
        if self.status >= 500 or self.status in _NON_CACHEABLE_STATUSES or self.oversize:
            return None
        b64 = base64.b64encode(b"".join(self._chunks)).decode("ascii")
        return {"status": "completed", "fingerprint": fp, "status_code": self.status, "media_type": self.media_type, "body_b64": b64}


class IdempotencyMiddleware:
    """ASGI middleware enforcing caller-scoped ``Idempotency-Key`` semantics."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        method, path = str(scope.get("method", "")).upper(), str(scope.get("path", ""))
        headers: list[tuple[bytes, bytes]] = list(scope.get("headers") or [])
        key = _header(headers, b"idempotency-key") if scope["type"] == "http" else None
        if key is None or method not in MUTATING_METHODS or (method == "POST" and path.rstrip("/") == "/v1/missions"):
            await self.app(scope, receive, send)
            return
        if not _KEY_RE.fullmatch(key):
            await _error_response(scope, 400, "invalid Idempotency-Key header")(scope, receive, send)
            return
        if _content_length_exceeds(headers, MAX_REQUEST_BODY_BYTES):
            await _error_response(
                scope, 413, "request body exceeds idempotency size limit"
            )(scope, receive, send)
            return
        try:
            raw_body = await _read_body(receive, max_bytes=MAX_REQUEST_BODY_BYTES)
        except _BodyTooLargeError:
            await _error_response(
                scope, 413, "request body exceeds idempotency size limit"
            )(scope, receive, send)
            return
        store_key, fp = _key_and_fp(method, path, raw_body, key, headers)
        redis_client = _get_redis(scope)
        ok, existing, backend = await _reserve(redis_client, store_key, fp)
        if not ok:
            await _conflict_or_replay(scope, existing, fp)(scope, receive, send)
            return
        sent, capture = False, _ResponseCapture(send)

        async def replay_receive() -> Message:
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": raw_body, "more_body": False}

        try:
            await self.app(scope, replay_receive, capture)
        except Exception:
            await _finish(redis_client, backend, store_key, None)
            raise
        await _finish(redis_client, backend, store_key, capture.to_record(fp))


def install_idempotency_middleware(app: FastAPI) -> None:
    """Register :class:`IdempotencyMiddleware` on *app*."""
    app.add_middleware(IdempotencyMiddleware)
