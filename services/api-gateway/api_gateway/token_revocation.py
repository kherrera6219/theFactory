"""Bounded local + optional Redis JWT ``jti`` revocation denylist for api-gateway."""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import OrderedDict
from typing import Any

LOGGER = logging.getLogger(__name__)

REVOCATION_KEY_PREFIX = "factory:revoked:jti"
DEFAULT_MAX_LOCAL_REVOCATIONS = 50_000
MAX_REVOCATION_TTL_SECONDS = 604_800  # 7 days
_REDIS_HIT_LOCAL_CACHE_SECONDS = 300.0


def hash_jti(jti: str) -> str:
    """Return the SHA-256 hex digest of a normalized JWT ``jti`` identifier."""
    return hashlib.sha256(jti.strip().encode("utf-8")).hexdigest()


def revocation_redis_key(jti_hash: str) -> str:
    """Build the Redis persistence key for a hashed ``jti``."""
    return f"{REVOCATION_KEY_PREFIX}:{jti_hash}"


class LocalRevocationCache:
    """Thread-safe bounded TTL cache storing hashed revoked ``jti`` values."""

    def __init__(self, *, max_entries: int = DEFAULT_MAX_LOCAL_REVOCATIONS) -> None:
        self._max_entries = max(1, int(max_entries))
        self._entries: OrderedDict[str, float] = OrderedDict()
        self._lock = threading.Lock()

    def _prune_locked(self, now: float) -> None:
        expired = [key for key, exp in self._entries.items() if exp <= now]
        for key in expired:
            self._entries.pop(key, None)
        while len(self._entries) >= self._max_entries:
            self._entries.popitem(last=False)

    def add_hash(
        self,
        jti_hash: str,
        *,
        expires_in_seconds: float,
        now: float | None = None,
    ) -> None:
        ts = time.monotonic() if now is None else now
        ttl = max(1.0, min(float(expires_in_seconds), float(MAX_REVOCATION_TTL_SECONDS)))
        expires_at = ts + ttl
        with self._lock:
            existing = self._entries.get(jti_hash)
            if existing is not None:
                self._entries[jti_hash] = max(existing, expires_at)
                self._entries.move_to_end(jti_hash)
                return
            if len(self._entries) >= self._max_entries:
                self._prune_locked(ts)
            self._entries[jti_hash] = expires_at

    def contains_hash(self, jti_hash: str, *, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        with self._lock:
            expires_at = self._entries.get(jti_hash)
            if expires_at is None:
                return False
            if expires_at <= ts:
                self._entries.pop(jti_hash, None)
                return False
            return True

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


_LOCAL_REVOCATIONS = LocalRevocationCache()


def _normalize_jti(jti: str) -> str:
    cleaned = str(jti or "").strip()
    if not cleaned:
        raise ValueError("jti must be a non-empty string")
    return cleaned


def revoke_token_jti_local(jti: str, *, expires_in_seconds: int = 3600) -> str:
    """Record a JWT ``jti`` hash in the bounded in-process denylist."""
    normalized = _normalize_jti(jti)
    jti_hash = hash_jti(normalized)
    _LOCAL_REVOCATIONS.add_hash(jti_hash, expires_in_seconds=expires_in_seconds)
    return jti_hash


async def revoke_token_jti(
    jti: str,
    *,
    expires_in_seconds: int = 3600,
    redis_client: Any = None,
) -> str:
    """Revoke a JWT ``jti`` locally and optionally persist it in Redis with TTL."""
    ttl = max(1, min(int(expires_in_seconds), MAX_REVOCATION_TTL_SECONDS))
    jti_hash = revoke_token_jti_local(jti, expires_in_seconds=ttl)
    if redis_client is not None:
        try:
            await redis_client.set(revocation_redis_key(jti_hash), "1", ex=ttl)
        except Exception as exc:  # noqa: BLE001
            # Log exception class only — never emit token identifiers or Redis secrets.
            LOGGER.warning(
                "failed to persist revoked jti in redis (%s); local denylist active",
                type(exc).__name__,
            )
    return jti_hash


def is_token_revoked(jti: str) -> bool:
    """Synchronously check whether a JWT ``jti`` is in the local denylist."""
    cleaned = str(jti or "").strip()
    if not cleaned:
        return False
    return _LOCAL_REVOCATIONS.contains_hash(hash_jti(cleaned))


async def is_token_revoked_async(jti: str, *, redis_client: Any = None) -> bool:
    """Check local denylist first, then optionally consult Redis."""
    cleaned = str(jti or "").strip()
    if not cleaned:
        return False
    jti_hash = hash_jti(cleaned)
    if _LOCAL_REVOCATIONS.contains_hash(jti_hash):
        return True
    if redis_client is None:
        return False
    try:
        found = await redis_client.get(revocation_redis_key(jti_hash))
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "failed to check revoked jti in redis (%s); falling back to local denylist",
            type(exc).__name__,
        )
        return False
    if found:
        _LOCAL_REVOCATIONS.add_hash(jti_hash, expires_in_seconds=_REDIS_HIT_LOCAL_CACHE_SECONDS)
        return True
    return False


def clear_local_revocations() -> None:
    """Clear all in-process revocations (intended for test isolation)."""
    _LOCAL_REVOCATIONS.clear()
