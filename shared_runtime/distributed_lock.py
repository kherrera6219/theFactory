"""Redis-backed distributed lease locks with monotonic fencing tokens.

Provides lightweight leader election for periodic sweeps and singleton workers
across multi-replica orchestrator deployments using atomic Lua scripts to verify
ownership on both renewal and release.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import re
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

LOGGER = logging.getLogger(__name__)
_SAFE_LOCK_NAME_RE = re.compile(r"[^A-Za-z0-9._:-]+")
_MAX_LOCAL_LOCKS = 256
_LOCAL_LOCKS: OrderedDict[str, asyncio.Lock] = OrderedDict()

_LUA_RENEW_SCRIPT = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('expire', KEYS[1], ARGV[2]) else return 0 end"
)
_LUA_RELEASE_SCRIPT = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('del', KEYS[1]) else return 0 end"
)


@dataclass(frozen=True)
class LeaseHandle:
    """Represents the outcome of attempting to acquire a distributed lease."""

    name: str
    owner_id: str
    token: str
    acquired: bool
    fencing_token: int | None
    mode: str  # "redis" | "local" | "unavailable"


def _sanitize_lock_name(lock_name: str) -> str:
    cleaned = _SAFE_LOCK_NAME_RE.sub("_", str(lock_name or "").strip()).strip("_")
    return cleaned[:96] or "default"


def _lock_key(safe_name: str) -> str:
    return f"factory:lock:{safe_name}"


def _fence_key(safe_name: str) -> str:
    return f"factory:lock:{safe_name}:fence"


def _get_local_lock(safe_name: str) -> asyncio.Lock:
    existing = _LOCAL_LOCKS.get(safe_name)
    if existing is not None:
        _LOCAL_LOCKS.move_to_end(safe_name)
        return existing
    if len(_LOCAL_LOCKS) >= _MAX_LOCAL_LOCKS:
        for key, candidate in list(_LOCAL_LOCKS.items()):
            if not candidate.locked():
                _LOCAL_LOCKS.pop(key, None)
                break
    lock = asyncio.Lock()
    _LOCAL_LOCKS[safe_name] = lock
    return lock


def _redis_supports_leases(redis_client: Any) -> bool:
    return (
        redis_client is not None
        and callable(getattr(redis_client, "set", None))
        and callable(getattr(redis_client, "eval", None))
    )


async def _maybe_await(result: Any) -> Any:
    return await result if inspect.isawaitable(result) else result


async def _next_fencing_token(
    redis_client: Any,
    safe_name: str,
    ttl_seconds: int = 30,
) -> int | None:
    incr = getattr(redis_client, "incr", None)
    if not callable(incr):
        return None
    fence_key = _fence_key(safe_name)
    try:
        token_val = int(await _maybe_await(incr(fence_key)))
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("distributed lock fencing token incr failed for %s: %s", safe_name, exc)
        return None
    expire = getattr(redis_client, "expire", None)
    if callable(expire):
        fence_ttl = max(max(1, int(ttl_seconds)) * 10, 86400)
        try:
            await _maybe_await(expire(fence_key, fence_ttl))
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning(
                "distributed lock fencing token expire failed for %s: %s", safe_name, exc
            )
    return token_val


async def _release_redis_lease(redis_client: Any, safe_name: str, token: str) -> None:
    try:
        await _maybe_await(redis_client.eval(_LUA_RELEASE_SCRIPT, 1, _lock_key(safe_name), token))
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("distributed lock release failed for %s: %s", safe_name, exc)


async def renew_distributed_lease(
    redis_client: Any,
    handle: LeaseHandle,
    ttl_seconds: int = 30,
) -> bool:
    """Atomically renew an active Redis lease only if ``handle.token`` still owns it."""
    if not handle.acquired or handle.mode != "redis" or not _redis_supports_leases(redis_client):
        return False
    ttl = max(1, int(ttl_seconds))
    try:
        result = await _maybe_await(
            redis_client.eval(_LUA_RENEW_SCRIPT, 1, _lock_key(handle.name), handle.token, str(ttl))
        )
        return int(result) == 1
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("distributed lock renewal failed for %s: %s", handle.name, exc)
        return False


@asynccontextmanager
async def _acquire_local_lease(
    safe_name: str, owner_id: str, token: str
) -> AsyncIterator[LeaseHandle]:
    lock = _get_local_lock(safe_name)
    if lock.locked():
        yield LeaseHandle(safe_name, owner_id, token, False, None, "local")
        return
    await lock.acquire()
    try:
        yield LeaseHandle(safe_name, owner_id, token, True, None, "local")
    finally:
        if lock.locked():
            lock.release()


@asynccontextmanager
async def acquire_distributed_lease(
    redis_client: Any,
    lock_name: str,
    owner_id: str,
    ttl_seconds: int = 30,
    require_redis: bool = False,
    *,
    issue_fence: bool = True,
) -> AsyncIterator[LeaseHandle]:
    """Acquire a non-blocking leader lease backed by Redis or bounded local lock fallback.

    When ``require_redis=True`` and Redis is unavailable or errors, fails closed
    by yielding ``LeaseHandle(..., acquired=False, mode="unavailable")``.
    Ephemeral, high-cardinality locks that only use token-checked renewal
    and release may set ``issue_fence=False`` to avoid permanent counter keys.
    """
    safe_name = _sanitize_lock_name(lock_name)
    token = f"{owner_id}:{uuid.uuid4().hex}"
    ttl = max(1, int(ttl_seconds))

    if not _redis_supports_leases(redis_client):
        if require_redis:
            LOGGER.warning("distributed lock %s unavailable: Redis client missing", safe_name)
            yield LeaseHandle(safe_name, owner_id, token, False, None, "unavailable")
            return
        async with _acquire_local_lease(safe_name, owner_id, token) as local_handle:
            yield local_handle
        return

    try:
        acquired = bool(
            await _maybe_await(redis_client.set(_lock_key(safe_name), token, nx=True, ex=ttl))
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("distributed lock acquire failed for %s: %s", safe_name, exc)
        yield LeaseHandle(safe_name, owner_id, token, False, None, "unavailable")
        return

    if not acquired:
        yield LeaseHandle(safe_name, owner_id, token, False, None, "redis")
        return

    fencing_token = (
        await _next_fencing_token(redis_client, safe_name, ttl_seconds=ttl)
        if issue_fence
        else None
    )
    try:
        yield LeaseHandle(safe_name, owner_id, token, True, fencing_token, "redis")
    finally:
        await _release_redis_lease(redis_client, safe_name, token)
