"""Unit tests for Phase 2 distributed Redis lease locks and gateway fallback metrics."""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
for _entry in (
    str(ROOT),
    str(ROOT / "shared_runtime"),
    str(ROOT / "services" / "orchestrator"),
    str(ROOT / "services" / "api-gateway"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from shared_runtime import distributed_lock as dl  # noqa: E402

app_lifecycle = importlib.import_module("orchestrator.app_lifecycle")
gw = importlib.import_module("api_gateway.main")
gw_metrics = importlib.import_module("api_gateway.metrics")
gw_proxy = importlib.import_module("api_gateway.proxy_helpers")

ALERTS_YML = ROOT / "deploy" / "monitoring" / "prometheus" / "rules" / "thefactory-alerts.yml"


class _FakeAsyncRedis:
    """Minimal async Redis fake implementing SET NX EX, INCR, and Lua renew/release."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.counters: dict[str, int] = {}
        self.fail_set = False
        self.fail_incr = False
        self.fail_eval = False
        self.eval_calls: list[tuple[str, int, tuple[Any, ...]]] = []

    async def set(
        self, key: str, value: str, *, nx: bool = False, ex: int | None = None
    ) -> bool:
        if self.fail_set:
            raise ConnectionError("redis set failed")
        if nx and key in self.values:
            return False
        self.values[key] = value
        if ex is not None:
            self.ttls[key] = ex
        return True

    async def incr(self, key: str) -> int:
        if self.fail_incr:
            raise ConnectionError("redis incr failed")
        nxt = self.counters.get(key, 0) + 1
        self.counters[key] = nxt
        return nxt

    async def eval(self, script: str, numkeys: int, *keys_and_args: Any) -> int:
        self.eval_calls.append((script, numkeys, keys_and_args))
        if self.fail_eval:
            raise ConnectionError("redis eval failed")
        key = str(keys_and_args[0])
        token = str(keys_and_args[1])
        if self.values.get(key) != token:
            return 0
        if "expire" in script:
            self.ttls[key] = int(keys_and_args[2])
            return 1
        if "del" in script:
            self.values.pop(key, None)
            self.ttls.pop(key, None)
            return 1
        return 0


class _FakeSyncRedis:
    """Minimal sync Redis fake verifying non-awaitable client safety."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.counters: dict[str, int] = {}

    def set(self, key: str, value: str, *, nx: bool = False, ex: int | None = None) -> bool:
        del ex
        if nx and key in self.values:
            return False
        self.values[key] = value
        return True

    def incr(self, key: str) -> int:
        nxt = self.counters.get(key, 0) + 1
        self.counters[key] = nxt
        return nxt

    def eval(self, script: str, numkeys: int, *keys_and_args: Any) -> int:
        del numkeys
        key = str(keys_and_args[0])
        token = str(keys_and_args[1])
        if self.values.get(key) != token:
            return 0
        if "del" in script:
            self.values.pop(key, None)
            return 1
        return 1


def test_redis_lease_acquire_contention_fencing_renew_and_release() -> None:
    redis = _FakeAsyncRedis()

    async def _run() -> None:
        async with dl.acquire_distributed_lease(
            redis, "lifecycle recovery!", owner_id="replica-a", ttl_seconds=30
        ) as lease_a:
            assert lease_a.acquired is True
            assert lease_a.mode == "redis"
            assert lease_a.fencing_token == 1
            assert lease_a.name == "lifecycle_recovery"
            assert redis.ttls["factory:lock:lifecycle_recovery"] == 30

            # Second replica cannot acquire while held
            async with dl.acquire_distributed_lease(
                redis, "lifecycle recovery!", owner_id="replica-b", ttl_seconds=30
            ) as lease_b:
                assert lease_b.acquired is False
                assert lease_b.mode == "redis"
                assert lease_b.fencing_token is None

            # Owner can renew; mismatched token is refused
            assert await dl.renew_distributed_lease(redis, lease_a, ttl_seconds=45) is True
            assert redis.ttls["factory:lock:lifecycle_recovery"] == 45

            impostor = dl.LeaseHandle(
                name=lease_a.name,
                owner_id="replica-b",
                token="wrong-token",
                acquired=True,
                fencing_token=lease_a.fencing_token,
                mode="redis",
            )
            assert await dl.renew_distributed_lease(redis, impostor, ttl_seconds=60) is False
            assert redis.ttls["factory:lock:lifecycle_recovery"] == 45

            # Mismatched release script must NOT delete owner's key
            deleted = await redis.eval(
                dl._LUA_RELEASE_SCRIPT,
                1,
                "factory:lock:lifecycle_recovery",
                "wrong-token",
            )
            assert deleted == 0
            assert "factory:lock:lifecycle_recovery" in redis.values

        # Released after context exit
        assert "factory:lock:lifecycle_recovery" not in redis.values

        # Re-acquiring yields a strictly greater monotonic fencing token
        async with dl.acquire_distributed_lease(
            redis, "lifecycle recovery!", owner_id="replica-b", ttl_seconds=30
        ) as lease_c:
            assert lease_c.acquired is True
            assert lease_c.fencing_token == 2

    asyncio.run(_run())


def test_redis_lease_error_handling_and_sync_client_support() -> None:
    async def _run() -> None:
        # require_redis=True fails closed when Redis missing
        async with dl.acquire_distributed_lease(
            None, "job", owner_id="r1", require_redis=True
        ) as missing:
            assert missing.acquired is False
            assert missing.mode == "unavailable"

        # set() error yields unavailable without crashing
        failing = _FakeAsyncRedis()
        failing.fail_set = True
        async with dl.acquire_distributed_lease(
            failing, "job", owner_id="r1", require_redis=True
        ) as err_lease:
            assert err_lease.acquired is False
            assert err_lease.mode == "unavailable"

        # incr() failure still yields lease with fencing_token=None
        no_fence = _FakeAsyncRedis()
        no_fence.fail_incr = True
        async with dl.acquire_distributed_lease(no_fence, "job", owner_id="r1") as lease:
            assert lease.acquired is True
            assert lease.fencing_token is None

        # eval() failure during renew returns False; during release does not mask caller exception
        bad_eval = _FakeAsyncRedis()
        with pytest.raises(ValueError, match="caller boom"):
            async with dl.acquire_distributed_lease(bad_eval, "job", owner_id="r1") as lease:
                bad_eval.fail_eval = True
                assert await dl.renew_distributed_lease(bad_eval, lease, ttl_seconds=20) is False
                raise ValueError("caller boom")

        # renew returns False on unacquired/local handle or missing redis
        local_handle = dl.LeaseHandle(
            name="job", owner_id="r1", token="t", acquired=True, fencing_token=None, mode="local"
        )
        assert await dl.renew_distributed_lease(bad_eval, local_handle) is False
        assert await dl.renew_distributed_lease(None, local_handle) is False

        # Sync client without async/await still works cleanly
        sync_redis = _FakeSyncRedis()
        async with dl.acquire_distributed_lease(sync_redis, "sync-job", owner_id="r1") as s_lease:
            assert s_lease.acquired is True
            assert s_lease.fencing_token == 1
        assert "factory:lock:sync-job" not in sync_redis.values

        # Client lacking incr returns fencing_token=None
        class _NoIncrClient:
            def set(self, *_args: Any, **_kwargs: Any) -> bool:
                return True

            def eval(self, *_args: Any, **_kwargs: Any) -> int:
                return 1

        async with dl.acquire_distributed_lease(_NoIncrClient(), "no-incr", owner_id="r1") as ni:
            assert ni.acquired is True
            assert ni.fencing_token is None

    asyncio.run(_run())


def test_local_fallback_lock_skips_contention_and_evicts_unlocked() -> None:
    dl._LOCAL_LOCKS.clear()

    async def _run() -> None:
        async with dl.acquire_distributed_lease(None, "local-sweep", owner_id="r1") as first:
            assert first.acquired is True
            assert first.mode == "local"
            assert first.fencing_token is None

            async with dl.acquire_distributed_lease(None, "local-sweep", owner_id="r2") as second:
                assert second.acquired is False
                assert second.mode == "local"

        # After exit, lock is released and can be re-acquired
        async with dl.acquire_distributed_lease(None, "local-sweep", owner_id="r2") as third:
            assert third.acquired is True

        # Bound eviction keeps registry capped at _MAX_LOCAL_LOCKS
        for idx in range(dl._MAX_LOCAL_LOCKS + 10):
            dl._get_local_lock(f"sweep-{idx}")
        assert len(dl._LOCAL_LOCKS) <= dl._MAX_LOCAL_LOCKS

    asyncio.run(_run())
    dl._LOCAL_LOCKS.clear()


def test_app_lifecycle_recovery_and_loops_skip_when_lease_held_elsewhere() -> None:
    redis = _FakeAsyncRedis()
    app = FastAPI()
    app.state.redis = redis
    app.state.settings = SimpleNamespace(
        knowledge_packs_enabled=True,
        knowledge_pack_worker_interval_seconds=5.0,
        knowledge_refresh_interval_seconds=5.0,
    )

    sweep_calls = 0

    async def _sweep(_app: FastAPI) -> bool:
        nonlocal sweep_calls
        sweep_calls += 1
        return True

    async def _run() -> None:
        # Held by another replica -> recovery sweep skips
        redis.values["factory:lock:lifecycle-recovery"] = "other-replica:tok"
        skipped = await app_lifecycle.run_lifecycle_recovery_sweep(app, _sweep, ttl_seconds=30)
        assert skipped is False
        assert sweep_calls == 0

        # Free -> recovery sweep acquires and runs
        redis.values.pop("factory:lock:lifecycle-recovery")
        ran = await app_lifecycle.run_lifecycle_recovery_sweep(app, _sweep, ttl_seconds=30)
        assert ran is True
        assert sweep_calls == 1

        # knowledge_pack_worker_loop skips when lease held by another replica
        redis.values["factory:lock:knowledge-pack-worker"] = "other:tok"
        pack_sleeps = 0

        async def _two_sleeps(_delay: float) -> None:
            nonlocal pack_sleeps
            pack_sleeps += 1
            if pack_sleeps >= 2:
                raise asyncio.CancelledError()

        with (
            patch.object(app_lifecycle.asyncio, "sleep", _two_sleeps),
            patch.object(app_lifecycle, "ensure_runtime_ready", AsyncMock(return_value=(True, True))),
            patch("orchestrator.knowledge_pack_worker.process_pending_jobs") as proc_jobs,
        ):
            with pytest.raises(asyncio.CancelledError):
                await app_lifecycle.knowledge_pack_worker_loop(app)
        proc_jobs.assert_not_called()

        # knowledge_lake_refresh_loop skips when lease held by another replica
        redis.values["factory:lock:knowledge-lake-refresh"] = "other:tok"
        lake_sleeps = 0

        async def _lake_sleeps(_delay: float) -> None:
            nonlocal lake_sleeps
            lake_sleeps += 1
            if lake_sleeps >= 2:
                raise asyncio.CancelledError()

        fetch_mock = AsyncMock()
        with (
            patch.object(app_lifecycle.asyncio, "sleep", _lake_sleeps),
            patch.object(app_lifecycle, "ensure_runtime_ready", AsyncMock(return_value=(True, True))),
            patch("orchestrator.is_agent.run_fetch_phase", fetch_mock),
        ):
            with pytest.raises(asyncio.CancelledError):
                await app_lifecycle.knowledge_lake_refresh_loop(app)
        fetch_mock.assert_not_called()

    asyncio.run(_run())


def test_gateway_fallback_rate_limiter_metric_and_prometheus_alert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gw.app.state, "redis", None, raising=False)
    monkeypatch.setattr(gw.app.state, "redis_ready", False, raising=False)
    monkeypatch.setattr(gw, "API_READ_RATE_LIMIT_PER_MINUTE", 10)
    monkeypatch.setattr(gw, "API_RATE_LIMIT_PER_MINUTE", 10)
    monkeypatch.setattr(
        gw.app.state,
        "fallback_rate_limiter",
        gw_proxy.InMemorySlidingWindowLimiter(),
        raising=False,
    )
    monkeypatch.setattr(gw, "AUTH_MODE", "api_key")
    monkeypatch.setattr(gw, "GATEWAY_ADMIN_BYPASS", True)

    async def _fake_get(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return []

    monkeypatch.setattr(gw, "_proxy_get_internal", _fake_get)

    read_before = gw_metrics.RATE_LIMITER_FALLBACK_TOTAL.labels(bucket="read")._value.get()
    write_before = gw_metrics.RATE_LIMITER_FALLBACK_TOTAL.labels(bucket="write")._value.get()
    assert gw.RATE_LIMITER_FALLBACK_TOTAL is gw_metrics.RATE_LIMITER_FALLBACK_TOTAL

    client = TestClient(gw.app)
    resp_read = client.get("/v1/missions")
    assert resp_read.status_code == 200
    assert resp_read.headers.get("X-RateLimit-Source") == "memory-fallback"

    resp_write = client.post("/v1/missions", json={})
    assert resp_write.headers.get("X-RateLimit-Source") == "memory-fallback"

    assert gw_metrics.RATE_LIMITER_FALLBACK_TOTAL.labels(bucket="read")._value.get() == read_before + 1
    assert (
        gw_metrics.RATE_LIMITER_FALLBACK_TOTAL.labels(bucket="write")._value.get()
        == write_before + 1
    )

    alerts_doc = yaml.safe_load(ALERTS_YML.read_text(encoding="utf-8"))
    rules = {
        rule["alert"]: rule
        for group in alerts_doc.get("groups") or []
        for rule in group.get("rules") or []
        if "alert" in rule
    }
    alert = rules["ApiGatewayRateLimiterFallbackActive"]
    assert alert["expr"] == "sum(rate(api_gateway_rate_limiter_fallback_total[5m])) > 0"
    assert alert["for"] == "2m"
    assert alert["labels"]["severity"] == "high"
    assert alert["annotations"]["runbook"] == "docs/OPERATIONS_RUNBOOK.md"
