"""Tests for v3.0.0 pod-worker DLQ delivery cap, /livez, HTTP pooling, and trace linking."""

from __future__ import annotations

import asyncio
import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (str(ROOT), str(ROOT / "shared_runtime"), str(ROOT / "services" / "pod-worker")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

pod_main = importlib.import_module("pod_worker.main")
pod_consumer = importlib.import_module("pod_worker.consumer")
pod_client = importlib.import_module("pod_worker.orchestrator_client")


class _PodRedis:
    def __init__(self, delivery_count: int = 1) -> None:
        self.delivery_count = delivery_count
        self.acked: list[str] = []
        self.dlq: list[dict[str, Any]] = []

    async def xpending_range(self, **_kwargs: Any) -> list[dict[str, Any]]:
        return [{"message_id": "1-0", "times_delivered": self.delivery_count}]

    async def xadd(self, _stream: str, fields: dict[str, Any], **_kwargs: Any) -> str:
        self.dlq.append(fields)
        return "1-0"

    async def xack(self, _stream: str, _group: str, entry_id: str) -> int:
        self.acked.append(entry_id)
        return 1


def test_pod_worker_transient_error_leaves_unacked_until_max_deliveries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _fail_running(_rc: Any, _payload: dict[str, Any]) -> None:
        raise RuntimeError("transient orchestrator 503")

    monkeypatch.setattr(pod_main, "_validate_envelope", lambda _e: None)
    monkeypatch.setattr(pod_main, "_handle_running_mission", _fail_running)
    monkeypatch.setattr(pod_main, "POD_WORKER_MAX_DELIVERIES", 5)

    fields = {
        "envelope": json.dumps({"topic": "cluster.assigned.podA"}),
        "payload": json.dumps({"event_type": "MISSION_RUNNING", "mission_id": "m-1"}),
        "traceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
    }
    app = SimpleNamespace(state=SimpleNamespace(processed=0, errors=0))

    # Delivery 1..4: left unacked for redelivery, NOT DLQ'd
    rc_first = _PodRedis(delivery_count=1)
    assert asyncio.run(pod_consumer.process_state_entry(rc_first, app, "1-0", fields)) is False
    assert rc_first.acked == []
    assert rc_first.dlq == []

    # Delivery 5 (>= cap): DLQ'd and ACKed
    rc_fifth = _PodRedis(delivery_count=5)
    assert asyncio.run(pod_consumer.process_state_entry(rc_fifth, app, "1-0", fields)) is True
    assert rc_fifth.acked == ["1-0"]
    assert len(rc_fifth.dlq) == 1


def test_pod_worker_livez_and_pooled_http_client() -> None:
    live = asyncio.run(pod_main.livez())
    assert live["alive"] is True
    assert live["service"] == "pod-worker"

    # Pooled client reused when app.state.http_client is open
    seen_clients: list[int] = []

    class _PooledFake:
        is_closed = False

        async def request(self, method: str, url: str, **_kwargs: Any) -> httpx.Response:
            seen_clients.append(id(self))
            return httpx.Response(200, json={"ok": True}, request=httpx.Request(method, url))

    pooled = _PooledFake()
    fake_wm = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(http_client=pooled)),
        httpx=httpx,
        REQUEST_TIMEOUT_SECONDS=2.0,
        REQUEST_MAX_RETRIES=1,
        ORCHESTRATOR_URL="http://orch.test",
        POD_NAME="podA",
    )
    resp, err = asyncio.run(
        pod_client._send_with_retries(
            fake_wm, "GET", "/livez", json_body=None, params=None, headers={}
        )
    )
    assert err is None and resp is not None and resp.status_code == 200
    assert seen_clients == [id(pooled)]
