"""Behavioral regression tests for v2.8.0 post-audit hardening (c4dc5066)
and targeted branch coverage across core orchestrator modules.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.error import HTTPError

import httpx
import pytest
import yaml
from fastapi import FastAPI, HTTPException
from orchestrator import (
    app_lifecycle,
    dependency_absorption,
    dependency_absorption_helpers,
    dependency_provisioner_manifests,
    dependency_provisioner_unpack,
    equivalence_verifier_helpers,
    expanded_roles_execution,
    milvus_store,
    qdrant_store,
    sandbox_exec,
    sandbox_validators,
    workspace_api,
    workspace_versions,
)
from orchestrator.models import MissionRecord, MissionState
from orchestrator.protocol import ProtocolValidationError
from orchestrator.protocol_bus_consumer import (
    ProtocolBusConsumer,
    RedisResponseError,
    RedisTimeoutError,
)
from orchestrator.workspace import WorkspaceError, WorkspaceSecurityError

# ---------------------------------------------------------------------------
# 1. protocol_bus_consumer.py — grouped PEL drain, 30s xautoclaim, backoff
# ---------------------------------------------------------------------------


def _stream_entry(
    protocol: str,
    entry_id: str,
    *,
    payload: dict[str, Any] | None = None,
    sender: str = "AGENT-01",
    as_bytes: bool = False,
) -> tuple[str, dict[Any, Any]]:
    env = json.dumps({"protocol": protocol})
    pay = json.dumps(payload or {"content": {"ok": True}})
    if as_bytes:
        return entry_id, {
            b"envelope": env.encode("utf-8"),
            b"payload": pay.encode("utf-8"),
            b"sender": sender.encode("utf-8"),
        }
    return entry_id, {"envelope": env, "payload": pay, "sender": sender}


def test_grouped_consumer_single_pass_pel_drain_then_new_and_backoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """use_consumer_group=True drains '0' once, backs off 1.0s on poison PEL, then reads '>'."""
    seen_streams: list[dict[str, str]] = []
    acked: list[tuple[str, str, str]] = []
    sleeps: list[float] = []
    handled_ids: list[str] = []

    class FakeRedis:
        async def xgroup_create(self, **kwargs: Any) -> None:
            raise RedisResponseError("BUSYGROUP Consumer Group name already exists")

        async def xreadgroup(self, **kwargs: Any) -> list[Any]:
            streams = dict(kwargs["streams"])
            seen_streams.append(streams)
            if len(seen_streams) == 1:
                assert set(streams.values()) == {"0"}
                return [("protocol:delta:A1", [_stream_entry("delta", "1-0")])]
            if len(seen_streams) == 2:
                assert set(streams.values()) == {">"}
                return [("protocol:delta:A1", [_stream_entry("delta", "2-0")])]
            consumer.stop()
            return []

        async def xack(self, channel: str, group: str, entry_id: str) -> None:
            acked.append((channel, group, entry_id))

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    async def handler(message: dict[str, Any]) -> None:
        handled_ids.append(message["entry_id"])
        if message["entry_id"] == "1-0":
            raise RuntimeError("poison message")

    consumer = ProtocolBusConsumer(
        FakeRedis(),
        "A1",
        {"delta": handler},
        block_ms=10,
        use_consumer_group=True,
        consumer_group="grp-test",
    )
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    asyncio.run(consumer.start())

    assert [set(s.values()) for s in seen_streams] == [{"0"}, {">"}, {">"}]
    assert handled_ids == ["1-0", "2-0"]
    assert acked == [("protocol:delta:A1", "grp-test", "2-0")]
    assert sleeps == [1.0]


def test_grouped_consumer_xautoclaim_after_30s(monkeypatch: pytest.MonkeyPatch) -> None:
    """After 30s monotonic elapsed, grouped consumer calls xautoclaim and acks reclaimed items."""
    reclaim_calls: list[dict[str, Any]] = []
    acked: list[str] = []
    sleeps: list[float] = []
    clock = iter([100.0, 131.0, 132.0])

    class FakeRedis:
        async def xgroup_create(self, **kwargs: Any) -> None:
            return None

        async def xautoclaim(self, **kwargs: Any) -> tuple[str, list[Any]]:
            reclaim_calls.append(kwargs)
            return (
                "0-0",
                [
                    ("bad-shape",),
                    ("bad-fields", "not-a-dict"),
                    _stream_entry("delta", "9-0", as_bytes=True),
                    _stream_entry("delta", "10-0"),
                ],
            )

        async def xreadgroup(self, **kwargs: Any) -> list[Any]:
            consumer.stop()
            return []

        async def xack(self, channel: str, group: str, entry_id: str) -> None:
            acked.append(entry_id)

    async def handler(message: dict[str, Any]) -> None:
        if message["entry_id"] == "10-0":
            raise RuntimeError("reclaimed poison")

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    consumer = ProtocolBusConsumer(
        FakeRedis(),
        "A1",
        {"delta": handler},
        block_ms=10,
        use_consumer_group=True,
    )
    monkeypatch.setattr(
        "orchestrator.protocol_bus_consumer.time",
        SimpleNamespace(monotonic=lambda: next(clock, 135.0)),
    )
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    asyncio.run(consumer.start())

    assert len(reclaim_calls) == 2
    assert acked == ["9-0", "9-0"]
    assert sleeps == [1.0]


def test_protocol_bus_consumer_legacy_and_error_branches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Covers legacy XREAD, NOGROUP recovery, error backoffs, and malformed entry handling."""
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    # 1. Start with no redis / no handlers
    empty_consumer = ProtocolBusConsumer(None, "A1", {})
    asyncio.run(empty_consumer.start())
    assert empty_consumer.running is False

    # 2. Legacy XREAD: timeout, generic failure backoff, empty, valid + bad entries
    step = 0
    seen: list[str] = []

    class LegacyRedis:
        async def xread(self, cursors: dict[str, str], count: int, block: int) -> Any:
            nonlocal step
            step += 1
            if step == 1:
                raise RedisTimeoutError("idle")
            if step == 2:
                raise RuntimeError("redis blip")
            if step == 3:
                return []
            if step == 4:
                return [
                    (
                        "protocol:sigma:A1",
                        [
                            ("e1", {"envelope": "{bad json"}),
                            ("e2", {"envelope": json.dumps({"protocol": "alpha"})}),
                            ("e3", {"envelope": json.dumps({"protocol": "sigma"}), "payload": "{bad"}),
                        ],
                    )
                ]
            legacy.stop()
            return []

    async def legacy_handler(msg: dict[str, Any]) -> None:
        seen.append(msg["entry_id"])

    legacy = ProtocolBusConsumer(LegacyRedis(), "A1", {"sigma": legacy_handler})
    asyncio.run(legacy.start())
    assert seen == ["e3"]
    assert sleeps == [1.0]

    # 3. Grouped response errors: NOGROUP recreate ok, NOGROUP recreate fail, other response error, generic error
    sleeps.clear()
    g_step = 0
    recreate_calls = 0

    class GroupedErrRedis:
        async def xgroup_create(self, **kwargs: Any) -> None:
            nonlocal recreate_calls
            recreate_calls += 1
            if recreate_calls == 3:
                raise RuntimeError("cannot create")

        async def xreadgroup(self, **kwargs: Any) -> Any:
            nonlocal g_step
            g_step += 1
            if g_step == 1:
                raise RedisTimeoutError("idle")
            if g_step == 2:
                raise RedisResponseError("NOGROUP missing")
            if g_step == 3:
                raise RedisResponseError("NOGROUP again")
            if g_step == 4:
                raise RedisResponseError("WRONGTYPE")
            if g_step == 5:
                raise RuntimeError("boom")
            grouped.stop()
            return []

        async def xautoclaim(self, **kwargs: Any) -> Any:
            raise RuntimeError("skip reclaim")

        async def xack(self, channel: str, group: str, entry_id: str) -> None:
            raise RuntimeError("ack failed")

    grouped = ProtocolBusConsumer(
        GroupedErrRedis(),
        "A1",
        {"delta": legacy_handler},
        use_consumer_group=True,
    )
    asyncio.run(grouped.start())
    assert recreate_calls >= 3
    assert sleeps.count(1.0) >= 3

    # Direct checks for non-BUSYGROUP xgroup_create error & xack exception & reclaim without attr
    class BadGroupRedis:
        async def xgroup_create(self, **kwargs: Any) -> None:
            raise RedisResponseError("OOM command not allowed")

        async def xack(self, *args: Any) -> None:
            raise RuntimeError("ack boom")

    c_bad = ProtocolBusConsumer(BadGroupRedis(), "A1", {"delta": legacy_handler})
    with pytest.raises(RedisResponseError, match="OOM"):
        asyncio.run(c_bad._ensure_consumer_groups(["protocol:delta:A1"]))
    asyncio.run(c_bad._ack_entry("delta", "protocol:delta:A1", "1-0"))
    assert asyncio.run(c_bad._reclaim_grouped_entries("delta", ["protocol:delta:A1"])) is False


# ---------------------------------------------------------------------------
# 2. app_lifecycle.py — shutdown isolation & full helper branch coverage
# ---------------------------------------------------------------------------


def _make_settings(**overrides: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "qdrant_enabled": True,
        "qdrant_timeout_seconds": 1.0,
        "milvus_enabled": True,
        "milvus_timeout_seconds": 1.0,
        "neo4j_enabled": True,
        "neo4j_timeout_seconds": 1.0,
        "object_storage_enabled": True,
        "object_storage_timeout_seconds": 1.0,
        "langgraph_enabled": False,
        "langgraph_fail_open": True,
        "langgraph_checkpointer": "memory",
        "langgraph_checkpointer_setup": False,
        "langgraph_checkpoint_namespace": "",
        "knowledge_packs_enabled": True,
        "knowledge_pack_worker_interval_seconds": 5.0,
        "knowledge_refresh_interval_seconds": 5.0,
        "event_driven_control_plane_enabled": True,
        "protocol_bus_consumer_enabled": True,
        "logicnode_schema_path": Path("schemas/nonexistent.json"),
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_shutdown_app_tasks_always_closes_pool_even_on_errors() -> None:
    """Cancels background & lifecycle tasks, closes Redis, ALWAYS closes Postgres pool."""
    cancelled: list[str] = []

    async def _run() -> None:
        app = FastAPI()

        class ExplodingCancelTask:
            def cancel(self) -> None:
                cancelled.append("exploding")
                raise RuntimeError("cancel failed")

        async def _failing_await() -> None:
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                cancelled.append("failing_await")
                raise RuntimeError("await failed") from None

        class FakeRedisClose:
            async def close(self) -> None:
                raise RuntimeError("redis close boom")

        app.state.consumer_task = ExplodingCancelTask()
        app.state.self_heal_task = asyncio.create_task(_failing_await())
        app.state.lifecycle_tasks = {
            "m1": ExplodingCancelTask(),
            "m2": asyncio.create_task(_failing_await()),
        }
        app.state.redis = FakeRedisClose()
        await asyncio.sleep(0)

        with patch.object(app_lifecycle.storage, "close_connection_pool") as close_pool:
            await app_lifecycle.shutdown_app_tasks(app)
            close_pool.assert_called_once()

        # Also test aclose path + close_connection_pool exception swallowed cleanly
        app2 = FastAPI()
        aclose = AsyncMock()
        app2.state.redis = SimpleNamespace(aclose=aclose)
        app2.state.lifecycle_tasks = {}
        with patch.object(
            app_lifecycle.storage,
            "close_connection_pool",
            side_effect=RuntimeError("pool close boom"),
        ) as close_pool2:
            await app_lifecycle.shutdown_app_tasks(app2)
            aclose.assert_awaited_once()
            close_pool2.assert_called_once()

    asyncio.run(_run())
    assert "exploding" in cancelled
    assert "failing_await" in cancelled


def test_app_lifecycle_state_probes_and_helpers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercises state initialization, probes, mission fetch, and langgraph payload."""
    app = FastAPI()
    app.state.settings = _make_settings()

    class BadValidator:
        @staticmethod
        def load(_settings: Any) -> Any:
            raise ProtocolValidationError("bad schema")

    with patch("orchestrator.logicnode_schema._load_validator", return_value=object()):
        app_lifecycle.initialize_app_state(app, validator_cls=BadValidator)  # type: ignore[arg-type]
    assert app.state.protocol_ready is False
    assert "bad schema" in app.state.protocol_error
    assert app.state.logicnode_schema_ready is True

    # ensure_db_ready: 503 when unavailable, ok when ready
    with patch.object(app_lifecycle, "ensure_runtime_ready", AsyncMock(return_value=(True, False))):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(app_lifecycle.ensure_db_ready(app, init_state=lambda _a: None))
        assert exc_info.value.status_code == 503

    with patch.object(app_lifecycle, "ensure_runtime_ready", AsyncMock(return_value=(True, True))):
        assert asyncio.run(app_lifecycle.ensure_db_ready(app, init_state=lambda _a: None)) == (
            True,
            True,
        )

    # run_optional_mirror_write & run_bounded_probe
    with patch.object(app_lifecycle, "observe_optional_adapter_mirror_write") as obs:
        asyncio.run(
            app_lifecycle.run_optional_mirror_write(
                adapter="qdrant", artifact="doc", fn=lambda x: x + 1, args=(1,)
            )
        )
        obs.assert_called_once()
        assert obs.call_args.kwargs["success"] is True

    def _boom() -> bool:
        raise RuntimeError("probe boom")

    async def _timeout_wait_for(coro: Any, timeout: float) -> Any:
        coro.close()
        raise TimeoutError()

    assert asyncio.run(app_lifecycle.run_bounded_probe("x", _boom, timeout_seconds=1.0)) is False
    with patch.object(app_lifecycle.asyncio, "wait_for", _timeout_wait_for):
        assert asyncio.run(app_lifecycle.run_bounded_probe("x", lambda: True, timeout_seconds=1.0)) is False

    # probe_jaeger & probe_jaeger_ready
    with patch.object(app_lifecycle.socket, "create_connection", side_effect=OSError("refused")):
        assert app_lifecycle.probe_jaeger() is False
    monkeypatch.setenv("OTEL_TRACING_ENABLED", "false")
    assert asyncio.run(app_lifecycle.probe_jaeger_ready()) is None
    monkeypatch.setenv("OTEL_TRACING_ENABLED", "true")
    with patch.object(app_lifecycle, "run_bounded_probe", AsyncMock(return_value=True)):
        assert asyncio.run(app_lifecycle.probe_jaeger_ready()) is True

    # probe_optional_stores
    disabled_app_settings = _make_settings(
        qdrant_enabled=False, milvus_enabled=False, neo4j_enabled=False, object_storage_enabled=False
    )
    assert asyncio.run(app_lifecycle.probe_optional_stores(disabled_app_settings)) == (
        None,
        None,
        None,
        None,
    )
    with (
        patch.object(app_lifecycle.qdrant_store, "qdrant_ready", return_value=True),
        patch.object(app_lifecycle.milvus_store, "milvus_ready", return_value=False),
        patch.object(app_lifecycle.neo4j_store, "neo4j_ready", return_value=True),
        patch.object(app_lifecycle.object_store, "object_storage_ready", return_value=True),
    ):
        assert asyncio.run(app_lifecycle.probe_optional_stores(app.state.settings)) == (
            True,
            False,
            True,
            True,
        )

    # fetch_existing_mission
    fake_mission = MissionRecord(
        mission_id="m-1",
        state=MissionState.running,
        prompt="hi",
        created_at="2026-01-01T00:00:00Z",
        metadata={},
    )
    with patch.object(app_lifecycle.storage, "fetch_mission", return_value=None):
        with pytest.raises(HTTPException) as exc_404:
            asyncio.run(app_lifecycle.fetch_existing_mission(app, "missing"))
        assert exc_404.value.status_code == 404
    with patch.object(app_lifecycle.storage, "fetch_mission", return_value=fake_mission):
        assert asyncio.run(app_lifecycle.fetch_existing_mission(app, "m-1")) == fake_mission

    payload = app_lifecycle.langgraph_runtime_payload(app)
    assert payload["langgraph_checkpoint_namespace"] is None


def test_app_lifecycle_sigma_delta_rho_and_consumer_loop() -> None:
    """Exercises Sigma, Delta (pod vs support), Rho, and protocol_bus_consumer_loop."""
    app = FastAPI()
    app.state.settings = _make_settings()

    # Sigma: empty mission_id, pack-rev empty/found/missing, stocked/unstocked
    asyncio.run(app_lifecycle.handle_sigma_knowledge_ready({"payload": {"content": {}}}, app=app))
    asyncio.run(
        app_lifecycle.handle_sigma_knowledge_ready(
            {"payload": {"content": {"mission_id": "pack-rev:  "}}}, app=app
        )
    )

    class FakeConn:
        def __init__(self, row: Any) -> None:
            self._row = row

        def __enter__(self) -> FakeConn:
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def cursor(self) -> FakeConn:
            return self

        def execute(self, *_args: Any) -> None:
            return None

        def fetchone(self) -> Any:
            return self._row

    with patch("orchestrator.storage_core.get_connection", return_value=FakeConn((1,))):
        asyncio.run(
            app_lifecycle.handle_sigma_knowledge_ready(
                {"payload": {"content": {"mission_id": "pack-rev:rev-1", "languages": ["py"]}}},
                app=app,
            )
        )
    with patch("orchestrator.storage_core.get_connection", return_value=FakeConn(None)):
        asyncio.run(
            app_lifecycle.handle_sigma_knowledge_ready(
                {"payload": {"content": {"mission_id": "pack-rev:rev-missing"}}},
                app=app,
            )
        )
    with patch("orchestrator.knowledge_lake.is_stocked", return_value=True):
        asyncio.run(
            app_lifecycle.handle_sigma_knowledge_ready(
                {"payload": {"content": {"mission_id": "m-1", "languages": ["python"]}}},
                app=app,
            )
        )
    with patch("orchestrator.knowledge_lake.is_stocked", return_value=False):
        asyncio.run(
            app_lifecycle.handle_sigma_knowledge_ready(
                {"payload": {"content": {"mission_id": "m-1"}}},
                app=app,
            )
        )

    # Delta: disabled, missing mission, unknown mission, pod audit, support verdict
    app.state.settings.event_driven_control_plane_enabled = False
    asyncio.run(app_lifecycle.handle_delta_audit_verdict({}, app=app))
    app.state.settings.event_driven_control_plane_enabled = True
    asyncio.run(app_lifecycle.handle_delta_audit_verdict({"payload": {}}, app=app))

    mission = MissionRecord(
        mission_id="m-2",
        state=MissionState.verified,
        prompt="p",
        created_at="2026-01-01T00:00:00Z",
        metadata={},
    )
    with patch.object(app_lifecycle.storage, "fetch_mission", return_value=None):
        asyncio.run(
            app_lifecycle.handle_delta_audit_verdict(
                {"payload": {"content": {"findings": {"mission_id": "missing"}}}},
                app=app,
            )
        )
    updated: list[dict[str, Any]] = []
    with (
        patch.object(app_lifecycle.storage, "fetch_mission", return_value=mission),
        patch.object(
            app_lifecycle.storage,
            "update_mission_metadata",
            side_effect=lambda _s, _m, md: updated.append(md),
        ),
    ):
        asyncio.run(
            app_lifecycle.handle_delta_audit_verdict(
                {
                    "sender": "AGENT-13-PODA-AUDIT",
                    "correlation_id": "delta-m-2-poda",
                    "payload": {"content": {"audit_result": "pass", "findings": {"pod": "A"}}},
                },
                app=app,
            )
        )
        asyncio.run(
            app_lifecycle.handle_delta_audit_verdict(
                {
                    "sender": "AGENT-05-SECURITY",
                    "correlation_id": "delta-m-2-security-qc",
                    "payload": {"content": {"audit_result": "fail"}},
                },
                app=app,
            )
        )
    assert updated[0][app_lifecycle.DELTA_AUDIT_GATE_KEY]["passed"] is True
    assert updated[1]["support_delta_verdicts"]["security_qc"]["passed"] is False

    # Rho: empty action & valid action
    asyncio.run(app_lifecycle.handle_rho_traffic_control({"payload": {}}))
    with patch(
        "orchestrator.broker_throttle.record_rho_throttle",
        return_value={"active": True, "max_workers": 1},
    ) as rec:
        asyncio.run(
            app_lifecycle.handle_rho_traffic_control(
                {"payload": {"rate_limit_action": "throttle", "agent_target": "global"}}
            )
        )
        rec.assert_called_once()

    # protocol_bus_consumer_loop: disabled
    app.state.settings.protocol_bus_consumer_enabled = False
    asyncio.run(app_lifecycle.protocol_bus_consumer_loop(app))

    # protocol_bus_consumer_loop: starts consumer then cancels cleanly
    app.state.settings.protocol_bus_consumer_enabled = True
    app.state.redis = object()
    started = asyncio.Event()
    stopped_flag: list[bool] = []

    class FakeConsumer:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        def stop(self) -> None:
            stopped_flag.append(True)

        async def start(self) -> None:
            started.set()
            await asyncio.sleep(10)

    async def _run_loop() -> None:
        with (
            patch.object(app_lifecycle, "ensure_runtime_ready", AsyncMock(return_value=(True, True))),
            patch("orchestrator.protocol_bus_consumer.ProtocolBusConsumer", FakeConsumer),
        ):
            task = asyncio.create_task(app_lifecycle.protocol_bus_consumer_loop(app))
            await started.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(_run_loop())
    assert stopped_flag == [True]


def test_app_lifecycle_background_loops_process_and_cancel() -> None:
    """Covers knowledge_pack_worker_loop and knowledge_lake_refresh_loop iterations & errors."""
    app = FastAPI()
    app.state.settings = _make_settings(knowledge_packs_enabled=True)

    # knowledge_pack_worker_loop: processed > 0, then cancelled on second sleep
    pack_sleeps = 0

    async def _pack_sleep(_delay: float) -> None:
        nonlocal pack_sleeps
        pack_sleeps += 1
        if pack_sleeps >= 2:
            raise asyncio.CancelledError()

    with (
        patch.object(app_lifecycle.asyncio, "sleep", _pack_sleep),
        patch.object(app_lifecycle, "ensure_runtime_ready", AsyncMock(return_value=(True, True))),
        patch("orchestrator.knowledge_pack_service.PostgresKnowledgePackStore", return_value=object()),
        patch(
            "orchestrator.knowledge_pack_worker.process_pending_jobs",
            return_value={"processed": 2},
        ) as proc_jobs,
    ):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(app_lifecycle.knowledge_pack_worker_loop(app))
    proc_jobs.assert_called_once()

    # knowledge_pack_worker_loop: disabled skips DB work; db not ready continues
    pack_sleeps = 0
    app.state.settings.knowledge_packs_enabled = False
    with patch.object(app_lifecycle.asyncio, "sleep", _pack_sleep):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(app_lifecycle.knowledge_pack_worker_loop(app))
    app.state.settings.knowledge_packs_enabled = True

    pack_sleeps = 0
    with (
        patch.object(app_lifecycle.asyncio, "sleep", _pack_sleep),
        patch.object(app_lifecycle, "ensure_runtime_ready", AsyncMock(return_value=(True, False))),
    ):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(app_lifecycle.knowledge_pack_worker_loop(app))

    # knowledge_lake_refresh_loop: runs fetch once, handles error, then cancels
    lake_sleeps = 0

    async def _lake_sleep(_delay: float) -> None:
        nonlocal lake_sleeps
        lake_sleeps += 1
        if lake_sleeps >= 3:
            raise asyncio.CancelledError()

    fetch_mock = AsyncMock(side_effect=[None, RuntimeError("transient fetch error")])
    with (
        patch.object(app_lifecycle.asyncio, "sleep", _lake_sleep),
        patch.object(app_lifecycle, "ensure_runtime_ready", AsyncMock(return_value=(True, True))),
        patch("orchestrator.is_agent.run_fetch_phase", fetch_mock),
    ):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(app_lifecycle.knowledge_lake_refresh_loop(app))
    assert fetch_mock.await_count == 2

    # protocol_bus_consumer_loop: handles unavailable redis then generic error then cancels
    bus_sleeps = 0

    async def _bus_sleep(_delay: float) -> None:
        nonlocal bus_sleeps
        bus_sleeps += 1
        if bus_sleeps >= 3:
            raise asyncio.CancelledError()

    app.state.redis = None
    with (
        patch.object(app_lifecycle.asyncio, "sleep", _bus_sleep),
        patch.object(
            app_lifecycle,
            "ensure_runtime_ready",
            AsyncMock(side_effect=[(False, False), RuntimeError("loop boom")]),
        ),
    ):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(app_lifecycle.protocol_bus_consumer_loop(app))


# ---------------------------------------------------------------------------
# 3. sandbox_validators.py & sandbox_exec.py
# ---------------------------------------------------------------------------


def _valid_compose_doc() -> dict[str, Any]:
    return {
        "networks": {"isolated": {"internal": True}},
        "services": {
            "runner": {
                "image": "python:3.11-slim",
                "read_only": True,
                "user": "65534:65534",
                "cap_drop": ["ALL"],
                "security_opt": ["no-new-privileges:true"],
                "pids_limit": 128,
                "mem_limit": "256m",
                "cpus": 1.0,
                "tmpfs": ["/tmp:size=64m,mode=1777,exec"],
                "volumes": ["/sandbox-workspaces/ws-1:/workspace:ro"],
            }
        },
    }


@pytest.mark.parametrize(
    ("mutator", "match"),
    [
        (lambda d: d["services"]["runner"].__setitem__("build", "."), "build"),
        (lambda d: d["services"]["runner"].__setitem__("extends", {"service": "x"}), "extends"),
        (lambda d: d["services"]["runner"].__setitem__("volumes_from", ["other"]), "volumes_from"),
        (lambda d: d["services"]["runner"].__setitem__("extra_hosts", ["a:1.2.3.4"]), "extra_hosts"),
        (lambda d: d["services"]["runner"].__setitem__("ports", ["8080:8080"]), "ports"),
        (lambda d: d["services"]["runner"].__setitem__("cgroup_parent", "/host"), "cgroup_parent"),
        (lambda d: d["services"]["runner"].__setitem__("cap_add", ["NET_ADMIN"]), "cap_add"),
        (lambda d: d["services"]["runner"].__setitem__("devices", ["/dev/kvm"]), "devices"),
        (lambda d: d["services"]["runner"].__setitem__("mem_swap_limit", "512m"), "mem_swap_limit"),
        (lambda d: d["networks"]["isolated"].__setitem__("internal", False), "internal"),
        (
            lambda d: d["services"]["runner"].__setitem__(
                "volumes", ["/var/lib/docker/volumes/x:/workspace:ro"]
            ),
            "/var/lib/docker",
        ),
        (
            lambda d: d["services"]["runner"].__setitem__("volumes", ["myvol:/workspace:ro"]),
            "named or relative",
        ),
        (
            lambda d: d["services"]["runner"].__setitem__(
                "volumes", ["C:\\Users\\evil:/workspace:ro"]
            ),
            "Windows drive",
        ),
    ],
)
def test_rqca_compose_validation_rejects_unsafe_directives(
    tmp_path: Path,
    mutator: Any,
    match: str,
) -> None:
    """Locks in every c4dc5066 compose hardening rejection rule."""
    doc = _valid_compose_doc()
    mutator(doc)
    manifest = tmp_path / "docker-compose.yml"
    manifest.write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(ValueError, match=match):
        sandbox_validators._validate_rqca_compose_file(manifest)


def test_rqca_compose_validation_accepts_hardened_manifest(tmp_path: Path) -> None:
    manifest = tmp_path / "docker-compose.yml"
    manifest.write_text(yaml.safe_dump(_valid_compose_doc()), encoding="utf-8")
    sandbox_validators._validate_rqca_compose_file(manifest)


def test_verify_symlink_containment_blocks_nonexistent_child_under_symlink(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    link = root / "escape"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks unavailable in this environment")

    nonexistent_child = link / "nested" / "file.py"
    with pytest.raises(ValueError, match="outside allowed root"):
        sandbox_validators._verify_symlink_containment(
            str(nonexistent_child), str(root), label="workspace"
        )


def test_sandbox_auth_headers_empty_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("INTERNAL_SERVICE_API_KEY", raising=False)
    assert sandbox_exec._sandbox_auth_headers() == {}
    monkeypatch.setenv("INTERNAL_SERVICE_API_KEY", "secret-token")
    assert sandbox_exec._sandbox_auth_headers() == {"Authorization": "Bearer secret-token"}


# ---------------------------------------------------------------------------
# 4. dependency_provisioner_manifests.py & dependency_provisioner_unpack.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "resolved_url",
    [
        "https://evil.example.com/pkg-1.0.0.tgz",
        "http://registry.npmjs.org/pkg/-/pkg-1.0.0.tgz",
        "git+ssh://git@github.com/org/repo.git",
        "file:../local-pkg",
    ],
)
def test_package_lock_rejects_disallowed_resolved_urls(tmp_path: Path, resolved_url: str) -> None:
    lock_path = tmp_path / "package-lock.json"
    lock_path.write_text(
        json.dumps(
            {
                "packages": {
                    "node_modules/bad": {"resolved": resolved_url},
                }
            }
        ),
        encoding="utf-8",
    )
    errors = dependency_provisioner_manifests._validate_package_lock_deps(lock_path)
    assert errors, f"Expected rejection for {resolved_url!r}"


def test_package_lock_accepts_https_npm_registry(tmp_path: Path) -> None:
    lock_path = tmp_path / "package-lock.json"
    lock_path.write_text(
        json.dumps(
            {
                "packages": {
                    "node_modules/ok": {
                        "resolved": "https://registry.npmjs.org/ok/-/ok-1.0.0.tgz"
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    assert dependency_provisioner_manifests._validate_package_lock_deps(lock_path) == []


def test_stage_npm_manifest_files_refuses_symlinks_and_escapes(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    outside = tmp_path / "outside"
    stage = tmp_path / "stage"
    ws.mkdir()
    outside.mkdir()
    ext_pkg = outside / "package.json"
    ext_pkg.write_text('{"name":"evil"}', encoding="utf-8")

    # Symlink refusal
    pkg_link = ws / "package.json"
    try:
        os.symlink(ext_pkg, pkg_link)
    except OSError:
        pytest.skip("symlinks unavailable in this environment")
    with pytest.raises(ValueError, match="symlinked npm manifest"):
        dependency_provisioner_unpack._stage_npm_manifest_files(ws, stage)

    # Realpath escape check (even if is_symlink() is False, e.g., mount/junction)
    pkg_link.unlink()
    real_pkg = ws / "package.json"
    real_pkg.write_text('{"name":"ok"}', encoding="utf-8")
    orig_realpath = os.path.realpath

    def _fake_realpath(p: str) -> str:
        if p.endswith("package.json"):
            return str(ext_pkg)
        return orig_realpath(p)

    with patch("orchestrator.dependency_provisioner_unpack.os.path.realpath", _fake_realpath):
        with pytest.raises(ValueError, match="escaping workspace"):
            dependency_provisioner_unpack._stage_npm_manifest_files(ws, stage)


# ---------------------------------------------------------------------------
# 5. workspace_api.py — security + review/tree/read coverage
# ---------------------------------------------------------------------------


def _make_zip_b64(files: dict[str, bytes]) -> str:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def test_bundle_selected_review_files_refuses_symlink_escape(tmp_path: Path) -> None:
    ws_dir = tmp_path / "ws"
    outside = tmp_path / "secret.txt"
    ws_dir.mkdir()
    outside.write_text("TOP SECRET", encoding="utf-8")
    link = ws_dir / "leak.txt"
    try:
        os.symlink(outside, link)
    except OSError:
        pytest.skip("symlinks unavailable in this environment")

    fake_ws = SimpleNamespace(workspace_dir=ws_dir)
    meta = {"leak.txt": {"language": "Text", "bytes": 10, "estimated_lines": 1}}
    with pytest.raises(HTTPException) as exc_info:
        workspace_api._bundle_selected_review_files(fake_ws, [("leak.txt", "include")], meta)
    assert exc_info.value.status_code == 400


def test_workspace_api_helpers_and_review_flows(tmp_path: Path) -> None:
    """Covers import validation, review bundling, tree listing, and file reads."""
    # Helper validators
    with pytest.raises(HTTPException):
        workspace_api._normalize_subdirectory("../escape")
    with pytest.raises(HTTPException):
        workspace_api._normalize_subdirectory("/" + "a" * 260)
    assert workspace_api._clamp_max_files("not-an-int", 50) == 50
    assert workspace_api._clamp_max_files(999999) == 5000
    assert workspace_api._requested_language_from_path("app.py") == "python"
    assert workspace_api._is_likely_binary_text("") is False
    assert workspace_api._is_likely_binary_text("a\x00\x00\x00") is True
    long_excerpt = workspace_api._content_excerpt("x" * 2000)
    assert long_excerpt.endswith("...[truncated]")

    # _create_git_workspace validation errors
    for bad_url in ("", "file:///tmp/repo", "ext::sh -c id", "-upload-pack", str(tmp_path)):
        with pytest.raises(HTTPException) as exc_git:
            workspace_api._create_git_workspace(
                bad_url,
                explicit_id=None,
                display_name=None,
                source_ref=None,
                subdirectory="/",
                settings=None,
            )
        assert exc_git.value.status_code == 400

    # _create_workspace_for_import branches
    with pytest.raises(HTTPException):
        workspace_api._create_workspace_for_import(
            archive_b64="",
            local_path="",
            git_url="",
            source_type="zip",
            explicit_id=None,
            display_name=None,
            source_ref=None,
            subdirectory="/",
            settings=None,
        )
    with pytest.raises(HTTPException):
        workspace_api._create_workspace_for_import(
            archive_b64="!!!not-b64!!!",
            local_path="",
            git_url="",
            source_type="zip",
            explicit_id=None,
            display_name=None,
            source_ref=None,
            subdirectory="/",
            settings=None,
        )
    with pytest.raises(HTTPException) as exc_422:
        workspace_api._create_workspace_for_import(
            archive_b64="",
            local_path="",
            git_url="",
            source_type="",
            explicit_id=None,
            display_name=None,
            source_ref=None,
            subdirectory="/",
            settings=None,
        )
    assert exc_422.value.status_code == 422

    # Build a fake MissionWorkspace backed by tmp_path
    ws_dir = tmp_path / "repo"
    ws_dir.mkdir()
    (ws_dir / "main.py").write_text("print('hello')\n" * 5, encoding="utf-8")
    (ws_dir / "big.txt").write_text("z" * 90_000, encoding="utf-8")
    (ws_dir / "bin.dat").write_bytes(b"\x00\x01\x02\x03\x04\x05")

    ws_entries = [
        {"path": "main.py", "language": "Python", "bytes": 75, "size_bytes": 75, "estimated_lines": 5},
        {"path": "big.txt", "language": "Text", "bytes": 90_000, "size_bytes": 90_000, "estimated_lines": 1},
        {"path": "bin.dat", "language": "Binary", "bytes": 6, "size_bytes": 6, "estimated_lines": 0},
    ]
    fake_ws = SimpleNamespace(
        workspace_id="ws-demo",
        workspace_dir=ws_dir,
        base_commit="abc123def4567890",
        branch_name="mission/m-1",
        metadata={"display_name": "demo", "source_ref": "main", "source_type": "custom"},
        list_files=lambda subdirectory="/": ws_entries,
        current_head=lambda: "def987654321",
        modified_files=lambda _rev: ["main.py", "__pycache__/x.pyc"],
        read_file=lambda p, revision=None: (
            "print('old')\n" if revision else (ws_dir / p).read_text(encoding="utf-8")
        ),
    )

    with (
        patch.object(workspace_api.MissionWorkspace, "create_from_zip", return_value=fake_ws),
        patch("orchestrator.workspace_indexer.index_workspace", return_value={"index_stats": {"total_chunks": 2}}),
        patch("orchestrator.aim_generator.generate_workspace_aim", return_value={"primary_language": "python"}),
    ):
        imported = workspace_api.import_workspace_from_payload(
            {"archive_base64": _make_zip_b64({"main.py": b"print(1)"})},
            settings=None,
        )
    assert imported["repository"]["workspace_id"] == "ws-demo"
    assert imported["stats"]["total_files"] == 3

    # Security error in import maps to HTTP 400
    with patch.object(
        workspace_api, "_create_workspace_for_import", side_effect=WorkspaceSecurityError("bad zip")
    ):
        with pytest.raises(HTTPException) as exc_imp:
            workspace_api.import_workspace_from_payload({}, settings=None)
        assert exc_imp.value.status_code == 400

    # _open_workspace_for_review error mapping (400 vs 404)
    with patch.object(
        workspace_api.MissionWorkspace,
        "fork_from_head",
        side_effect=WorkspaceError("no files to resume"),
    ):
        with pytest.raises(HTTPException) as exc_fork:
            workspace_api._open_workspace_for_review("ws-demo", {"fork_from_head": True}, None)
        assert exc_fork.value.status_code == 400
    with patch.object(
        workspace_api.MissionWorkspace, "open", side_effect=WorkspaceError("missing")
    ):
        with pytest.raises(HTTPException) as exc_open:
            workspace_api._open_workspace_for_review("ws-demo", {}, None)
        assert exc_open.value.status_code == 404

    # review_workspace_from_payload validation + full happy path
    with patch.object(workspace_api.MissionWorkspace, "open", return_value=fake_ws):
        with pytest.raises(HTTPException):
            workspace_api.review_workspace_from_payload(
                "ws-demo", {"mission_type": "invalid"}, settings=None
            )
        with pytest.raises(HTTPException):
            workspace_api.review_workspace_from_payload(
                "ws-demo", {"mission_type": "update", "description": "x"}, settings=None
            )
        review = workspace_api.review_workspace_from_payload(
            "ws-demo",
            {
                "mission_type": "update",
                "description": "update main module",
                "selected_files": [
                    {"path": "main.py", "overlay_action": "include"},
                    {"path": "big.txt", "overlay_action": "include"},
                    {"path": "bin.dat", "overlay_action": "reference"},
                ],
            },
            settings=None,
        )
    assert review["source_stats"]["unavailable_files"] == 1
    assert review["source_stats"]["truncated_files"] == 1
    assert review["requested_target_language"] == "python"

    # build_mission_workspace_tree: with workspace and with fallback artifacts
    mission = SimpleNamespace(mission_id="m-1", metadata={})
    with patch.object(workspace_api, "workspace_from_mission_metadata", return_value=fake_ws):
        tree = workspace_api.build_mission_workspace_tree(mission, settings=None)
    assert tree["modified_files"] == ["main.py"]

    artifact_records = [
        {
            "artifact_type": "generated_code",
            "artifact_text": "## FILE app.py\nprint(1)\n## FILE __pycache__/a.pyc\nbad\n",
        }
    ]
    with patch.object(workspace_api, "workspace_from_mission_metadata", return_value=None):
        fb_tree = workspace_api.build_mission_workspace_tree(
            mission, settings=None, artifact_records=artifact_records
        )
    assert [f["path"] for f in fb_tree["files"]] == ["app.py"]

    # read_mission_workspace_file: traversal 400, workspace hit, fallback hit & miss
    with pytest.raises(HTTPException) as exc_sec:
        workspace_api.read_mission_workspace_file(mission, "../etc/passwd", settings=None)
    assert exc_sec.value.status_code == 400
    with patch.object(workspace_api, "workspace_from_mission_metadata", return_value=fake_ws):
        data = workspace_api.read_mission_workspace_file(mission, "main.py", settings=None)
        assert data["modified"] is True
    with patch.object(workspace_api, "workspace_from_mission_metadata", return_value=None):
        fb_file = workspace_api.read_mission_workspace_file(
            mission, "app.py", settings=None, artifact_records=artifact_records
        )
        assert "print(1)" in fb_file["content"]
        with pytest.raises(HTTPException) as exc_miss:
            workspace_api.read_mission_workspace_file(
                mission, "nope.py", settings=None, artifact_records=artifact_records
            )
        assert exc_miss.value.status_code == 404


# ---------------------------------------------------------------------------
# 6. dependency_absorption_helpers.py & dependency_absorption.py
# ---------------------------------------------------------------------------


def test_validate_js_syntax_timeout_vs_missing_node() -> None:
    """TimeoutExpired MUST return False while FileNotFoundError returns True."""
    with patch.object(
        dependency_absorption_helpers.subprocess,
        "run",
        side_effect=subprocess.TimeoutExpired(cmd=["node", "--check"], timeout=5),
    ):
        assert dependency_absorption_helpers.validate_js_syntax("const x = 1;") is False

    with patch.object(
        dependency_absorption_helpers.subprocess,
        "run",
        side_effect=FileNotFoundError("node not found"),
    ):
        assert dependency_absorption_helpers.validate_js_syntax("const x = 1;") is True

    with patch.object(
        dependency_absorption_helpers.subprocess,
        "run",
        side_effect=OSError("exec error"),
    ):
        assert dependency_absorption_helpers.validate_js_syntax("const x = 1;") is True

    assert dependency_absorption_helpers.validate_js_syntax("   ") is True


def test_dependency_absorption_and_helpers_branches() -> None:
    """Exercises classification, splicing, manifests, LLM fallback, and hygiene checks."""
    h = dependency_absorption_helpers

    assert h._detect_used_symbols("x", "", "python") == []
    assert h._detect_used_symbols("import foo as f\nfrom foo import bar, baz", "foo", "python") == [
        "bar",
        "baz",
        "f",
    ]
    assert h._detect_used_symbols("import x from 'left-pad'", "left-pad", "javascript") == [
        "left-pad"
    ]
    assert h._detect_used_symbols("x", "left-pad", "go") == []

    # _splice_replacement edge cases
    assert h._splice_replacement(source="x=1", library="a", language="python", replacement={})[1] == "skipped"
    assert (
        h._splice_replacement(
            source="import foo\n",
            library="foo",
            language="python",
            replacement={"replacement_code": "def broken(:"},
        )[1]
        == "syntax_error"
    )
    with patch.object(h, "validate_js_syntax", return_value=False):
        assert (
            h._splice_replacement(
                source="import x from 'foo';",
                library="foo",
                language="javascript",
                replacement={"replacement_code": "const bad = ;"},
            )[1]
            == "syntax_error"
        )
    assert (
        h._splice_replacement(
            source="x",
            library="foo",
            language="rust",
            replacement={"replacement_code": "fn f() {}"},
        )[1]
        == "unsupported"
    )

    # Classification outcomes across families and licenses
    assert h._classification_outcome("tiny", "gpl-3.0")[0] == "block"
    assert h._classification_outcome("json", None)[0] == "keep"
    assert h._classification_outcome("lodash", None)[0] == "replace"
    assert h._classification_outcome("left-pad", None)[0] == "absorb"
    assert h._classification_outcome("custom-unknown", None)[0] == "keep"
    assert h._clean_name("@scope/pkg@1.2.3") == "@scope/pkg"
    assert h._clean_name("") == ""
    assert h._absorption_status({"blocking": True}, []) == "blocked"
    assert h._absorption_status({"blocking": False}, [{"status": "gated"}]) == "gated"
    assert h._absorption_status({"blocking": False}, []) == "not_applicable"
    recs = h._recommendations(
        [{"safety_blocked": True, "decision": "wrap"}, {"safety_blocked": False, "decision": "pin"}],
        [{"status": "gated"}],
    )
    assert len(recs) == 4

    # Manifest parsing helpers (including malformed JSON)
    found: list[tuple[str, str]] = []
    add = lambda name, source="", ecosystem="unknown", version=None: found.append((name, source))  # noqa: E731
    h._add_package_metadata({"dependencies": ["alpha"], "devDependencies": {"beta": "1.0"}}, add)
    h._add_source_bundle_manifests(
        "## FILE package.json\n{invalid\n"
        "## FILE requirements.txt\n# comment\n-r other.txt\nrequests>=2.0\n"
        "## FILE pyproject.toml\n[project]\ndependencies = [\"click>=8.0\"]\n",
        add,
    )
    names = {n for n, _ in found}
    assert {"alpha", "beta", "requests", "click"}.issubset(names)

    # dependency_absorption.py high-level functions
    assert dependency_absorption.mission_requires_dependency_absorption("bad") is False
    assert dependency_absorption.mission_requires_dependency_absorption(
        {"mission_type": "REDUCE_DEPENDENCIES"}
    ) is True
    assert dependency_absorption.mission_requires_dependency_absorption({"dependencies": ["slugify"]}) is True

    # execute_absorption: unsupported, nothing_to_absorb, empty replacement, spliced ok
    res_skip = asyncio.run(
        dependency_absorption.execute_absorption(
            mission_id="m", source_code="x", language="rust", absorption_report={}, settings=None
        )
    )
    assert res_skip["status"] == "skipped"
    res_none = asyncio.run(
        dependency_absorption.execute_absorption(
            mission_id="m",
            source_code="x",
            language="python",
            absorption_report={"planned_replacements": []},
            settings=None,
        )
    )
    assert res_none["status"] == "nothing_to_absorb"
    res_unsup = asyncio.run(
        dependency_absorption.execute_absorption(
            mission_id="m",
            source_code="import mystery\n",
            language="python",
            absorption_report={
                "planned_replacements": [{"name": "mystery", "status": "ready_for_planning"}]
            },
            settings=None,
        )
    )
    assert res_unsup["splices"][0]["status"] == "unsupported"
    res_ok = asyncio.run(
        dependency_absorption.execute_absorption(
            mission_id="m",
            source_code="from slugify import slugify\nprint(slugify('Hi There'))\n",
            language="python",
            absorption_report={
                "planned_replacements": [{"name": "slugify", "status": "ready_for_planning"}]
            },
            settings=None,
        )
    )
    assert res_ok["status"] == "executed"
    assert res_ok["absorption_count"] == 1

    # _generate_replacement_code deterministic + _extract_replacement_code_text + _replacement_syntax_valid
    assert "def left_pad" in asyncio.run(
        dependency_absorption._generate_replacement_code(
            library="left-pad", used_symbols=["left_pad"], language="python"
        )
    )["replacement_code"]
    assert dependency_absorption._extract_replacement_code_text({"code": "def f(): return 1"}) == "def f(): return 1"
    assert dependency_absorption._extract_replacement_code_text({"code": "short"}) == ""
    assert dependency_absorption._extract_replacement_code_text("def g(): return 2") == "def g(): return 2"
    assert dependency_absorption._extract_replacement_code_text(123) == ""
    assert dependency_absorption._replacement_syntax_valid("def ok(): pass", "python") is True
    assert dependency_absorption._replacement_syntax_valid("def (:", "python") is False
    assert dependency_absorption._replacement_syntax_valid("anything", "javascript") is True

    # _llm_generate_replacement success & error fallback
    with (
        patch("orchestrator.llm_delegation._agent_recommendation", return_value={"model": "m"}),
        patch(
            "orchestrator.llm_delegation._call_with_recommendation",
            AsyncMock(return_value=({"replacement_code": "# DEPABS\ndef mylib(x): return x"}, "p", "m", {})),
        ),
    ):
        llm_ok = asyncio.run(
            dependency_absorption._llm_generate_replacement(
                library="mylib",
                normalized="mylib",
                used_symbols=["mylib"],
                language="python",
                settings=SimpleNamespace(),
                mission_id="m-1",
            )
        )
    assert llm_ok["source"] == "llm"

    with (
        patch("orchestrator.llm_delegation._agent_recommendation", return_value={}),
        patch(
            "orchestrator.llm_delegation._call_with_recommendation",
            AsyncMock(side_effect=RuntimeError("llm down")),
        ),
    ):
        llm_err = asyncio.run(
            dependency_absorption._llm_generate_replacement(
                library="mylib",
                normalized="mylib",
                used_symbols=[],
                language="python",
                settings=SimpleNamespace(),
                mission_id="m-1",
            )
        )
    assert llm_err["replacement_code"] == ""

    # Hygiene check
    hygiene = dependency_absorption.run_dependency_hygiene_check(
        {
            "dependencies": ["requests"],
            "files": [
                {"path": "requirements.txt", "content": "requests\nclick==8.1.7\n"},
                {"path": "package.json", "content": json.dumps({"dependencies": {"a": "*"}})},
                {"path": "Cargo.toml", "content": '[dependencies]\nserde = "latest"\n'},
            ],
        },
        language="python",
    )
    assert hygiene["passed"] is False
    assert hygiene["findings_count"] == 3


# ---------------------------------------------------------------------------
# 7. milvus_store.py & qdrant_store.py — point_exists logging + branch cov
# ---------------------------------------------------------------------------


def _store_settings(**overrides: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "qdrant_enabled": True,
        "qdrant_url": "http://qdrant:6333",
        "qdrant_collection": "col_test",
        "qdrant_vector_size": 4,
        "qdrant_api_key": "qk",
        "qdrant_timeout_seconds": 2.0,
        "milvus_enabled": True,
        "milvus_uri": "http://milvus:19530",
        "milvus_collection": "col_test",
        "milvus_vector_size": 4,
        "milvus_token": "mtok",
        "milvus_timeout_seconds": 2.0,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_qdrant_point_exists_logs_warning_on_error_but_quiet_on_404(
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = _store_settings()
    qdrant_store._COLLECTION_CACHE.add(qdrant_store._cache_key(settings))  # type: ignore[arg-type]

    err_404 = HTTPError("http://qdrant/p", 404, "Not Found", {}, None)  # type: ignore[arg-type]
    with (
        caplog.at_level(logging.WARNING, logger="orchestrator.qdrant_store"),
        patch.object(qdrant_store, "_request_json", side_effect=err_404),
    ):
        assert qdrant_store.point_exists(settings, "m1", "k1") is False  # type: ignore[arg-type]
    assert caplog.records == []

    err_500 = HTTPError("http://qdrant/p", 500, "Server Error", {}, None)  # type: ignore[arg-type]
    with (
        caplog.at_level(logging.WARNING, logger="orchestrator.qdrant_store"),
        patch.object(qdrant_store, "_request_json", side_effect=err_500),
    ):
        assert qdrant_store.point_exists(settings, "m1", "k1") is False  # type: ignore[arg-type]
    assert any("HTTP error" in r.message for r in caplog.records)

    caplog.clear()
    with (
        caplog.at_level(logging.WARNING, logger="orchestrator.qdrant_store"),
        patch.object(qdrant_store, "_request_json", side_effect=RuntimeError("conn reset")),
    ):
        assert qdrant_store.point_exists(settings, "m1", "k1") is False  # type: ignore[arg-type]
    assert any("point_exists failed" in r.message for r in caplog.records)


def test_qdrant_store_branches() -> None:
    settings = _store_settings()
    disabled = _store_settings(qdrant_enabled=False)
    assert qdrant_store.qdrant_ready(disabled) is False  # type: ignore[arg-type]
    assert qdrant_store.point_exists(disabled, "m", "k") is False  # type: ignore[arg-type]
    assert qdrant_store.search_knowledge(disabled, [1.0, 2.0]) == []  # type: ignore[arg-type]
    qdrant_store.ensure_collection(disabled)  # type: ignore[arg-type]

    assert qdrant_store._is_qdrant_already_exists_error(
        HTTPError("http://q", 409, "Conflict", {}, None)  # type: ignore[arg-type]
    )
    assert qdrant_store._is_qdrant_already_exists_error(SimpleNamespace(code=409))  # type: ignore[arg-type]
    assert qdrant_store._is_qdrant_already_exists_error(RuntimeError("already exists"))

    qdrant_store._COLLECTION_CACHE.discard(qdrant_store._cache_key(settings))  # type: ignore[arg-type]
    with patch.object(qdrant_store, "_request_json", return_value={"result": {"id": "abc"}}):
        assert qdrant_store.qdrant_ready(settings) is True  # type: ignore[arg-type]
        assert qdrant_store.point_exists(settings, "m", "k") is True  # type: ignore[arg-type]

    with patch.object(
        qdrant_store,
        "_request_json",
        return_value={
            "result": [
                "not-a-dict",
                {"id": "p1", "payload": "bad"},
                {
                    "id": "p2",
                    "score": 0.9,
                    "payload": {"mission_id": "m", "knowledge_id": "k", "content": {"a": 1}, "created_at": "t"},
                },
            ]
        },
    ):
        hits = qdrant_store.search_knowledge(settings, [1.0, 0.0, 0.0, 0.0], mission_id="m")  # type: ignore[arg-type]
    assert len(hits) == 1 and hits[0]["backend"] == "qdrant"


def test_milvus_point_exists_logs_warning_on_error(caplog: pytest.LogCaptureFixture) -> None:
    settings = _store_settings()
    milvus_store._COLLECTION_CACHE.add(milvus_store._cache_key(settings))  # type: ignore[arg-type]

    fake_client = MagicMock()
    fake_client.query.side_effect = RuntimeError("milvus rpc failed")
    with (
        caplog.at_level(logging.WARNING, logger="orchestrator.milvus_store"),
        patch.object(milvus_store, "_client", return_value=fake_client),
    ):
        assert milvus_store.point_exists(settings, "m1", "k1") is False  # type: ignore[arg-type]
    assert any("point_exists query failed" in r.message for r in caplog.records)


def test_milvus_store_branches() -> None:
    settings = _store_settings()
    disabled = _store_settings(milvus_enabled=False)
    assert milvus_store.milvus_ready(disabled) is False  # type: ignore[arg-type]
    assert milvus_store.point_exists(disabled, "m", "k") is False  # type: ignore[arg-type]
    assert milvus_store.search_knowledge(disabled, [1.0]) == []  # type: ignore[arg-type]
    milvus_store.ensure_collection(disabled)  # type: ignore[arg-type]

    # _payload_to_record edge cases
    assert milvus_store._payload_to_record({"content": "{bad"})["content"] == {}
    assert milvus_store._payload_to_record({"content": 123})["content"] == {}

    # _compact_milvus_content truncates oversized payloads strictly under cap
    big = {"language": "python", "combined_text": "word " * 20_000}
    compact = milvus_store._compact_milvus_content(big, max_bytes=2048)
    assert len(compact.encode("utf-8")) <= 2048
    assert json.loads(compact)["_milvus_truncated"] is True

    # _client caching & missing pymilvus
    milvus_store._CLIENT_CACHE.clear()
    with patch.object(milvus_store, "MilvusClient", None):
        with pytest.raises(RuntimeError, match="pymilvus"):
            milvus_store._client(settings)  # type: ignore[arg-type]

    fake_cls = MagicMock(return_value=MagicMock())
    with patch.object(milvus_store, "MilvusClient", fake_cls):
        c1 = milvus_store._client(settings)  # type: ignore[arg-type]
        c2 = milvus_store._client(settings)  # type: ignore[arg-type]
    assert c1 is c2
    milvus_store._CLIENT_CACHE.clear()

    # milvus_ready detects missing & unloaded collection when already cached
    key = milvus_store._cache_key(settings)  # type: ignore[arg-type]
    milvus_store._COLLECTION_CACHE.add(key)
    fake_client = MagicMock()
    fake_client.has_collection.return_value = False
    with patch.object(milvus_store, "_client", return_value=fake_client):
        assert milvus_store.milvus_ready(settings) is False  # type: ignore[arg-type]

    milvus_store._COLLECTION_CACHE.add(key)
    fake_client.has_collection.return_value = True
    fake_client.get_load_state.return_value = {"state": "Unloaded"}
    with patch.object(milvus_store, "_client", return_value=fake_client):
        assert milvus_store.milvus_ready(settings) is False  # type: ignore[arg-type]

    # list_knowledge & search_knowledge
    fake_client.query.return_value = [
        "bad-row",
        {"knowledge_id": "k1", "content": {"ok": True}, "created_at": "2026-01-01"},
    ]
    fake_client.search.return_value = [
        [
            {"entity": {"mission_id": "m", "knowledge_id": "k1", "content": "{}"}, "score": 0.77},
            "not-a-hit",
        ]
    ]
    with patch.object(milvus_store, "_client", return_value=fake_client):
        listed = milvus_store.list_knowledge(settings, "m", 10)  # type: ignore[arg-type]
        hits = milvus_store.search_knowledge(settings, [1.0, 0.0, 0.0, 0.0], mission_id="m")  # type: ignore[arg-type]
    assert len(listed) == 1 and listed[0]["mission_id"] == "m"
    assert len(hits) == 1 and hits[0]["score"] == 0.77


# ---------------------------------------------------------------------------
# 8. audit_worker/main.py — _post_audit logs warning on httpx.HTTPError
# ---------------------------------------------------------------------------


def test_audit_worker_post_audit_logs_warning_on_http_error() -> None:
    audit_dir = str(Path(__file__).resolve().parents[2] / "services" / "audit-worker")
    if audit_dir not in sys.path:
        sys.path.insert(0, audit_dir)
    from audit_worker import main as audit_main

    captured: list[logging.LogRecord] = []

    class CaptureHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured.append(record)

    class FailingAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FailingAsyncClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(self, *_args: Any, **_kwargs: Any) -> httpx.Response:
            raise httpx.ConnectError("orchestrator unreachable")

    handler = CaptureHandler(level=logging.WARNING)
    audit_main.LOGGER.addHandler(handler)
    try:
        with (
            patch.object(audit_main.httpx, "AsyncClient", FailingAsyncClient),
            patch.object(audit_main.asyncio, "sleep", AsyncMock()),
            patch.object(audit_main, "REQUEST_MAX_RETRIES", 2),
        ):
            ok = asyncio.run(audit_main._post_audit("m-1", "PASS", "summary", {"result": "PASS"}))
    finally:
        audit_main.LOGGER.removeHandler(handler)

    assert ok is False
    warnings = [
        r.getMessage() for r in captured if "failed posting audit report" in r.getMessage()
    ]
    assert len(warnings) == 2


# ---------------------------------------------------------------------------
# 9. workspace_versions.py — logs warning on WorkspaceSecurityError skips
# ---------------------------------------------------------------------------


def test_workspace_versions_logs_warning_on_security_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="orchestrator.workspace_versions"):
        extracted = workspace_versions._extract_structured_output_files(
            [{"path": "../escape.py", "content": "evil"}]
        )
        assert extracted == {}
        assert any("skipping unsafe structured output path" in r.message for r in caplog.records)

        caplog.clear()
        with patch.object(
            workspace_versions,
            "validate_workspace_rel_path",
            side_effect=WorkspaceSecurityError("unsafe bundle path"),
        ):
            bundle = workspace_versions._extract_bundle_code_files(
                {},
                "## FILE escape.py\nevil\n",
                set(),
                set(),
            )
        assert bundle == {}
        assert any("skipping unsafe bundle path" in r.message for r in caplog.records)

        caplog.clear()
        fallback = workspace_versions._extract_bundle_code_files(
            {"filename": "../bad.py"},
            "print('plain code without headers')",
            set(),
            set(),
        )
        assert fallback == {}
        assert any("skipping unsafe fallback output filename" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# 10. equivalence_verifier_helpers.py — remaining branch coverage
# ---------------------------------------------------------------------------


def test_equivalence_verifier_helpers_branches() -> None:
    eq = equivalence_verifier_helpers

    # Accepted non-target language passes; unaccepted fails
    assert (
        eq._check_language_alignment({"language": "css"}, "javascript", {"javascript", "css"})[
            "status"
        ]
        == "pass"
    )
    assert (
        eq._check_language_alignment({"language": "ruby"}, "javascript", {"javascript"})["status"]
        == "fail"
    )
    assert (
        eq._check_language_content_signature({"generated_code": "   "}, "rust")["status"]
        == "manual_review"
    )
    assert (
        eq._check_language_content_signature(
            {
                "generated_code": (
                    "## FILE main.rs\nfn main() {}\n"
                    "## FILE helper.py\ndef f(self):\n    import os\n    elif True: pass\n"
                )
            },
            "rust",
        )["status"]
        == "pass"
    )

    # Acceptance criteria: none, pass, manual_review
    assert eq._check_acceptance_criteria({}, {}, {})["status"] == "manual_review"
    assert (
        eq._check_acceptance_criteria(
            {"acceptance_criteria": ["Render tactical grid map"]},
            {},
            {"generated_code": "function renderTacticalGridMap() {}"},
        )["status"]
        == "pass"
    )
    assert eq._check_aim_consistency({}, {})["status"] == "manual_review"
    assert (
        eq._check_aim_consistency({"aim_id": "a1", "detected_languages": ["python"]}, {"language": "python"})[
            "status"
        ]
        == "pass"
    )

    assert eq._target_language(
        requested_target_language=None,
        mission_contract={"target_languages": ["", "go"]},
        generated_output={},
    ) == "go"
    assert eq._accepted_languages(
        requested_target_language="python",
        mission_contract={"target_languages": ["sql"]},
        target_language="python",
    ) == {"python", "sql"}
    assert eq._risk_level(checks=[], blocking=True) == "high"
    assert eq._risk_level(checks=[{"status": "fail"}], blocking=False) == "medium"
    assert eq._risk_level(checks=[{"status": "manual_review"}], blocking=False) == "medium"
    assert eq._risk_level(checks=[{"status": "pass"}], blocking=False) == "low"

    refs = eq._evidence_refs(
        {"feature_contract": {}, "mission_contract": {}, "application_intelligence_map": {}},
        [{"artifact_id": "a1", "artifact_type": "code", "digest_sha256": "abc"}],
    )
    assert len(refs) == 4

    assert eq._port_concept_coverage_checks([], {}) == []
    port_checks = eq._port_concept_coverage_checks(
        [
            {"domain": "billing", "concept": "invoice_total"},
            {"domain": "billing", "concept": "tax_rate"},
        ],
        {"generated_code": "fn invoice_total() -> i64 { 0 }"},
    )
    statuses = {c["check"]: c["status"] for c in port_checks}
    assert statuses["port_concept_preserved:billing.invoice_total"] == "pass"
    assert statuses["port_concept_preserved:billing.tax_rate"] == "manual_review"


# ---------------------------------------------------------------------------
# 11. expanded_roles_execution.py — remaining branch coverage
# ---------------------------------------------------------------------------


def test_expanded_roles_execution_branches() -> None:
    er = expanded_roles_execution

    # Pod E ignores unknown dialect
    pod_e = er.run_pod_e_legacy_analysis(
        mission_id="m-1",
        dialects=["unknown-dialect", "cobol"],
        source_code="EXEC SQL SELECT 1 END-EXEC.",
        file_paths=["legacy/app.cbl"],
    )
    assert pod_e["read_only"] is True
    assert pod_e["original_executed"] is False

    # Prebuild briefs: empty, deterministic, LLM ok, LLM fallback
    assert (
        asyncio.run(
            er.generate_prebuild_specialty_briefs(
                mission_id="m-1",
                role_plan={"selected_roles": []},
                prompt="hi",
                target_language="python",
                build_tier="full_v1",
            )
        )
        == {}
    )
    det_briefs = asyncio.run(
        er.generate_prebuild_specialty_briefs(
            mission_id="m-1",
            role_plan={"selected_roles": ["AGENT-44-ARCHITECT", "AGENT-56-PRIVACY"]},
            prompt="build app",
            target_language="python",
            build_tier="enterprise_grade",
            use_llm=False,
        )
    )
    assert det_briefs["AGENT-44-ARCHITECT"]["source"] == "deterministic"
    assert er._deterministic_brief_for_role(
        "AGENT-99-CUSTOM", reason="r", target_language="py", build_tier="full_v1", feature_contract=None
    )["directives"]

    with (
        patch("orchestrator.llm_delegation._agent_recommendation", return_value={"model": "m"}),
        patch(
            "orchestrator.llm_delegation.providers._call_with_agent_system",
            AsyncMock(return_value=({"directives": ["Rule 1", "Rule 2"]}, "google", "m", {})),
        ),
    ):
        llm_briefs = asyncio.run(
            er.generate_prebuild_specialty_briefs(
                mission_id="m-1",
                role_plan={"selected_roles": ["AGENT-44-ARCHITECT"]},
                prompt="build app",
                target_language="python",
                build_tier="full_v1",
                use_llm=True,
            )
        )
    assert llm_briefs["AGENT-44-ARCHITECT"]["source"] == "llm"

    with (
        patch("orchestrator.llm_delegation._agent_recommendation", return_value={"model": "m"}),
        patch(
            "orchestrator.llm_delegation.providers._call_with_agent_system",
            AsyncMock(side_effect=RuntimeError("boom")),
        ),
    ):
        fb_briefs = asyncio.run(
            er.generate_prebuild_specialty_briefs(
                mission_id="m-1",
                role_plan={"selected_roles": ["AGENT-44-ARCHITECT"]},
                prompt="build app",
                target_language="python",
                build_tier="full_v1",
                use_llm=True,
            )
        )
    assert fb_briefs["AGENT-44-ARCHITECT"]["source"] == "deterministic"

    # Prompt formatter & digest
    assert er.format_expanded_briefs_for_prompt(None) == ""
    formatted = er.format_expanded_briefs_for_prompt(
        {"specialty_briefs": det_briefs, "pod_e_analysis": pod_e}
    )
    assert "Expanded Specialist Guidance" in formatted
    assert "Pod E Legacy Discovery" in formatted
    assert er.compute_artifact_digest(None) == er.compute_artifact_digest({})

    # Requirement validation: empty, security/visual/test/build/default, stale invalidation
    no_reqs = er.run_independent_requirement_validation(mission_id="m-1", generated_output={})
    assert no_reqs["verdict"] == "NOT_EXECUTED"

    output = {
        "files": [
            {
                "path": "src/app.tsx",
                "content": (
                    "export function App(){ return <div><img src='x'/><div onClick={() => {}} /></div>; }\n"
                    "console.log(password)\n"
                    "/* TODO fix */\n"
                ),
            },
            {"path": "src/styles.css", "content": ".btn { outline: none; }"},
            {"path": "tests/app.test.tsx", "content": "test('render widget', () => {});"},
            {"path": "README.md", "content": "docs ignored"},
        ]
    }
    report = er.run_independent_requirement_validation(
        mission_id="m-1",
        generated_output=output,
        feature_contract={
            "acceptance_criteria": [
                "Security encryption check",
                "Visual layout contrast check",
                "Unit test suite covers render widget",
                "Compile build cleanly",
                "Dashboard renders cleanly",
            ]
        },
        runtime_qc_report={"passed": True, "verified_scope_detail": "tests"},
        security_qc_report={"verdict": "PASS"},
        visual_qc_report={"verdict": "FAIL"},
        previous_validation={"artifact_digest": "old-digest"},
    )
    assert report["stale_evidence_invalidated"] is True
    assert report["verdict"] == "FAIL"

    # Build stubbed & failed branches
    assert er._evaluate_build_requirement({}, True, True, 0.5, "abc")[0] == "unverified"
    assert er._evaluate_build_requirement({"passed": False}, False, False, 0.5, "abc")[0] == "failed"
    assert er._evaluate_test_requirement({"passed": True}, True, "build", False, "t", 0.5, 0.5, "abc")[0] == "unverified"
    assert er._evaluate_default_requirement("x", 0.6, False, True, "abc")[0] == "unverified"

    # All post-build verification roles
    post = er.run_postbuild_verification_roles(
        mission_id="m-1",
        role_plan={
            "selected_roles": [
                "AGENT-47-DATA-MIGRATION",
                "AGENT-49-PERFORMANCE",
                "AGENT-50-REVIEWER",
                "AGENT-51-DOCUMENTATION",
                "AGENT-52-ACCESSIBILITY",
                "AGENT-55-SRE",
                "AGENT-56-PRIVACY",
                "AGENT-60-VALIDATOR",
            ]
        },
        generated_output=output,
        metadata={
            "pod_audit_verdicts": {
                "poda": {
                    "findings": [
                        {"description": "src/app.tsx: unresolved TODO/FIXME/NotImplementedError stub"}
                    ]
                }
            },
            "documentation_pack": {"generated_paths": ["docs/GUIDE.md"]},
        },
    )
    assert post["AGENT-50-REVIEWER"]["deduplicated_against_pod_audit_count"] >= 1
    assert post["AGENT-52-ACCESSIBILITY"]["status"] == "WARN"
    assert post["AGENT-56-PRIVACY"]["status"] == "WARN"
    assert post["AGENT-51-DOCUMENTATION"]["status"] == "PASS"
