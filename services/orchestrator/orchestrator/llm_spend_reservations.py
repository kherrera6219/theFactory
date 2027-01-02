"""Per-mission spend reservation state machine and durable DB bridge.

Extracted from ``llm_cost_ledger`` so the cost ledger stays compact while
preserving backward-compatible re-exports and monkeypatch targets on
``orchestrator.llm_cost_ledger``.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import sys
import weakref
from typing import Any

from . import storage_core
from .spend_reservations_db import (
    mark_spend_reservation_ambiguous,
    release_spend_reservation,
    reserve_spend_durable,
    settle_spend_reservation,
)

LOGGER = logging.getLogger(__name__)

_TRUTHY_FLAG_VALUES = frozenset({"1", "true", "yes", "on"})

_SPEND_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]] = (
    weakref.WeakKeyDictionary()
)
_FALLBACK_SPEND_LOCKS: dict[str, asyncio.Lock] = {}
_INFLIGHT_RESERVATIONS: dict[str, dict[str, float]] = {}
_MISSION_SPEND_POLICIES: dict[str, dict[str, Any]] = {}


def _ledger_attr(name: str, default: Any) -> Any:
    """Resolve *name* via ``orchestrator.llm_cost_ledger`` when loaded so monkeypatches apply."""
    ledger_mod = sys.modules.get(f"{__package__}.llm_cost_ledger") if __package__ else None
    if ledger_mod is not None and hasattr(ledger_mod, name):
        return getattr(ledger_mod, name)
    return default


def _resolve_settings(settings: Any) -> Any:
    """Return *settings*, falling back to ``current_settings`` context var when omitted."""
    if settings is not None:
        return settings
    try:
        from .llm_delegation.config import current_settings  # noqa: PLC0415

        return current_settings.get()
    except Exception:  # noqa: BLE001
        return None


def _can_call_durable_db(settings: Any) -> bool:
    """Return True when DB-backed reservation calls have settings or an active pool."""
    return settings is not None or storage_core._pool is not None


def _coerce_finite_non_negative(value: Any) -> float | None:
    """Convert *value* to a finite non-negative float, or ``None`` if invalid/non-finite."""
    if isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return max(0.0, num)


def _get_spend_lock(mission_id: str = "__global__") -> asyncio.Lock:
    """Return a loop- and mission-scoped asyncio.Lock (eliminating cross-mission contention)."""
    key = str(mission_id or "__global__").strip() or "__global__"
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        lock = _FALLBACK_SPEND_LOCKS.get(key)
        if lock is None:
            lock = asyncio.Lock()
            _FALLBACK_SPEND_LOCKS[key] = lock
        return lock
    loop_locks = _SPEND_LOCKS.get(loop)
    if loop_locks is None:
        loop_locks = {}
        _SPEND_LOCKS[loop] = loop_locks
    lock = loop_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        loop_locks[key] = lock
    return lock


def register_mission_spend_policy(
    mission_id: str,
    *,
    cap_usd: float | None,
    policy: str = "pause",
    operator_override: bool = False,
) -> None:
    """Register active spend policy/cap so outbound provider calls reserve atomically."""
    mid = str(mission_id or "").strip()
    if not mid:
        return
    _MISSION_SPEND_POLICIES[mid] = {
        "cap_usd": float(cap_usd) if cap_usd is not None else None,
        "policy": str(policy or "pause").strip().lower() or "pause",
        "operator_override": bool(operator_override),
    }


def clear_mission_spend_policy(mission_id: str) -> None:
    """Clear registered spend policy and any residual reservations for *mission_id*."""
    mid = str(mission_id or "").strip()
    if not mid:
        return
    _MISSION_SPEND_POLICIES.pop(mid, None)
    _INFLIGHT_RESERVATIONS.pop(mid, None)
    fallback_lock = _FALLBACK_SPEND_LOCKS.get(mid)
    if fallback_lock is not None and not fallback_lock.locked():
        _FALLBACK_SPEND_LOCKS.pop(mid, None)
    try:
        loop = asyncio.get_running_loop()
        loop_locks = _SPEND_LOCKS.get(loop)
        if loop_locks is not None:
            active_lock = loop_locks.get(mid)
            if active_lock is not None and not active_lock.locked():
                loop_locks.pop(mid, None)
    except RuntimeError:
        pass


def has_mission_spend_policy(mission_id: str) -> bool:
    """Return True when *mission_id* has an active registered spend policy."""
    return str(mission_id or "").strip() in _MISSION_SPEND_POLICIES


def get_mission_spend_cap_block(mission_id: str) -> dict[str, Any] | None:
    """Return details if an outbound call for *mission_id* was blocked by spend_cap_exceeded."""
    policy_info = _MISSION_SPEND_POLICIES.get(str(mission_id or "").strip())
    if not isinstance(policy_info, dict) or not policy_info.get("spend_cap_exceeded"):
        return None
    return {
        "cap_usd": policy_info.get("last_cap_usd", policy_info.get("cap_usd")),
        "actual_usd": policy_info.get("last_actual_usd"),
        "projected_usd": policy_info.get("last_projected_usd"),
        "policy": policy_info.get("policy", "pause"),
    }


def _durable_reservations_enabled(settings: Any) -> bool:
    """Return True when write-ahead durable spend reservations are enabled."""
    configured = getattr(settings, "durable_spend_reservations_enabled", None)
    if isinstance(configured, bool):
        return configured
    if isinstance(configured, int):
        return configured == 1
    if isinstance(configured, str) and configured.strip():
        return configured.strip().lower() in _TRUTHY_FLAG_VALUES
    return os.getenv("DURABLE_SPEND_RESERVATIONS_ENABLED", "").strip().lower() in _TRUTHY_FLAG_VALUES


def _policy_allows_bypass(policy_info: dict[str, Any]) -> bool:
    cap = policy_info.get("cap_usd")
    return (
        cap is None
        or bool(policy_info.get("operator_override"))
        or str(policy_info.get("policy") or "pause").lower() == "continue"
    )


async def _try_reserve_durable(
    *,
    settings: Any,
    mission_id: str,
    reservation_id: str,
    estimate: float,
    latest_policy: dict[str, Any],
) -> tuple[bool, str]:
    cap_value = _coerce_finite_non_negative(latest_policy["cap_usd"])
    if cap_value is None:
        return False, "invalid_cap"
    reserve_fn = _ledger_attr("reserve_spend_durable", reserve_spend_durable)
    try:
        allowed, reason = await asyncio.to_thread(
            reserve_fn,
            settings,
            mission_id=mission_id,
            request_id=reservation_id,
            estimated_usd=estimate,
            cap_usd=cap_value,
        )
    except Exception:  # noqa: BLE001
        return False, "ledger_unavailable"
    if not allowed and reason == "spend_cap_exceeded":
        latest_policy["spend_cap_exceeded"] = True
        latest_policy["last_cap_usd"] = cap_value
    return bool(allowed), str(reason)


def _pop_inflight_reservation(mission_id: str, reservation_id: str) -> bool:
    inflight_map = _INFLIGHT_RESERVATIONS.get(mission_id)
    if not inflight_map or reservation_id not in inflight_map:
        return False
    inflight_map.pop(reservation_id, None)
    if not inflight_map:
        _INFLIGHT_RESERVATIONS.pop(mission_id, None)
    return True


async def try_reserve_mission_spend(
    *,
    settings: Any,
    mission_id: str,
    estimated_usd: float,
    reservation_id: str,
) -> tuple[bool, str]:
    """Atomically reserve worst-case call cost against the active mission spend cap."""
    mid = str(mission_id or "").strip()
    policy_info = _MISSION_SPEND_POLICIES.get(mid)
    if not mid or not isinstance(policy_info, dict) or _policy_allows_bypass(policy_info):
        return True, "ok"

    estimate = _coerce_finite_non_negative(estimated_usd)
    if estimate is None:
        return False, "invalid_estimate"

    async with _get_spend_lock(mid):
        latest_policy = _MISSION_SPEND_POLICIES.get(mid) or policy_info
        if _policy_allows_bypass(latest_policy):
            return True, "ok"
        durable_check = _ledger_attr("_durable_reservations_enabled", _durable_reservations_enabled)
        if durable_check(settings):
            return await _try_reserve_durable(
                settings=settings,
                mission_id=mid,
                reservation_id=reservation_id,
                estimate=estimate,
                latest_policy=latest_policy,
            )
        fetch_actual = _ledger_attr("_fetch_actual_mission_spend", None)
        if not callable(fetch_actual):
            return False, "ledger_unavailable"
        try:
            actual = await fetch_actual(settings, mid)
        except Exception:  # noqa: BLE001
            return False, "ledger_unavailable"
        if actual is None:
            return False, "ledger_unavailable"
        latest_cap = _coerce_finite_non_negative(latest_policy["cap_usd"])
        if latest_cap is None:
            return False, "invalid_cap"
        inflight_map = _INFLIGHT_RESERVATIONS.setdefault(mid, {})
        inflight_total = sum(v for k, v in inflight_map.items() if k != reservation_id)
        projected = float(actual) + inflight_total + estimate
        if projected > latest_cap:
            latest_policy["spend_cap_exceeded"] = True
            latest_policy["last_actual_usd"] = float(actual)
            latest_policy["last_projected_usd"] = float(projected)
            latest_policy["last_cap_usd"] = latest_cap
            return False, "spend_cap_exceeded"
        inflight_map[reservation_id] = estimate
        return True, "reserved"


async def release_mission_spend_reservation(
    mission_id: str,
    reservation_id: str,
    *,
    settings: Any = None,
) -> None:
    """Idempotently release an in-flight spend reservation after call completion or error."""
    mid = str(mission_id or "").strip()
    if not mid:
        return
    active_settings = _resolve_settings(settings)
    durable_check = _ledger_attr("_durable_reservations_enabled", _durable_reservations_enabled)
    release_fn = _ledger_attr("release_spend_reservation", release_spend_reservation)
    async with _get_spend_lock(mid):
        if durable_check(active_settings):
            if _can_call_durable_db(active_settings):
                await asyncio.to_thread(
                    release_fn,
                    active_settings,
                    mission_id=mid,
                    request_id=reservation_id,
                )
            else:
                LOGGER.warning(
                    "durable spend reservation release skipped: settings unavailable (mission=%s request=%s)",
                    mid,
                    reservation_id,
                )
        _pop_inflight_reservation(mid, reservation_id)


async def settle_mission_spend_reservation(
    mission_id: str,
    reservation_id: str,
    *,
    actual_usd: float,
    settings: Any = None,
) -> bool:
    """Settle an in-flight spend reservation with its actual cost."""
    safe_actual = _coerce_finite_non_negative(actual_usd)
    if safe_actual is None:
        raise ValueError("actual_usd must be finite")
    mid = str(mission_id or "").strip()
    if not mid:
        return False
    active_settings = _resolve_settings(settings)
    durable_check = _ledger_attr("_durable_reservations_enabled", _durable_reservations_enabled)
    settle_fn = _ledger_attr("settle_spend_reservation", settle_spend_reservation)
    async with _get_spend_lock(mid):
        settled = False
        if durable_check(active_settings):
            if _can_call_durable_db(active_settings):
                settled = bool(
                    await asyncio.to_thread(
                        settle_fn,
                        active_settings,
                        mission_id=mid,
                        request_id=reservation_id,
                        actual_usd=safe_actual,
                    )
                )
            else:
                LOGGER.warning(
                    "durable spend reservation settle skipped: settings unavailable (mission=%s request=%s)",
                    mid,
                    reservation_id,
                )
        removed_mem = _pop_inflight_reservation(mid, reservation_id)
        return settled or removed_mem


async def mark_mission_spend_ambiguous(
    mission_id: str,
    reservation_id: str,
    *,
    reason: str = "",
    settings: Any = None,
) -> bool:
    """Mark an in-flight spend reservation as ambiguous (never auto-retried)."""
    mid = str(mission_id or "").strip()
    if not mid:
        return False
    active_settings = _resolve_settings(settings)
    durable_check = _ledger_attr("_durable_reservations_enabled", _durable_reservations_enabled)
    ambiguous_fn = _ledger_attr("mark_spend_reservation_ambiguous", mark_spend_reservation_ambiguous)
    async with _get_spend_lock(mid):
        if durable_check(active_settings):
            if _can_call_durable_db(active_settings):
                return bool(
                    await asyncio.to_thread(
                        ambiguous_fn,
                        active_settings,
                        mission_id=mid,
                        request_id=reservation_id,
                        reason=reason,
                    )
                )
            LOGGER.warning(
                "durable spend reservation ambiguous mark skipped: settings unavailable (mission=%s request=%s)",
                mid,
                reservation_id,
            )
        return False
