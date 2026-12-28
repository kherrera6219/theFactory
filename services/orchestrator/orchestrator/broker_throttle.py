"""Protocol Rho throttle & per-provider RPM/TPM state managed by AGENT-03-BROKER.

Supports in-memory throttling with optional Redis synchronization across
multi-replica orchestrators (degrading cleanly to in-memory when Redis is
unavailable) and per-provider rolling 60-second RPM/TPM tracking.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import threading
import time
from collections import deque
from typing import Any

LOGGER = logging.getLogger(__name__)
_LOCK = threading.Lock()
_DEFAULT_COOLDOWN_SECONDS = 30.0
_MAX_COOLDOWN_SECONDS = 180.0
_REDIS_KEY_PREFIX = "factory:throttle:"
_WINDOW_SECONDS = 60.0

# Keyed by normalized agent_target (or "global"); values are {"until": float, "action": str, "max_workers": int, "metadata": dict}
_THROTTLES: dict[str, dict[str, Any]] = {}
_REDIS_CLIENT: Any = None
# Rolling 60s usage events per provider: provider -> deque[(monotonic_ts, tokens)]
_PROVIDER_USAGE: dict[str, deque[tuple[float, int]]] = {}


def configure_throttle_redis(redis_client: Any) -> None:
    """Attach an optional Redis client (sync or async) for cross-replica throttle sync."""
    global _REDIS_CLIENT
    with _LOCK:
        _REDIS_CLIENT = redis_client


def _action_to_worker_cap(action: str) -> int | None:
    normalized = str(action or "").strip().lower()
    if normalized in {"pause", "halt", "circuit_open", "quota_exhausted", "backoff_hard"}:
        return 1
    if normalized in {"throttle", "backoff", "rate_limit", "rate_limited", "slow_down", "429", "retry_backoff"}:
        return 1
    if normalized in {"degrade", "reduce_concurrency", "soft_throttle"}:
        return 2
    if normalized in {"resume", "clear", "ok", "normal"}:
        return None
    return 1


def _schedule_redis_op(coro: Any) -> None:
    if not inspect.isawaitable(coro):
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        close = getattr(coro, "close", None)
        if callable(close):
            close()
        return

    async def _guarded() -> None:
        try:
            await coro
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("broker_throttle Redis sync failed (falling back to memory): %s", exc)

    loop.create_task(_guarded())


def _mirror_throttle_to_redis(
    target: str,
    entry: dict[str, Any] | None,
    *,
    redis_client: Any = None,
) -> None:
    client = redis_client if redis_client is not None else _REDIS_CLIENT
    if client is None:
        return
    key = f"{_REDIS_KEY_PREFIX}{target}"
    try:
        if entry is None:
            result = client.delete(key)
        else:
            ttl = max(1, int(round(float(entry.get("cooldown_seconds") or _DEFAULT_COOLDOWN_SECONDS))))
            payload = json.dumps(
                {
                    "agent_target": target,
                    "action": entry["action"],
                    "max_workers": entry["max_workers"],
                    "cooldown_seconds": ttl,
                    "expires_at": time.time() + ttl,
                    "metadata": entry.get("metadata") or {},
                }
            )
            result = client.set(key, payload, ex=ttl)
        _schedule_redis_op(result)
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("broker_throttle Redis mirror error for %s: %s", target, exc)


def record_rho_throttle(
    *,
    rate_limit_action: str,
    agent_target: str = "global",
    cooldown_seconds: float | None = None,
    metadata: dict[str, Any] | None = None,
    now: float | None = None,
    redis_client: Any = None,
) -> dict[str, Any]:
    """Record a Protocol Rho traffic-control directive."""
    ts = float(now if now is not None else time.monotonic())
    target = str(agent_target or "global").strip() or "global"
    cap = _action_to_worker_cap(rate_limit_action)
    with _LOCK:
        if cap is None:
            _THROTTLES.pop(target, None)
            if target == "global":
                _THROTTLES.clear()
            _mirror_throttle_to_redis(target, None, redis_client=redis_client)
            return {"active": False, "agent_target": target, "action": rate_limit_action}
        raw_cooldown = _DEFAULT_COOLDOWN_SECONDS if cooldown_seconds is None else float(cooldown_seconds)
        if isinstance(metadata, dict) and metadata.get("retry_after_seconds") is not None:
            try:
                raw_cooldown = max(raw_cooldown, float(metadata["retry_after_seconds"]))
            except (TypeError, ValueError):
                pass
        bounded_cooldown = max(1.0, min(_MAX_COOLDOWN_SECONDS, raw_cooldown))
        entry: dict[str, Any] = {
            "agent_target": target,
            "action": str(rate_limit_action or "throttle"),
            "max_workers": cap,
            "until": ts + bounded_cooldown,
            "cooldown_seconds": bounded_cooldown,
            "metadata": dict(metadata or {}),
        }
        _THROTTLES[target] = entry
        _mirror_throttle_to_redis(target, entry, redis_client=redis_client)
        return {"active": True, **entry}


async def sync_throttles_from_redis(
    redis_client: Any = None,
    *,
    targets: tuple[str, ...] = ("global",),
) -> int:
    """Pull active cross-replica throttle entries from Redis into local cache."""
    client = redis_client if redis_client is not None else _REDIS_CLIENT
    if client is None:
        return 0
    synced = 0
    now_mono = time.monotonic()
    now_wall = time.time()
    for target in dict.fromkeys(("global", *targets)):
        raw = await _read_redis_key(client, f"{_REDIS_KEY_PREFIX}{target}")
        if not raw:
            continue
        if _apply_redis_throttle_payload(target, raw, now_mono=now_mono, now_wall=now_wall):
            synced += 1
    return synced


async def _read_redis_key(client: Any, key: str) -> str | None:
    try:
        res = client.get(key)
        if inspect.isawaitable(res):
            res = await res
        if isinstance(res, bytes):
            return res.decode("utf-8", errors="replace")
        return str(res) if res else None
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("broker_throttle Redis read failed for %s: %s", key, exc)
        return None


def _apply_redis_throttle_payload(
    target: str,
    raw: str,
    *,
    now_mono: float,
    now_wall: float,
) -> bool:
    try:
        parsed = json.loads(raw)
    except ValueError:
        return False
    if not isinstance(parsed, dict):
        return False
    remaining = max(0.0, float(parsed.get("expires_at") or 0.0) - now_wall)
    if remaining <= 0.0:
        return False
    entry: dict[str, Any] = {
        "agent_target": target,
        "action": str(parsed.get("action") or "throttle"),
        "max_workers": max(1, int(parsed.get("max_workers") or 1)),
        "until": now_mono + min(_MAX_COOLDOWN_SECONDS, remaining),
        "cooldown_seconds": min(_MAX_COOLDOWN_SECONDS, remaining),
        "metadata": parsed.get("metadata") if isinstance(parsed.get("metadata"), dict) else {},
    }
    with _LOCK:
        _THROTTLES[target] = entry
    return True


def _prune_expired(ts: float) -> None:
    expired = [key for key, entry in _THROTTLES.items() if float(entry.get("until") or 0.0) <= ts]
    for key in expired:
        _THROTTLES.pop(key, None)


def _prune_provider_window(events: deque[tuple[float, int]], cutoff: float) -> None:
    while events and events[0][0] <= cutoff:
        events.popleft()


def _provider_limits(
    provider: str,
    rpm_limit: int | None,
    tpm_limit: int | None,
) -> tuple[int, int]:
    prefix = str(provider or "default").strip().upper().replace("-", "_")
    eff_rpm = rpm_limit
    if eff_rpm is None:
        raw_rpm = os.getenv(f"LLM_PROVIDER_{prefix}_RPM_LIMIT", "") or os.getenv("LLM_DEFAULT_RPM_LIMIT", "0")
        eff_rpm = max(0, int(raw_rpm or 0))
    eff_tpm = tpm_limit
    if eff_tpm is None:
        raw_tpm = os.getenv(f"LLM_PROVIDER_{prefix}_TPM_LIMIT", "") or os.getenv("LLM_DEFAULT_TPM_LIMIT", "0")
        eff_tpm = max(0, int(raw_tpm or 0))
    return max(0, eff_rpm), max(0, eff_tpm)


def record_provider_usage(
    provider: str,
    *,
    tokens: int = 0,
    rpm_limit: int | None = None,
    tpm_limit: int | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Record a provider request/token count and apply soft throttle if RPM/TPM exceeded."""
    ts = float(now if now is not None else time.monotonic())
    key = str(provider or "default").strip().lower() or "default"
    eff_rpm, eff_tpm = _provider_limits(key, rpm_limit, tpm_limit)
    with _LOCK:
        events = _PROVIDER_USAGE.setdefault(key, deque())
        _prune_provider_window(events, ts - _WINDOW_SECONDS)
        events.append((ts, max(0, int(tokens or 0))))
        rpm = len(events)
        tpm = sum(tok for _, tok in events)
    throttled = (eff_rpm > 0 and rpm >= eff_rpm) or (eff_tpm > 0 and tpm >= eff_tpm)
    if throttled:
        record_rho_throttle(
            rate_limit_action="soft_throttle",
            agent_target=f"provider:{key}",
            cooldown_seconds=15.0,
            metadata={"rpm": rpm, "tpm": tpm, "rpm_limit": eff_rpm, "tpm_limit": eff_tpm},
            now=ts,
        )
    return {
        "provider": key,
        "rpm": rpm,
        "tpm": tpm,
        "rpm_limit": eff_rpm,
        "tpm_limit": eff_tpm,
        "throttled": throttled,
    }


def check_provider_rate_budget(
    provider: str,
    *,
    estimated_tokens: int = 0,
    rpm_limit: int | None = None,
    tpm_limit: int | None = None,
    now: float | None = None,
) -> bool:
    """Return True when the provider is within its rolling 60s RPM/TPM budget."""
    ts = float(now if now is not None else time.monotonic())
    key = str(provider or "default").strip().lower() or "default"
    eff_rpm, eff_tpm = _provider_limits(key, rpm_limit, tpm_limit)
    with _LOCK:
        events = _PROVIDER_USAGE.get(key)
        if not events:
            return True
        _prune_provider_window(events, ts - _WINDOW_SECONDS)
        rpm = len(events)
        tpm = sum(tok for _, tok in events)
    if eff_rpm > 0 and (rpm + 1) > eff_rpm:
        return False
    if eff_tpm > 0 and (tpm + max(0, int(estimated_tokens or 0))) > eff_tpm:
        return False
    return True


def effective_parallel_workers(
    requested_workers: int,
    *,
    agent_target: str = "global",
    now: float | None = None,
) -> int:
    """Return the effective parallel slice worker count under active Rho throttles."""
    base = max(1, int(requested_workers or 1))
    ts = float(now if now is not None else time.monotonic())
    target = str(agent_target or "global").strip() or "global"
    with _LOCK:
        _prune_expired(ts)
        effective = base
        for key in ("global", target):
            entry = _THROTTLES.get(key)
            if entry is not None:
                effective = min(effective, max(1, int(entry.get("max_workers") or 1)))
        return effective


def get_throttle_snapshot(*, now: float | None = None) -> dict[str, Any]:
    """Return active Protocol Rho throttle entries and provider usage for diagnostics."""
    ts = float(now if now is not None else time.monotonic())
    with _LOCK:
        _prune_expired(ts)
        active_entries = [
            {
                "agent_target": key,
                "action": entry["action"],
                "max_workers": entry["max_workers"],
                "remaining_seconds": round(max(0.0, float(entry["until"]) - ts), 2),
            }
            for key, entry in sorted(_THROTTLES.items())
        ]
        provider_rates: dict[str, dict[str, int]] = {}
        for prov, events in sorted(_PROVIDER_USAGE.items()):
            _prune_provider_window(events, ts - _WINDOW_SECONDS)
            provider_rates[prov] = {
                "rpm": len(events),
                "tpm": sum(tok for _, tok in events),
            }
    return {
        "throttled": bool(active_entries),
        "entries": active_entries,
        "provider_rates": provider_rates,
        "redis_backed": _REDIS_CLIENT is not None,
    }


def reset_throttle_state() -> None:
    """Clear all in-memory throttle and provider-rate state (for tests)."""
    global _REDIS_CLIENT
    with _LOCK:
        _THROTTLES.clear()
        _PROVIDER_USAGE.clear()
        _REDIS_CLIENT = None
