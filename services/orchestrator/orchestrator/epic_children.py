"""Component progress rules for Multi-Department Epics: who is finished, blocked, or next."""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Callable
from typing import Any

from . import storage, storage_epics
from .mission_attention import mission_is_blocked
from .models import MissionState

_NOT_STARTED = frozenset({"pending", "invalidated"})
_ACTIVE = frozenset({"queued", "running"})
SPAWNABLE_EPIC_STATES = frozenset({"IN_PROGRESS", "BLOCKED"})

CollectFn = Callable[[Any, dict[str, Any]], tuple[dict[str, str], bool, dict[str, Any]]]


class EpicNotReadyError(ValueError):
    """The epic still has components that have not finished building."""


def child_mission_id(epic: dict[str, Any], comp: dict[str, Any]) -> str:
    """Return the same ID for a repeated launch, and a new one after a component is rebuilt."""
    seed = "\n".join(
        str(part or "")
        for part in (
            epic["epic_id"],
            comp["component_id"],
            epic["contract_digest"],
            comp.get("child_mission_id"),
        )
    )
    return f"mission-{hashlib.sha256(seed.encode()).hexdigest()[:20]}"


def _component_dep_ids(comp: dict[str, Any]) -> list[str]:
    return [
        str(d.get("component_id") if isinstance(d, dict) else d).strip()
        for d in (comp.get("depends_on") or [])
        if str(d.get("component_id") if isinstance(d, dict) else d).strip()
    ]


def _resolve_epic_spawn_outcome(
    components: list[dict[str, Any]],
    spawned_ids: list[str],
    budget_blocked_ids: list[str],
) -> tuple[str, dict[str, Any]]:
    meta: dict[str, Any] = {"last_spawned_missions": spawned_ids}
    if budget_blocked_ids:
        meta["budget_blocked_components"] = budget_blocked_ids
    if spawned_ids:
        return "IN_PROGRESS", meta
    has_active = any(
        str(c.get("status") or "") in _ACTIVE
        for c in components
    )
    if has_active:
        return "IN_PROGRESS", meta
    by_id = {str(c["component_id"]): c for c in components}
    failing_deps = sorted(
        {
            dep_id
            for c in components
            if c.get("status") in {"pending", "invalidated"}
            for dep_id in _component_dep_ids(c)
            if by_id.get(dep_id, {}).get("status") in {"blocked", "failed"}
            or by_id.get(dep_id, {}).get("unit_passed") is False
            and by_id.get(dep_id, {}).get("status") not in {"pending", "invalidated"}
        }
    )
    blocked_self = sorted(
        str(c["component_id"])
        for c in components
        if c.get("status") in {"blocked", "failed"}
    )
    all_failing = sorted(set(failing_deps) | set(blocked_self))
    if all_failing or budget_blocked_ids:
        meta["blocking_dependency_ids"] = all_failing
        meta["block_reason"] = (
            "budget_cap_exceeded" if budget_blocked_ids and not all_failing else "upstream_dependency_blocked"
        )
        return "BLOCKED", meta
    return "IN_PROGRESS", meta


def _committed_epic_spend_usd(components: list[dict[str, Any]]) -> float:
    return sum(
        float(c.get("reserved_usd") or c.get("estimated_usd") or 0.0)
        for c in components
        if c.get("child_mission_id") or str(c.get("status") or "") in _ACTIVE | {"verified"}
    )


def unfinished_component_ids(components: list[dict[str, Any]]) -> list[str]:
    """Return components that have not started or are still building."""
    return sorted(
        str(c["component_id"])
        for c in components
        if str(c.get("status") or "pending") in _NOT_STARTED | _ACTIVE
    )


def _observe_component(settings: Any, comp: dict[str, Any], collect: CollectFn) -> tuple[str, bool]:
    mission = storage.fetch_mission(settings, str(comp["child_mission_id"]))
    if mission is None:
        return "blocked", False
    if mission.state == MissionState.complete:
        _files, unit_ok, _ownership = collect(settings, comp)
        return ("verified" if unit_ok else "blocked"), unit_ok
    if mission.state == MissionState.failed or mission_is_blocked(mission):
        return "blocked", False
    return ("queued" if mission.state == MissionState.queued else "running"), False


async def save_component(
    settings: Any, epic_id: str, comp: dict[str, Any], **changes: Any
) -> None:
    """Write *comp* back with *changes*, keeping its other stored values."""
    fields: dict[str, Any] = {
        "component_id": str(comp["component_id"]),
        "title": str(comp["title"]),
        "target_language": str(comp["target_language"]),
        "subpath": str(comp["subpath"]),
        "depends_on": list(comp.get("depends_on") or []),
        "estimated_usd": float(comp.get("estimated_usd") or 0.0),
        "reserved_usd": float(comp.get("reserved_usd") or 0.0),
        "status": str(comp.get("status") or "pending"),
        "unit_passed": bool(comp.get("unit_passed")),
        **changes,
    }
    await asyncio.to_thread(
        storage_epics.upsert_epic_component, settings, epic_id=epic_id, **fields
    )


async def reconcile_epic_components(
    settings: Any, epic: dict[str, Any], collect: CollectFn
) -> list[dict[str, Any]]:
    """Update each launched component from its mission's real state."""
    digest = str(epic.get("contract_digest") or "")
    refreshed: list[dict[str, Any]] = []
    for comp in epic.get("components") or []:
        if not comp.get("child_mission_id") or str(comp.get("status")) in _NOT_STARTED:
            refreshed.append(comp)
            continue
        status, unit_ok = await asyncio.to_thread(_observe_component, settings, comp, collect)
        if (status, unit_ok) != (str(comp.get("status")), bool(comp.get("unit_passed"))):
            changes: dict[str, Any] = {"status": status, "unit_passed": unit_ok}
            if unit_ok:
                changes["output_revision"] = digest
            await save_component(settings, str(epic["epic_id"]), comp, **changes)
            comp = {**comp, **changes}
        refreshed.append(comp)
    return refreshed


__all__ = [
    "EpicNotReadyError",
    "SPAWNABLE_EPIC_STATES",
    "child_mission_id",
    "reconcile_epic_components",
    "save_component",
    "unfinished_component_ids",
]
