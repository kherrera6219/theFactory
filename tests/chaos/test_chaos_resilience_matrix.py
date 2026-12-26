"""Deterministic, zero-external-infra chaos and fault-injection resilience matrix.

Covers all 6 Phase 6 fault domains without Docker, Redis, Postgres, or live APIs:
1. Redis outage & reconnect (jittered backoff, DLQ fail-closed xack, PEL "0" drain, XAUTOCLAIM).
2. Multi-replica split-brain protection (leader lease, single recovery, monotonic fencing token).
3. API Gateway rate-limit Redis outage failover (InMemorySlidingWindowLimiter, 429, metric).
4. PostgreSQL / PgBouncer timeout & pool failure isolation (set_config, read pool, pool cleanup).
5. LLM 429 / 5xx storm & single-probe circuit breaker recovery (half-open, quota, bounded backoff).
6. SeaweedFS / optional store timeout & shutdown isolation (bounded probes, shutdown pool close).
"""

from __future__ import annotations

import asyncio
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
for _rel in (
    "",
    "services/orchestrator",
    "services/api-gateway",
    "services/pod-worker",
):
    _path = str(ROOT / _rel) if _rel else str(ROOT)
    if _path not in sys.path:
        sys.path.insert(0, _path)

import api_gateway.main as gateway_main  # noqa: E402
import pod_worker.consumer as pod_consumer  # noqa: E402
import pod_worker.main as pod_main  # noqa: E402
import pod_worker.orchestrator_client as pod_orch_client  # noqa: E402
from api_gateway.metrics import RATE_LIMITER_FALLBACK_TOTAL  # noqa: E402
from api_gateway.proxy_helpers import InMemorySlidingWindowLimiter  # noqa: E402
from orchestrator import (  # noqa: E402
    app_lifecycle,
    lifecycle_recovery,
    milvus_store,
    neo4j_store,
    object_store,
    qdrant_store,
    storage_core,
    storage_missions,
)
from orchestrator import main as orch_main  # noqa: E402
from orchestrator.llm_delegation import health as llm_health  # noqa: E402
from orchestrator.llm_delegation import providers as llm_providers  # noqa: E402
from orchestrator.llm_delegation import providers_http as llm_http  # noqa: E402
from orchestrator.models import MissionRecord, MissionState  # noqa: E402
from orchestrator.protocol_bus_consumer import ProtocolBusConsumer  # noqa: E402

from shared_runtime import distributed_lock  # noqa: E402
from shared_runtime.redis_stream_consumer import (  # noqa: E402
    compute_backoff_with_jitter,
    read_stream_batch_once,
    reclaim_stale_entries,
)

# ---------------------------------------------------------------------------
# Shared deterministic fakes
# ---------------------------------------------------------------------------


class _FakeLeaseRedis:
    """Minimal atomic async Redis fake for distributed lease & fencing tests."""

    def __init__(self) -> None:
        self._values: dict[str, Any] = {}
        self._counters: dict[str, int] = {}
        self._expiries: dict[str, float] = {}
        self.clock = 1000.0

    def _evict_if_expired(self, key: str) -> None:
        exp = self._expiries.get(key)
        if exp is not None and self.clock >= exp:
            self._values.pop(key, None)
            self._expiries.pop(key, None)

    def advance_time(self, seconds: float) -> None:
        self.clock += seconds

    async def set(
        self,
        key: str,
        value: str,
        *,
        nx: bool = False,
        ex: int | None = None,
    ) -> bool:
        self._evict_if_expired(key)
        if nx and key in self._values:
            return False
        self._values[key] = value
        if ex is not None:
            self._expiries[key] = self.clock + ex
        return True

    async def incr(self, key: str) -> int:
        next_val = self._counters.get(key, 0) + 1
        self._counters[key] = next_val
        return next_val

    async def eval(self, script: str, numkeys: int, key: str, *args: Any) -> int:
        assert numkeys == 1
        self._evict_if_expired(key)
        token = str(args[0])
        if self._values.get(key) != token:
            return 0
        if "expire" in script:
            self._expiries[key] = self.clock + int(args[1])
            return 1
        if "del" in script:
            self._values.pop(key, None)
            self._expiries.pop(key, None)
            return 1
        raise AssertionError(f"unexpected Lua script: {script}")


class _FakeStreamRedis:
    """Async Redis Streams fake supporting outage injection, PEL drain, and XAUTOCLAIM."""

    def __init__(
        self,
        *,
        fail_reads: int = 0,
        fail_xadd: bool = False,
        fail_xautoclaim: bool = False,
        pending: list[tuple[str, dict[str, Any]]] | None = None,
        fresh: list[tuple[str, dict[str, Any]]] | None = None,
        stale_reclaim: list[tuple[str, dict[str, Any]]] | None = None,
    ) -> None:
        self.fail_reads = fail_reads
        self.fail_xadd = fail_xadd
        self.fail_xautoclaim = fail_xautoclaim
        self.pending = list(pending or [])
        self.fresh = list(fresh or [])
        self.stale_reclaim = list(stale_reclaim or [])
        self.acked: list[tuple[str, str, str]] = []
        self.dlq_entries: list[tuple[str, dict[str, Any]]] = []
        self.read_calls: list[dict[str, str]] = []
        self.groups_created: list[tuple[str, str]] = []
        self.xautoclaim_calls = 0

    async def xgroup_create(
        self, *, name: str, groupname: str, id: str = "0", mkstream: bool = True
    ) -> None:
        _ = (id, mkstream)
        self.groups_created.append((name, groupname))

    async def xreadgroup(
        self,
        *,
        groupname: str,
        consumername: str,
        streams: dict[str, str],
        count: int = 20,
        block: int | None = None,
    ) -> list[tuple[str, list[tuple[str, dict[str, Any]]]]]:
        _ = (groupname, consumername, count, block)
        self.read_calls.append(dict(streams))
        if self.fail_reads > 0:
            self.fail_reads -= 1
            raise ConnectionError("redis connection dropped mid-read")

        out: list[tuple[str, list[tuple[str, dict[str, Any]]]]] = []
        for stream_name, cursor in streams.items():
            if cursor == "0" and self.pending:
                batch = list(self.pending)
                self.pending.clear()
                out.append((stream_name, batch))
            elif cursor == ">" and self.fresh:
                batch = list(self.fresh)
                self.fresh.clear()
                out.append((stream_name, batch))
        return out

    async def xautoclaim(
        self,
        *,
        name: str,
        groupname: str,
        consumername: str,
        min_idle_time: int,
        start_id: str = "0-0",
        count: int = 10,
    ) -> tuple[str, list[tuple[str, dict[str, Any]]], list[str]]:
        _ = (name, groupname, consumername, min_idle_time, start_id, count)
        self.xautoclaim_calls += 1
        if self.fail_xautoclaim:
            raise ConnectionError("redis xautoclaim failed")
        batch = list(self.stale_reclaim)
        self.stale_reclaim.clear()
        return ("0-0", batch, [])

    async def xadd(
        self,
        stream: str,
        fields: dict[str, Any],
        *,
        maxlen: int | None = None,
        approximate: bool = True,
    ) -> str:
        _ = (maxlen, approximate)
        if self.fail_xadd:
            raise ConnectionError("redis connection dropped mid-DLQ write")
        self.dlq_entries.append((stream, dict(fields)))
        return "9-0"

    async def xack(self, stream: str, group: str, entry_id: str) -> int:
        self.acked.append((stream, group, entry_id))
        return 1


class _FakeCursor:
    def __init__(self, executed: list[tuple[str, tuple[Any, ...] | None]], row: Any = None) -> None:
        self._executed = executed
        self._row = row

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *_: Any) -> None:
        return None

    def execute(self, query: str, params: Any = None) -> None:
        self._executed.append((query, params))

    def fetchone(self) -> Any:
        return self._row


class _FakeConnection:
    def __init__(
        self,
        executed: list[tuple[str, tuple[Any, ...] | None]],
        *,
        row: Any = None,
        error: Exception | None = None,
    ) -> None:
        self._executed = executed
        self._row = row
        self._error = error

    def cursor(self) -> _FakeCursor:
        if self._error is not None:
            raise self._error
        return _FakeCursor(self._executed, row=self._row)


class _FakePool:
    def __init__(self, label: str, *, error: Exception | None = None) -> None:
        self.label = label
        self.error = error
        self.closed = False
        self.executed: list[tuple[str, tuple[Any, ...] | None]] = []

    @contextmanager
    def connection(self) -> Any:
        if self.error is not None:
            raise self.error
        yield _FakeConnection(self.executed)

    def close(self) -> None:
        self.closed = True

    def get_stats(self) -> dict[str, int]:
        return {"pool_size": 2, "pool_available": 1, "requests_waiting": 0}


def _mission(mission_id: str, state: MissionState = MissionState.queued) -> MissionRecord:
    return MissionRecord(
        mission_id=mission_id,
        prompt="Chaos verification mission",
        requested_target_language="python",
        metadata={"source": "chaos"},
        state=state,
        created_at="2026-12-26T00:00:00+00:00",
    )


def _protocol_entry(protocol: str, marker: str) -> dict[str, str]:
    return {
        "envelope": json.dumps({"protocol": protocol, "id": marker}),
        "payload": json.dumps({"marker": marker}),
        "sender": "AGENT-03-BROKER",
    }


@pytest.fixture(autouse=True)
def _isolate_circuit_breakers() -> Any:
    llm_health.reset_circuit_breakers()
    yield
    llm_health.reset_circuit_breakers()


# ---------------------------------------------------------------------------
# 1. Redis outage & reconnect
# ---------------------------------------------------------------------------


def test_redis_backoff_is_jittered_and_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    samples = [0.0, 0.25, 0.5, 0.99]
    idx = {"i": 0}

    def _deterministic_uniform(low: float, high: float) -> float:
        factor = samples[idx["i"] % len(samples)]
        idx["i"] += 1
        return low + (high - low) * factor

    monkeypatch.setattr("shared_runtime.redis_stream_consumer.random.uniform", _deterministic_uniform)

    assert compute_backoff_with_jitter(-3, base=0.5, cap=10.0) == 0.0
    assert compute_backoff_with_jitter(0, base=-1.0, cap=10.0) == 0.0
    assert compute_backoff_with_jitter(0, base=0.5, cap=0.0) == 0.0

    for attempt in range(0, 10):
        delay = compute_backoff_with_jitter(attempt, base=0.5, cap=4.0)
        expected_cap = min(4.0, 0.5 * (2**attempt))
        assert 0.0 <= delay <= expected_cap


def test_redis_mid_read_outage_backs_off_then_drains_pel_and_fresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []

    async def _fast_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr("shared_runtime.redis_stream_consumer.asyncio.sleep", _fast_sleep)

    fake_redis = _FakeStreamRedis(
        fail_reads=1,
        pending=[("1-0", {"envelope": "{}", "payload": "{}"})],
        fresh=[("2-0", {"envelope": "{}", "payload": "{}"})],
    )

    async def _run() -> None:
        # Mid-read outage resets pending_drained to False and executes backoff.
        records, pending_drained, drained_pass, should_continue = await read_stream_batch_once(
            fake_redis,
            stream="factory:state-events",
            group="pod-workers",
            consumer="pod-a",
            pending_drained=True,
            backoff_seconds=1.25,
        )
        assert records is None
        assert pending_drained is False
        assert drained_pass is False
        assert should_continue is True
        assert sleeps == [1.25]

        # On reconnect, PEL "0" drains cleanly first before moving to ">".
        records, pending_drained, drained_pass, should_continue = await read_stream_batch_once(
            fake_redis,
            stream="factory:state-events",
            group="pod-workers",
            consumer="pod-a",
            pending_drained=pending_drained,
        )
        assert should_continue is False
        assert pending_drained is True
        assert drained_pass is True
        assert records == [("factory:state-events", [("1-0", {"envelope": "{}", "payload": "{}"})])]

        # Next pass reads new entries from ">".
        records, pending_drained, drained_pass, should_continue = await read_stream_batch_once(
            fake_redis,
            stream="factory:state-events",
            group="pod-workers",
            consumer="pod-a",
            pending_drained=pending_drained,
        )
        assert should_continue is False
        assert drained_pass is False
        assert records == [("factory:state-events", [("2-0", {"envelope": "{}", "payload": "{}"})])]

    asyncio.run(_run())


def test_redis_dlq_write_failure_does_not_prematurely_xack() -> None:
    app = SimpleNamespace(state=SimpleNamespace(processed=0, errors=0))
    bad_fields = {"envelope": "", "payload": ""}

    # DLQ outage -> write_dlq returns False and entry MUST remain unacked in PEL.
    failing_redis = _FakeStreamRedis(fail_xadd=True)
    ok = asyncio.run(pod_consumer.process_state_entry(failing_redis, app, "10-0", bad_fields))
    assert ok is False
    assert failing_redis.acked == []
    assert failing_redis.dlq_entries == []

    # Direct write_dlq contract check.
    dlq_ok = asyncio.run(pod_orch_client.write_dlq(failing_redis, "10-0", bad_fields, "boom"))
    assert dlq_ok is False

    # Once DLQ recovers -> entry is written to DLQ and acknowledged.
    healthy_redis = _FakeStreamRedis(fail_xadd=False)
    ok_after = asyncio.run(pod_consumer.process_state_entry(healthy_redis, app, "10-0", bad_fields))
    assert ok_after is True
    assert len(healthy_redis.dlq_entries) == 1
    assert healthy_redis.dlq_entries[0][0] == pod_main.POD_DLQ_STREAM
    assert healthy_redis.acked == [(pod_main.STATE_STREAM, pod_main.CONSUMER_GROUP, "10-0")]


def test_redis_xautoclaim_reclaims_stranded_entries_and_protocol_bus_recovers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []

    async def _fast_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr("orchestrator.protocol_bus_consumer.asyncio.sleep", _fast_sleep)

    # Shared helper: normal reclaim + resilient skip on error.
    reclaim_redis = _FakeStreamRedis(
        stale_reclaim=[("5-0", {"k": "v"}), ("bad", "not-a-dict")],  # type: ignore[list-item]
    )
    entries = asyncio.run(
        reclaim_stale_entries(
            reclaim_redis,
            stream="factory:state-events",
            group="pod-workers",
            consumer="pod-a",
            min_idle_ms=5000,
        )
    )
    assert entries == [("5-0", {"k": "v"})]

    broken_reclaim = _FakeStreamRedis(fail_xautoclaim=True)
    assert (
        asyncio.run(
            reclaim_stale_entries(
                broken_reclaim,
                stream="factory:state-events",
                group="pod-workers",
                consumer="pod-a",
                min_idle_ms=5000,
            )
        )
        == []
    )

    # ProtocolBusConsumer: mid-read ConnectionError -> backoff -> PEL "0" drain -> xack.
    received: list[str] = []
    bus_redis = _FakeStreamRedis(
        fail_reads=1,
        pending=[("100-0", _protocol_entry("delta", "pel-recovered"))],
        stale_reclaim=[("99-0", _protocol_entry("delta", "stale-reclaimed"))],
    )

    consumer_ref: dict[str, ProtocolBusConsumer] = {}

    async def _handler(msg: dict[str, Any]) -> None:
        received.append(str(msg["payload"]["marker"]))
        if "pel-recovered" in received:
            consumer_ref["c"].stop()

    consumer = ProtocolBusConsumer(
        redis_client=bus_redis,
        agent_id="AGENT-03-BROKER",
        handlers={"delta": _handler},
        block_ms=1,
        use_consumer_group=True,
        consumer_group="protocol-bus-chaos",
        consumer_name="AGENT-03-BROKER",
    )
    consumer_ref["c"] = consumer

    async def _run_bus() -> None:
        # First verify stranded reclaim dispatches & acks.
        had_failure = await consumer._reclaim_grouped_entries(
            "delta", ["protocol:delta:AGENT-03-BROKER"]
        )
        assert had_failure is False
        assert received == ["stale-reclaimed"]
        assert ("protocol:delta:AGENT-03-BROKER", "protocol-bus-chaos", "99-0") in bus_redis.acked

        # Then verify grouped loop recovers from read outage, backs off, drains PEL "0", acks.
        consumer._running = True
        await consumer._consume_lane_grouped("delta", ["protocol:delta:AGENT-03-BROKER"])

    asyncio.run(_run_bus())
    assert received == ["stale-reclaimed", "pel-recovered"]
    assert ("protocol:delta:AGENT-03-BROKER", "protocol-bus-chaos", "100-0") in bus_redis.acked
    assert 1.0 in sleeps
    assert bus_redis.read_calls[1]["protocol:delta:AGENT-03-BROKER"] == "0"


# ---------------------------------------------------------------------------
# 2. Multi-replica split-brain protection
# ---------------------------------------------------------------------------


def test_split_brain_only_one_replica_runs_recovery_and_fencing_is_monotonic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = _FakeLeaseRedis()
    started: list[tuple[str, str]] = []
    barrier = asyncio.Event()

    async def _ready(_app: Any) -> tuple[bool, bool]:
        return True, True

    monkeypatch.setattr(lifecycle_recovery, "ensure_runtime_ready", _ready)
    monkeypatch.setattr(
        orch_main.storage,
        "list_missions_in_states",
        lambda *_: [_mission("mission-chaos-1", MissionState.queued)],
    )

    def _make_app(owner: str) -> SimpleNamespace:
        return SimpleNamespace(
            state=SimpleNamespace(
                redis=redis,
                settings=replace(orch_main.app.state.settings, auto_transition_enabled=True),
                protocol_ready=True,
                lifecycle_tasks={},
                lifecycle_recovery_bootstrapped=False,
                lifecycle_recovery_recovered_count=0,
                lifecycle_recovery_scanned_count=0,
                lifecycle_recovery_last_at=None,
                lifecycle_recovery_last_error=None,
                _owner=owner,
            )
        )

    def _record_start(target_app: Any, mission_id: str) -> None:
        started.append((target_app.state._owner, mission_id))

    monkeypatch.setattr(lifecycle_recovery, "start_lifecycle_task", _record_start)

    app_a = _make_app("replica-a")
    app_b = _make_app("replica-b")

    async def _sweep_with_hold(target_app: Any) -> bool:
        result = await lifecycle_recovery._recover_inflight_lifecycle_tasks(target_app)
        await barrier.wait()
        return result

    async def _run_race() -> tuple[bool, bool]:
        task_a = asyncio.create_task(
            app_lifecycle.run_lifecycle_recovery_sweep(
                app_a, _sweep_with_hold, ttl_seconds=30, owner_id="replica-a"
            )
        )
        # Yield so replica-a holds the lease while replica-b attempts simultaneous acquisition.
        await asyncio.sleep(0.01)
        res_b = await app_lifecycle.run_lifecycle_recovery_sweep(
            app_b, _sweep_with_hold, ttl_seconds=30, owner_id="replica-b"
        )
        barrier.set()
        res_a = await task_a
        return res_a, res_b

    res_a, res_b = asyncio.run(_run_race())
    assert (res_a, res_b) == (True, False)
    assert started == [("replica-a", "mission-chaos-1")]
    assert app_a.state.lifecycle_recovery_bootstrapped is True
    assert app_b.state.lifecycle_recovery_bootstrapped is False

    # Verify monotonic fencing tokens across release and TTL expiry, and stale-owner rejection.
    async def _check_fencing() -> None:
        async with distributed_lock.acquire_distributed_lease(
            redis, "lifecycle-recovery", owner_id="replica-a", ttl_seconds=10
        ) as lease_1:
            assert lease_1.acquired is True
            assert lease_1.fencing_token == 2  # replica-a's earlier sweep took token 1
            stale_token = lease_1.token
            stale_handle = lease_1

            # Simulate lease TTL expiry without release while replica-b takes over.
            redis.advance_time(15.0)
            async with distributed_lock.acquire_distributed_lease(
                redis, "lifecycle-recovery", owner_id="replica-b", ttl_seconds=10
            ) as lease_2:
                assert lease_2.acquired is True
                assert lease_2.fencing_token is not None
                assert lease_2.fencing_token > lease_1.fencing_token
                # Stale replica-a cannot renew or hijack replica-b's lease.
                assert await distributed_lock.renew_distributed_lease(redis, stale_handle, 10) is False
                assert await redis.eval(
                    distributed_lock._LUA_RELEASE_SCRIPT,
                    1,
                    distributed_lock._lock_key("lifecycle-recovery"),
                    stale_token,
                ) == 0

        # After replica-b releases, next acquisition strictly increases again.
        async with distributed_lock.acquire_distributed_lease(
            redis, "lifecycle-recovery", owner_id="replica-a", ttl_seconds=10
        ) as lease_3:
            assert lease_3.acquired is True
            assert lease_3.fencing_token == 4

    asyncio.run(_check_fencing())


def test_lifecycle_recovery_loop_uses_sweep_only_when_redis_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    async def _fake_sweep(target_app: Any, sweep_fn: Any) -> bool:
        calls.append("sweep")
        return await sweep_fn(target_app)

    async def _fake_recover(_app: Any) -> bool:
        calls.append("recover")
        return True

    monkeypatch.setattr(app_lifecycle, "run_lifecycle_recovery_sweep", _fake_sweep)
    monkeypatch.setattr(lifecycle_recovery, "_recover_inflight_lifecycle_tasks", _fake_recover)

    asyncio.run(
        lifecycle_recovery.lifecycle_recovery_loop(
            SimpleNamespace(state=SimpleNamespace(redis=_FakeLeaseRedis()))
        )
    )
    assert calls == ["sweep", "recover"]

    calls.clear()
    asyncio.run(
        lifecycle_recovery.lifecycle_recovery_loop(
            SimpleNamespace(state=SimpleNamespace(redis=None))
        )
    )
    assert calls == ["recover"]


# ---------------------------------------------------------------------------
# 3. API Gateway rate-limit Redis outage failover
# ---------------------------------------------------------------------------


def test_api_gateway_rate_limit_redis_outage_falls_back_and_enforces_429(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _BrokenRateLimitRedis:
        def pipeline(self, *, transaction: bool = True) -> Any:
            _ = transaction
            raise ConnectionError("redis cluster unreachable")

    prev_redis = getattr(gateway_main.app.state, "redis", None)
    prev_ready = getattr(gateway_main.app.state, "redis_ready", False)
    prev_limiter = getattr(gateway_main.app.state, "fallback_rate_limiter", None)

    gateway_main.app.state.redis = _BrokenRateLimitRedis()
    gateway_main.app.state.redis_ready = True
    gateway_main.app.state.fallback_rate_limiter = InMemorySlidingWindowLimiter()

    request = SimpleNamespace(
        headers={},
        client=SimpleNamespace(host="198.51.100.7"),
        url=SimpleNamespace(path="/v1/missions"),
    )

    counter = RATE_LIMITER_FALLBACK_TOTAL.labels(bucket="write")
    before = counter._value.get()

    try:
        r1, h1 = asyncio.run(
            gateway_main._enforce_rate_limit(
                request, is_safe=False, active_limit=2, correlation_id="corr-1"
            )
        )
        r2, h2 = asyncio.run(
            gateway_main._enforce_rate_limit(
                request, is_safe=False, active_limit=2, correlation_id="corr-2"
            )
        )
        r3, h3 = asyncio.run(
            gateway_main._enforce_rate_limit(
                request, is_safe=False, active_limit=2, correlation_id="corr-3"
            )
        )
    finally:
        gateway_main.app.state.redis = prev_redis
        gateway_main.app.state.redis_ready = prev_ready
        gateway_main.app.state.fallback_rate_limiter = prev_limiter

    assert r1 is None and h1["X-RateLimit-Source"] == "memory-fallback"
    assert h1["X-RateLimit-Remaining"] == "1"
    assert r2 is None and h2["X-RateLimit-Remaining"] == "0"
    assert r3 is not None and r3.status_code == 429
    assert r3.headers["X-RateLimit-Source"] == "memory-fallback"
    assert r3.headers["X-RateLimit-Remaining"] == "0"
    assert int(r3.headers["Retry-After"]) >= 1
    assert h3 == {}
    assert counter._value.get() - before == 3.0


# ---------------------------------------------------------------------------
# 4. PostgreSQL / PgBouncer timeout & pool failure isolation
# ---------------------------------------------------------------------------


def test_postgres_timeouts_and_transaction_local_set_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "4500")
    monkeypatch.setenv("DB_LOCK_TIMEOUT_MS", "1200")
    monkeypatch.delenv("DB_POOL_STARTUP_OPTIONS", raising=False)

    assert storage_core.postgres_statement_timeout_ms() == 4500
    assert storage_core.postgres_lock_timeout_ms() == 1200
    assert storage_core.postgres_connection_options() == (
        "-c statement_timeout=4500 -c lock_timeout=1200"
    )
    # PgBouncer transaction-mode compatibility: no startup options unless opted in.
    assert "options" not in storage_core._pool_connection_kwargs()

    monkeypatch.setenv("DB_POOL_STARTUP_OPTIONS", "true")
    assert storage_core._pool_connection_kwargs()["options"] == (
        "-c statement_timeout=4500 -c lock_timeout=1200"
    )

    # Floors & invalid-value defaults.
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "10")
    monkeypatch.setenv("DB_LOCK_TIMEOUT_MS", "5")
    assert storage_core.postgres_statement_timeout_ms() == 1000
    assert storage_core.postgres_lock_timeout_ms() == 500

    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "not-a-number")
    monkeypatch.setenv("DB_LOCK_TIMEOUT_MS", "bad")
    assert storage_core.postgres_statement_timeout_ms() == 30000
    assert storage_core.postgres_lock_timeout_ms() == 10000

    # Verify _run_locked_metadata_txn issues transaction-local set_config(..., true).
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "7000")
    monkeypatch.setenv("DB_LOCK_TIMEOUT_MS", "2500")
    executed: list[tuple[str, tuple[Any, ...] | None]] = []
    conn = _FakeConnection(executed, row=None)
    result = storage_missions._run_locked_metadata_txn(conn, "mission-timeout-test", lambda m, _: m)
    assert result is None
    assert "set_config('statement_timeout', %s, true)" in executed[0][0]
    assert "set_config('lock_timeout', %s, true)" in executed[0][0]
    assert executed[0][1] == ("7000", "2500")


def test_postgres_read_replica_pool_isolation_and_failure_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[tuple[str, _FakePool]] = []

    def _fake_pool_factory(*, conninfo: str, **_: Any) -> _FakePool:
        pool = _FakePool(conninfo)
        created.append((conninfo, pool))
        return pool

    storage_core.close_connection_pool()
    monkeypatch.setattr(storage_core, "ConnectionPool", _fake_pool_factory)

    primary_url = "postgresql://primary:5432/factory"
    read_url = "postgresql://replica:5432/factory"
    settings_with_replica = replace(
        orch_main.app.state.settings,
        postgres_url=primary_url,
        postgres_read_url=read_url,
    )

    try:
        storage_core.init_connection_pool(settings_with_replica)
        assert len(created) == 2

        with storage_core.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 'primary'")
        with storage_core.get_read_connection() as rconn:
            with rconn.cursor() as rcur:
                rcur.execute("SELECT 'replica'")

        assert created[0][1].executed == [("SELECT 'primary'", None)]
        assert created[1][1].executed == [("SELECT 'replica'", None)]

        # Simulate pool checkout timeout error on primary — propagates cleanly.
        created[0][1].error = TimeoutError("pgbouncer pool checkout timeout")
        with pytest.raises(TimeoutError, match="pgbouncer pool checkout timeout"):
            with storage_core.get_connection():
                pass
        # Read replica remains completely isolated and usable.
        with storage_core.get_read_connection() as rconn:
            with rconn.cursor() as rcur:
                rcur.execute("SELECT 'still-healthy'")
        assert created[1][1].executed[-1] == ("SELECT 'still-healthy'", None)
    finally:
        storage_core.close_connection_pool()

    assert created[0][1].closed is True
    assert created[1][1].closed is True
    with pytest.raises(RuntimeError, match="not initialized"):
        with storage_core.get_connection():
            pass

    # Fallback when POSTGRES_READ_URL is unset or identical to primary.
    created.clear()
    settings_same = replace(
        orch_main.app.state.settings,
        postgres_url=primary_url,
        postgres_read_url=primary_url,
    )
    try:
        assert storage_core._distinct_read_replica_url(settings_same) == ""
        storage_core.init_connection_pool(settings_same)
        assert len(created) == 1
        with storage_core.get_read_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 'primary-fallback'")
        assert created[0][1].executed == [("SELECT 'primary-fallback'", None)]
    finally:
        storage_core.close_connection_pool()


# ---------------------------------------------------------------------------
# 5. LLM 429 / 5xx storm & single-probe circuit breaker recovery
# ---------------------------------------------------------------------------


def test_llm_circuit_breaker_storm_single_probe_and_recovery() -> None:
    provider = "gemini"
    t0 = 10_000.0

    # Drive burst failures to trip breaker OPEN.
    for _ in range(llm_health.CIRCUIT_OPEN_THRESHOLD):
        llm_health.record_failure(provider, now=t0)

    assert llm_health.get_circuit_state(provider, now=t0) == "open"
    assert llm_health.is_circuit_open(provider, now=t0 + 1.0) is True
    assert llm_health.is_circuit_open(provider, now=t0 + llm_health.CIRCUIT_OPEN_SECONDS - 0.1) is True

    # After cooldown, concurrent callers during HALF_OPEN permit strictly ONE probe.
    probe_time = t0 + llm_health.CIRCUIT_OPEN_SECONDS + 1.0
    with ThreadPoolExecutor(max_workers=12) as executor:
        results = list(
            executor.map(lambda _: llm_health.is_circuit_open(provider, now=probe_time), range(12))
        )
    assert results.count(False) == 1
    assert results.count(True) == 11
    assert llm_health.get_circuit_state(provider, now=probe_time) == "half_open"

    # Probe failure re-opens the circuit immediately.
    llm_health.record_failure(provider, now=probe_time + 1.0)
    assert llm_health.get_circuit_state(provider, now=probe_time + 2.0) == "open"
    assert llm_health.is_circuit_open(provider, now=probe_time + 2.0) is True

    # After next cooldown, single probe succeeds -> circuit closes.
    probe_time_2 = probe_time + 1.0 + llm_health.CIRCUIT_OPEN_SECONDS + 0.5
    assert llm_health.is_circuit_open(provider, now=probe_time_2) is False
    assert llm_health.is_circuit_open(provider, now=probe_time_2) is True
    llm_health.record_success(provider)
    assert llm_health.get_circuit_state(provider, now=probe_time_2) == "closed"
    assert llm_health.is_circuit_open(provider, now=probe_time_2) is False

    # Hard account quota opens immediately for QUOTA_OPEN_SECONDS.
    llm_health.record_quota_exhausted("openai", "insufficient_quota: cap reached", now=t0)
    assert llm_health.is_circuit_open("openai", now=t0 + 60.0) is True
    assert "openai" in llm_health.quota_exhausted_providers(now=t0 + llm_health.QUOTA_OPEN_SECONDS - 1.0)
    assert "openai" not in llm_health.quota_exhausted_providers(now=t0 + llm_health.QUOTA_OPEN_SECONDS + 1.0)


def test_llm_post_with_retry_handles_429_5xx_storm_and_hard_quota(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rho_events: list[dict[str, Any]] = []
    sleeps: list[float] = []
    responses: list[httpx.Response] = [
        httpx.Response(429, text="rate limited"),
        httpx.Response(503, text="service unavailable"),
        httpx.Response(200, json={"ok": True}),
    ]

    class _FakeAsyncClient:
        def __init__(self, *, timeout: float) -> None:
            _ = timeout

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, *_: Any) -> None:
            return None

        async def post(self, *_: Any, **__: Any) -> httpx.Response:
            return responses.pop(0)

    async def _fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    async def _fake_rho(**kwargs: Any) -> None:
        rho_events.append(kwargs)

    fake_pkg = SimpleNamespace(
        _LLM_MAX_RETRIES=3,
        _LLM_RETRY_BASE_SECONDS=0.5,
        httpx=SimpleNamespace(AsyncClient=_FakeAsyncClient, ReadTimeout=httpx.ReadTimeout),
        asyncio=SimpleNamespace(sleep=_fake_sleep),
    )
    monkeypatch.setattr(llm_providers, "_pkg", lambda: fake_pkg)
    monkeypatch.setattr(llm_providers, "_send_rho_traffic_control", _fake_rho)

    resp = asyncio.run(
        llm_http._post_with_retry(
            "https://example.invalid/llm",
            json_payload={},
            headers={},
            timeout=5.0,
            call_context="chaos_storm",
        )
    )
    assert resp is not None and resp.status_code == 200
    assert len(rho_events) == 1
    assert rho_events[0]["rate_limit_action"] == "retry_backoff"
    assert len(sleeps) == 2
    assert all(0.0 <= s <= 30.0 for s in sleeps)

    # Hard quota 429 must short-circuit with zero retries.
    sleeps.clear()
    rho_events.clear()
    responses.extend([httpx.Response(429, json={"error": {"message": "insufficient_quota"}})])

    async def _run_quota_call() -> tuple[httpx.Response | None, str]:
        llm_http._LAST_QUOTA_EXHAUSTED.set("")
        result = await llm_http._post_with_retry(
            "https://example.invalid/llm",
            json_payload={},
            headers={},
            timeout=5.0,
            call_context="chaos_quota",
        )
        return result, llm_http._LAST_QUOTA_EXHAUSTED.get()

    quota_resp, quota_reason = asyncio.run(_run_quota_call())
    assert quota_resp is not None and quota_resp.status_code == 429
    assert sleeps == []
    assert rho_events == []
    assert "insufficient_quota" in quota_reason


# ---------------------------------------------------------------------------
# 6. SeaweedFS / optional store timeout & shutdown isolation
# ---------------------------------------------------------------------------


def test_optional_stores_timeout_and_fault_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release_hang = threading.Event()

    def _hanging_store(*_: Any) -> bool:
        release_hang.wait(timeout=10.0)
        return True

    def _failing_store(*_: Any) -> bool:
        raise ConnectionError("neo4j unreachable")

    def _healthy_store(*_: Any) -> bool:
        return True

    monkeypatch.setattr(qdrant_store, "qdrant_ready", _healthy_store)
    monkeypatch.setattr(milvus_store, "milvus_ready", _healthy_store)
    monkeypatch.setattr(neo4j_store, "neo4j_ready", _failing_store)
    monkeypatch.setattr(object_store, "object_storage_ready", _hanging_store)

    settings = SimpleNamespace(
        qdrant_enabled=True,
        qdrant_timeout_seconds=0.1,
        milvus_enabled=True,
        milvus_timeout_seconds=0.1,
        neo4j_enabled=True,
        neo4j_timeout_seconds=0.1,
        object_storage_enabled=True,
        object_storage_timeout_seconds=0.1,
    )

    async def _run_probes() -> tuple[tuple[bool | None, bool | None, bool | None, bool | None], bool]:
        try:
            store_results, direct_result = await asyncio.gather(
                app_lifecycle.probe_optional_stores(settings),
                app_lifecycle.run_bounded_probe(
                    "seaweedfs-direct", _hanging_store, timeout_seconds=0.1, default=False
                ),
            )
            return store_results, bool(direct_result)
        finally:
            # Release blocked worker threads before asyncio.run() shuts down its executor.
            release_hang.set()

    started = time.perf_counter()
    (q_ok, m_ok, n_ok, s_ok), direct = asyncio.run(_run_probes())
    elapsed = time.perf_counter() - started

    assert (q_ok, m_ok, n_ok, s_ok) == (True, True, False, False)
    assert direct is False
    # Concurrent 1.0s bounds confirm tight timeout enforcement without blocking healthy stores.
    assert elapsed < 2.5


def test_shutdown_app_tasks_closes_postgres_pool_despite_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pool_closed = {"count": 0}
    redis_close_attempted = {"count": 0}

    class _ExplodingCancelTask:
        def cancel(self) -> None:
            raise RuntimeError("cancel failed")

    class _ExplodingAwaitTask:
        def __init__(self) -> None:
            self.cancelled = False

        def cancel(self) -> None:
            self.cancelled = True

        def __await__(self) -> Any:
            async def _boom() -> None:
                raise RuntimeError("await failed")

            return _boom().__await__()

    class _ExplodingRedis:
        async def aclose(self) -> None:
            redis_close_attempted["count"] += 1
            raise ConnectionError("redis already dead")

    monkeypatch.setattr(
        app_lifecycle.storage,
        "close_connection_pool",
        lambda: pool_closed.__setitem__("count", pool_closed["count"] + 1),
    )

    fake_app = SimpleNamespace(
        state=SimpleNamespace(
            lifecycle_recovery_task=_ExplodingCancelTask(),
            agent_heartbeat_task=_ExplodingAwaitTask(),
            knowledge_refresh_task=None,
            knowledge_pack_worker_task=None,
            stale_consumer_reap_task=None,
            protocol_bus_consumer_task=None,
            self_heal_task=None,
            consumer_task=None,
            lifecycle_tasks={
                "m-cancel": _ExplodingCancelTask(),
                "m-await": _ExplodingAwaitTask(),
            },
            redis=_ExplodingRedis(),
        )
    )

    asyncio.run(app_lifecycle.shutdown_app_tasks(fake_app))
    assert redis_close_attempted["count"] == 1
    assert pool_closed["count"] == 1
