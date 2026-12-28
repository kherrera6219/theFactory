"""Regression tests for staggered startup, failover, and durable operator holds."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from orchestrator import lifecycle_ownership as ownership
from orchestrator import lifecycle_recovery as recovery
from orchestrator import main, runtime, storage
from orchestrator.models import MissionRecord, MissionState


class LeaseRedis:
    """Model token-checked Redis operations, including forced expiry or takeover."""

    def __init__(self):
        self.keys = {}
        self.renewed = asyncio.Event()

    async def set(self, key, value, *, nx, ex):
        assert nx and ex > 0
        if key in self.keys:
            return False
        self.keys[key] = value
        return True

    async def eval(self, script, _count, key, token, *args):
        if self.keys.get(key) != token:
            return 0
        if "expire" in script:
            assert int(args[0]) > 0
            self.renewed.set()
        else:
            del self.keys[key]
        return 1


def _app(client, name="worker-a", environment="production"):
    return SimpleNamespace(state=SimpleNamespace(
        redis=client, lifecycle_tasks={}, protocol_ready=True,
        settings=SimpleNamespace(auto_transition_enabled=True, consumer_name=name,
                                 environment=environment),
    ))


def _row(state=MissionState.queued, **metadata):
    return MissionRecord(mission_id="example", prompt="Build API", state=state,
                         created_at="2026-12-26T00:00:00Z", metadata=metadata)


@pytest.fixture
def active(monkeypatch):
    row = _row()
    monkeypatch.setattr(main, "_initialize_app_state", lambda _app: None)
    monkeypatch.setattr(recovery, "ensure_runtime_ready", AsyncMock(return_value=(True, True)))
    monkeypatch.setattr(storage, "list_missions_in_states", lambda *_: [row])
    monkeypatch.setattr(storage, "fetch_mission", lambda *_: row)
    return row


@pytest.mark.asyncio
async def test_staggered_recovery_keeps_one_runner_until_release(monkeypatch, active):
    redis = LeaseRedis()
    a, b = _app(redis), _app(redis, "worker-b")
    started, finish = asyncio.Event(), asyncio.Event()
    owners = []

    async def work(app, _mission_id):
        owners.append(app.state.settings.consumer_name)
        started.set()
        await finish.wait()

    monkeypatch.setattr(runtime, "advance_mission_lifecycle", work)
    monkeypatch.setattr(ownership, "_RENEW_SECONDS", 0.025)
    await recovery.lifecycle_recovery_loop(a)
    first = a.state.lifecycle_tasks[active.mission_id]
    await asyncio.wait_for(started.wait(), 2)
    await asyncio.wait_for(redis.renewed.wait(), 2)
    # The global scan lease has already been released. The mission lease has not.
    await recovery.lifecycle_recovery_loop(b)
    await asyncio.wait_for(b.state.lifecycle_tasks[active.mission_id], 2)
    assert owners == ["worker-a"]
    assert not first.done()
    finish.set()
    await first
    assert not redis.keys


@pytest.mark.asyncio
async def test_lost_owner_is_cancelled_and_cannot_remove_successor(monkeypatch, active):
    redis = LeaseRedis()
    started, stopped = asyncio.Event(), asyncio.Event()

    async def work(*_):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    monkeypatch.setattr(ownership, "_RENEW_SECONDS", 0.025)
    task = asyncio.create_task(ownership.run_owned_lifecycle(_app(redis), active.mission_id, work))
    await asyncio.wait_for(started.wait(), 2)
    key = next(iter(redis.keys))
    redis.keys[key] = "new-owner"
    await asyncio.wait_for(task, 2)
    assert stopped.is_set()
    assert redis.keys[key] == "new-owner"


@pytest.mark.asyncio
async def test_monitor_takes_over_an_expired_lease_without_restart(monkeypatch, active):
    redis = LeaseRedis()
    app = _app(redis)
    entered = asyncio.Event()
    calls = []

    async def work(*_):
        calls.append(active.mission_id)
        active.state = MissionState.complete
        entered.set()

    monkeypatch.setattr(runtime, "advance_mission_lifecycle", work)
    monkeypatch.setattr(recovery, "LEASE_SECONDS", 0.025)
    # Hold the first acquisition as if its original process had died.
    original_set = redis.set
    contested = asyncio.Event()

    async def with_dead_owner(key, value, **options):
        if ":mission:" in key and not contested.is_set():
            redis.keys[key] = "dead-owner"
            contested.set()
        return await original_set(key, value, **options)

    monkeypatch.setattr(redis, "set", with_dead_owner)
    monitor = asyncio.create_task(recovery.lifecycle_recovery_loop(app, monitor=True))
    try:
        await asyncio.wait_for(contested.wait(), 2)
        assert not calls
        redis.keys.clear()  # Redis TTL elapsed.
        await asyncio.wait_for(entered.wait(), 2)
        assert calls == [active.mission_id]
    finally:
        monitor.cancel()
        with pytest.raises(asyncio.CancelledError):
            await monitor
        await asyncio.gather(*app.state.lifecycle_tasks.values())


@pytest.mark.asyncio
async def test_shutdown_joins_work_before_unlock_and_releases_on_error(monkeypatch, active):
    redis = LeaseRedis()
    started = asyncio.Event()

    async def work(*_):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            assert redis.keys

    task = asyncio.create_task(ownership.run_owned_lifecycle(_app(redis), active.mission_id, work))
    await asyncio.wait_for(started.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not redis.keys
    with pytest.raises(ValueError, match="broken"):
        await ownership.run_owned_lifecycle(_app(redis), active.mission_id,
                                            AsyncMock(side_effect=ValueError("broken")))
    assert not redis.keys


@pytest.mark.asyncio
async def test_no_local_fallback_during_outage_or_in_production(monkeypatch, active):
    work = AsyncMock()
    redis = LeaseRedis()
    monkeypatch.setattr(redis, "set", AsyncMock(side_effect=ConnectionError("offline")))
    await ownership.run_owned_lifecycle(_app(redis, environment="development"), "m", work)
    await ownership.run_owned_lifecycle(_app(None), "m", work)
    monkeypatch.setattr(recovery, "ensure_runtime_ready", AsyncMock(return_value=(False, True)))
    assert not await recovery._recover_inflight_lifecycle_tasks(_app(None))
    work.assert_not_awaited()
    local = _app(None, environment="development")
    await ownership.run_owned_lifecycle(local, "m", work)
    work.assert_awaited_once_with(local, "m")


@pytest.mark.parametrize("held", [
    _row(MissionState.complete), _row(MissionState.failed), _row(MissionState.clarifying),
    _row(slice_paused=True), _row(last_chain_event_type="MISSION_SLICE_REGRESSED"),
    _row(spend_cap_hit=True), _row(spend_cap={"state": "pause"}),
    _row(completion_blocked=True), _row(generation_degraded_blocked=True),
    _row(qc_blocker_resolution={"awaiting_user_decision": True}),
    _row(last_chain_event_type="MISSION_COMPLETION_BLOCKED"),
])
@pytest.mark.asyncio
async def test_held_work_skipped_on_scan_and_on_stale_replica(monkeypatch, active, held):
    owner = _app(LeaseRedis())
    monkeypatch.setattr(storage, "list_missions_in_states", lambda *_: [held])
    assert await recovery._recover_inflight_lifecycle_tasks(owner)
    assert not owner.state.lifecycle_tasks
    monkeypatch.setattr(storage, "fetch_mission", lambda *_: held)
    work = AsyncMock()
    await ownership.run_owned_lifecycle(owner, active.mission_id, work)
    work.assert_not_awaited()


def test_approved_resume_overrides_historical_block_flag():
    assert ownership.can_resume(_row(completion_blocked=True,
                                     last_chain_event_type="MISSION_SPEND_CAP_APPROVED"))
