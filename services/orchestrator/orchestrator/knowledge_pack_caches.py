"""Bounded thread-safe LRU+TTL caches for Knowledge Lake embeddings and scoped queries."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any


@dataclass
class EmbeddingReuseCache:
    """Thread-safe bounded LRU+TTL cache preventing duplicate paid embedding calls."""

    maxsize: int = 1024
    ttl_seconds: float = 3600.0
    _vectors: OrderedDict[tuple[str, str, str, str, str], tuple[float, list[float]]] = field(
        default_factory=OrderedDict
    )
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    hits: int = 0
    misses: int = 0

    @staticmethod
    def key_for(
        *,
        scope: str,
        owner: str,
        normalized_sha256: str,
        provider: str,
        model: str,
    ) -> tuple[str, str, str, str, str]:
        return (
            str(scope or "organization"),
            str(owner or "default"),
            str(normalized_sha256 or ""),
            str(provider or "none"),
            str(model or "default"),
        )

    def _evict_expired(self, now: float) -> None:
        if self.ttl_seconds <= 0:
            self._vectors.clear()
            return
        cutoff = now - self.ttl_seconds
        expired = [k for k, (ts, _vec) in self._vectors.items() if ts <= cutoff]
        for key in expired:
            self._vectors.pop(key, None)

    def get(self, key: tuple[str, str, str, str, str]) -> list[float] | None:
        now = time.monotonic()
        with self._lock:
            entry = self._vectors.get(key)
            if entry is None:
                self.misses += 1
                return None
            ts, vec = entry
            if self.ttl_seconds <= 0 or (now - ts) >= self.ttl_seconds:
                self._vectors.pop(key, None)
                self.misses += 1
                return None
            self._vectors.move_to_end(key)
            self.hits += 1
            return list(vec)

    def put(self, key: tuple[str, str, str, str, str], vector: list[float]) -> None:
        now = time.monotonic()
        with self._lock:
            self._evict_expired(now)
            if self.maxsize <= 0:
                self._vectors.clear()
                return
            self._vectors[key] = (now, list(vector))
            self._vectors.move_to_end(key)
            while len(self._vectors) > self.maxsize:
                self._vectors.popitem(last=False)

    def __len__(self) -> int:
        with self._lock:
            return len(self._vectors)

    @staticmethod
    def format_key(key: tuple[str, str, str, str, str]) -> str:
        return "|".join(key)


@dataclass
class ScopedResultCache:
    """Bounded LRU+TTL cache of ranked logical doc IDs keyed by auth epoch and scope."""

    maxsize: int = 1024
    ttl_seconds: float = 3600.0
    _entries: OrderedDict[tuple[Any, ...], tuple[float, int, list[str]]] = field(
        default_factory=OrderedDict
    )
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @staticmethod
    def build_key(
        *,
        auth_epoch: int,
        snapshot_id: str | None,
        scope: str,
        owner: str,
        agent_id: str | None,
        query: str,
        language: str,
        index_profile: str = "default",
    ) -> tuple[Any, ...]:
        return (
            int(auth_epoch),
            str(snapshot_id or "active"),
            str(scope),
            str(owner),
            str(agent_id or ""),
            str(query).strip().lower(),
            str(language or "general").strip().lower(),
            str(index_profile or "default"),
        )

    def _evict_expired(self, now: float) -> None:
        if self.ttl_seconds <= 0:
            self._entries.clear()
            return
        cutoff = now - self.ttl_seconds
        expired = [k for k, (ts, _epoch, _ids) in self._entries.items() if ts <= cutoff]
        for key in expired:
            self._entries.pop(key, None)

    def get(self, key: tuple[Any, ...], *, current_auth_epoch: int) -> list[str] | None:
        now = time.monotonic()
        with self._lock:
            row = self._entries.get(key)
            if not row:
                return None
            ts, cached_epoch, doc_ids = row
            if self.ttl_seconds <= 0 or (now - ts) >= self.ttl_seconds:
                self._entries.pop(key, None)
                return None
            if cached_epoch != int(current_auth_epoch):
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return list(doc_ids)

    def put(self, key: tuple[Any, ...], *, auth_epoch: int, doc_ids: list[str]) -> None:
        now = time.monotonic()
        with self._lock:
            self._evict_expired(now)
            if self.maxsize <= 0:
                self._entries.clear()
                return
            self._entries[key] = (now, int(auth_epoch), list(doc_ids))
            self._entries.move_to_end(key)
            while len(self._entries) > self.maxsize:
                self._entries.popitem(last=False)

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


__all__ = ["EmbeddingReuseCache", "ScopedResultCache"]
