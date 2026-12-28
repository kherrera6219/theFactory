"""Keep a single owner for each mission across intake, retries and recovery."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import FastAPI

from shared_runtime.distributed_lock import (
    LeaseHandle,
    acquire_distributed_lease,
    renew_distributed_lease,
)

from . import mission_vault as _mission_vault
from . import storage
from .mission_attention import is_system_mission, mission_is_blocked
from .mission_vault import vault_key
from .models import MissionRecord, MissionState

LOGGER = logging.getLogger(__name__)
LEASE_SECONDS = 30
_RENEW_SECONDS = LEASE_SECONDS / 3
_Advance = Callable[[FastAPI, str], Coroutine[Any, Any, None]]
_INACTIVE = {MissionState.intake, MissionState.clarifying, MissionState.complete, MissionState.failed}
_RESUME_EVENTS = {
    "MISSION_SPEND_CAP_APPROVED", "MISSION_QC_REPAIR_RESUMED", "MISSION_QC_DECISION_APPLIED",
}


def requires_redis(settings: Any) -> bool:
    return str(getattr(settings, "environment", "")).strip().lower() in {
        "prod", "production", "staging",
    }


def can_resume(mission: MissionRecord) -> bool:
    """A durable hold is not an orphan, even if no replica owns it."""
    if mission.state in _INACTIVE or is_system_mission(mission.mission_id):
        return False
    metadata = mission.metadata or {}
    event = metadata.get("last_chain_event_type")
    if mission_is_blocked(mission) or event in ("MISSION_SLICE_PAUSED", "MISSION_SLICE_REGRESSED"):
        return False
    if any(metadata.get(k) for k in ("slice_paused", "generation_degraded_blocked", "spend_cap_hit")):
        return False
    spend = metadata.get("spend_cap")
    if isinstance(spend, dict) and spend.get("state") == "pause":
        return False
    resolution = metadata.get("qc_blocker_resolution")
    if isinstance(resolution, dict) and resolution.get("awaiting_user_decision"):
        return False
    # Explicit continuation routes append an event but retain the previous block flag.
    return not metadata.get("completion_blocked") or event in _RESUME_EVENTS


async def _advance_if_current(app: FastAPI, mission_id: str, advance: _Advance) -> None:
    # The recovery scan can read a lagging replica. Recheck the primary *after*
    # acquisition in case the previous owner completed or parked the mission.
    current = await asyncio.to_thread(storage.fetch_mission, app.state.settings, mission_id)
    if current is not None and can_resume(current):
        await advance(app, mission_id)


async def _renew(client: Any, lease: LeaseHandle) -> bool:
    try:
        async with asyncio.timeout(_RENEW_SECONDS):
            return await renew_distributed_lease(client, lease, LEASE_SECONDS)
    except TimeoutError:
        return False


async def _supervise(
    client: Any, lease: LeaseHandle, work: asyncio.Task[None], acquired_at: float
) -> None:
    """Stop and join the runner before releasing or handing over ownership."""
    clock = asyncio.get_running_loop().time
    try:
        while not work.done():
            remaining = acquired_at + _RENEW_SECONDS - clock()
            done, _ = await asyncio.wait({work}, timeout=max(0.0, remaining))
            if done:
                break
            started = clock()
            if started >= acquired_at + LEASE_SECONDS or not await _renew(client, lease):
                LOGGER.warning("Lost mission lease %s; cancelling lifecycle", lease.name)
                return
            acquired_at = started
        await work
    finally:
        if not work.done():
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)


async def run_owned_lifecycle(app: FastAPI, mission_id: str, advance: _Advance) -> None:
    """Never run unowned after Redis contention, a timeout or a Redis error."""
    settings = app.state.settings
    client = getattr(app.state, "redis", None)
    # Hash the entire ID so sanitizing/truncating the lock name cannot alias two IDs.
    name = "mission:" + hashlib.sha256(mission_id.encode()).hexdigest()
    clock = asyncio.get_running_loop().time
    started = clock()
    async with acquire_distributed_lease(
        client, name, owner_id=getattr(settings, "consumer_name", "orchestrator"),
        ttl_seconds=LEASE_SECONDS, require_redis=requires_redis(settings), issue_fence=False,
    ) as lease:
        if not lease.acquired:
            LOGGER.info("Deferred mission %s; lease not acquired (%s)", mission_id, lease.mode)
            return
        if lease.mode == "local":
            await advance(app, mission_id)
            return
        if clock() - started >= LEASE_SECONDS:
            LOGGER.warning("Mission %s lease expired during acquisition", mission_id)
            return
        work = asyncio.create_task(_advance_if_current(app, mission_id, advance))
        await _supervise(client, lease, work, started)


async def delete_mission_vault(redis_client: Any, mission_id: str) -> None:
    """Explicitly purge a mission's Redis credential vault on terminal state."""
    if redis_client is None or not mission_id:
        return
    try:
        delete_fn = getattr(_mission_vault, "delete_vault", None)
        if callable(delete_fn):
            await delete_fn(redis_client, mission_id)
            return
        await redis_client.delete(vault_key(mission_id))
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("mission vault delete failed for %s: %s", mission_id, type(exc).__name__)


async def publish_terminal_mission_marker(redis_client: Any, mission_id: str) -> None:
    """Mark a mission terminal locally, clear its spend policy, and set a Redis marker."""
    try:
        from .llm_cost_ledger import clear_mission_spend_policy
        from .llm_delegation.config import mark_mission_terminal

        mark_mission_terminal(mission_id)
        clear_mission_spend_policy(mission_id)
    except Exception:  # noqa: BLE001
        LOGGER.debug("terminal spend/state cleanup skipped for %s", mission_id, exc_info=True)
    if redis_client is None or not mission_id:
        return
    try:
        await redis_client.set(f"factory:terminal:{mission_id}", "1", ex=3600)
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("failed to publish Redis terminal marker for %s: %s", mission_id, exc)


def resolve_mission_data_classification(mission: MissionRecord | None) -> str:
    """Extract canonical data classification from a mission record or its metadata."""
    if mission is None:
        return ""
    if mission.data_classification is not None:
        return str(
            getattr(mission.data_classification, "value", mission.data_classification)
        ).strip()
    meta = mission.metadata if isinstance(mission.metadata, dict) else {}
    raw = meta.get("data_classification") or meta.get("__data_classification__") or ""
    return str(raw).strip()


async def cleanup_terminal_mission_runtime(
    app: FastAPI,
    settings: Any,
    mission_id: str,
) -> None:
    """If the mission reached a terminal state, purge its vault and spend policy."""
    try:
        final_mission = await asyncio.to_thread(storage.fetch_mission, settings, mission_id)
        if final_mission is not None and final_mission.state in {
            MissionState.complete,
            MissionState.failed,
        }:
            redis_client = getattr(app.state, "redis", None)
            await publish_terminal_mission_marker(redis_client, mission_id)
            await delete_mission_vault(redis_client, mission_id)
    except Exception:  # noqa: BLE001
        LOGGER.debug("terminal mission cleanup check skipped for %s", mission_id, exc_info=True)
