"""In-process Protocol Rho throttle state managed by AGENT-03-BROKER.

When outbound provider calls hit HTTP 429 or the Protocol Bus ``rho`` consumer
receives a rate-limit directive, this module temporarily scales down parallel
DAG-wave slice concurrency so the fleet backs off smoothly instead of
amplifying provider rate limits.
"""

from __future__ import annotations

import threading
import time
from typing import Any

_LOCK = threading.Lock()
_DEFAULT_COOLDOWN_SECONDS = 30.0
_MAX_COOLDOWN_SECONDS = 180.0

# Keyed by normalized agent_target (or "global"); values are {"until": float, "action": str, "max_workers": int, "metadata": dict}
_THROTTLES: dict[str, dict[str, Any]] = {}


def _action_to_worker_cap(action: str) -> int | None:
    normalized = str(action or "").strip().lower()
    if normalized in {"pause", "halt", "circuit_open", "quota_exhausted", "backoff_hard"}:
        return 1
    if normalized in {"throttle", "backoff", "rate_limit", "rate_limited", "slow_down", "429"}:
        return 1
    if normalized in {"degrade", "reduce_concurrency", "soft_throttle"}:
        return 2
    if normalized in {"resume", "clear", "ok", "normal"}:
        return None
    return 1


def record_rho_throttle(
    *,
    rate_limit_action: str,
    agent_target: str = "global",
    cooldown_seconds: float | None = None,
    metadata: dict[str, Any] | None = None,
    now: float | None = None,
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
            return {"active": False, "agent_target": target, "action": rate_limit_action}
        raw_cooldown = _DEFAULT_COOLDOWN_SECONDS if cooldown_seconds is None else float(cooldown_seconds)
        if isinstance(metadata, dict) and metadata.get("retry_after_seconds") is not None:
            try:
                raw_cooldown = max(raw_cooldown, float(metadata["retry_after_seconds"]))
            except (TypeError, ValueError):
                pass
        bounded_cooldown = max(1.0, min(_MAX_COOLDOWN_SECONDS, raw_cooldown))
        entry = {
            "agent_target": target,
            "action": str(rate_limit_action or "throttle"),
            "max_workers": cap,
            "until": ts + bounded_cooldown,
            "cooldown_seconds": bounded_cooldown,
            "metadata": dict(metadata or {}),
        }
        _THROTTLES[target] = entry
        return {"active": True, **entry}


def _prune_expired(ts: float) -> None:
    expired = [key for key, entry in _THROTTLES.items() if float(entry.get("until") or 0.0) <= ts]
    for key in expired:
        _THROTTLES.pop(key, None)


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
    """Return active Protocol Rho throttle entries for diagnostics."""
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
    return {"throttled": bool(active_entries), "entries": active_entries}


def reset_throttle_state() -> None:
    """Clear all in-memory throttle state (for tests)."""
    with _LOCK:
        _THROTTLES.clear()
