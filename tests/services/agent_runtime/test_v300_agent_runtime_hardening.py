"""Tests for v3.0.0 agent-runtime logicnodes fail-closed, DLQ, circuit breaker, and /livez."""

from __future__ import annotations

import asyncio
import importlib
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (str(ROOT), str(ROOT / "shared_runtime"), str(ROOT / "services" / "agent-runtime")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_prev = os.environ.get("SERVICE_API_KEY")
os.environ["SERVICE_API_KEY"] = "test-agent-runtime-key"
try:
    ar_main = importlib.import_module("agent_runtime.main")
finally:
    if _prev is None:
        os.environ.pop("SERVICE_API_KEY", None)
    else:
        os.environ["SERVICE_API_KEY"] = _prev


def test_fetch_logicnodes_uses_internal_route_and_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_paths: list[str] = []

    class _Resp:
        def __init__(self, status: int, body: Any) -> None:
            self.status_code = status
            self._body = body

        def json(self) -> Any:
            return self._body

    async def _ok_req(_method: str, path: str, **_kwargs: Any) -> _Resp:
        seen_paths.append(path)
        return _Resp(200, [{"node_id": "ln-1"}])

    monkeypatch.setattr(ar_main, "_request", _ok_req)
    nodes = asyncio.run(ar_main._fetch_logicnodes("m-1"))
    assert seen_paths == ["/internal/operations/logicnodes"]
    assert nodes == [{"node_id": "ln-1"}]

    async def _err_req(_method: str, path: str, **_kwargs: Any) -> _Resp:
        return _Resp(404, {"detail": "not found"})

    monkeypatch.setattr(ar_main, "_request", _err_req)
    with pytest.raises(RuntimeError, match="HTTP 404"):
        asyncio.run(ar_main._fetch_logicnodes("m-1"))


def test_circuit_breaker_single_probe_half_open_and_livez() -> None:
    assert asyncio.run(ar_main.livez())["alive"] is True

    cb = ar_main._CircuitBreaker()
    for _ in range(cb.FAILURE_THRESHOLD):
        cb.record_failure()
    assert cb.state == cb.OPEN
    assert cb.is_open() is True

    # Simulate cooldown expiry: first caller admitted as single HALF-OPEN probe, second rejected!
    cb._opened_at = time.time() - cb.RECOVERY_SECONDS - 1.0
    assert cb.is_open() is False
    assert cb.state == cb.HALF
    assert cb.is_open() is True  # concurrent caller rejected while probe in flight

    # Releasing unfinished probe (e.g. cancellation) returns to OPEN
    cb.release_half_open_probe()
    assert cb.state == cb.OPEN

    # Probe succeeds -> CLOSED
    cb._opened_at = time.time() - cb.RECOVERY_SECONDS - 1.0
    assert cb.is_open() is False
    cb.record_success()
    assert cb.state == cb.CLOSED


def test_malformed_events_written_to_dlq_instead_of_silent_ack() -> None:
    class _DlqRedis:
        def __init__(self, fail_dlq: bool = False) -> None:
            self.fail_dlq = fail_dlq
            self.dlq: list[tuple[str, dict[str, Any]]] = []
            self.acked: list[str] = []

        async def xadd(self, stream: str, fields: dict[str, Any], **_kwargs: Any) -> str:
            if self.fail_dlq:
                raise ConnectionError("redis dlq down")
            self.dlq.append((stream, fields))
            return "1-0"

        async def xack(self, _stream: str, _group: str, entry_id: str) -> int:
            self.acked.append(entry_id)
            return 1

    app = SimpleNamespace(state=SimpleNamespace(processed=0, errors=0))

    rc_ok = _DlqRedis()
    assert asyncio.run(ar_main._process_state_entry(rc_ok, app, "1-0", {})) is True
    assert len(rc_ok.dlq) == 1
    assert rc_ok.dlq[0][0] == ar_main.AGENT_RUNTIME_DLQ_STREAM
    assert rc_ok.acked == ["1-0"]

    # If DLQ write fails, entry is NOT acked
    rc_fail = _DlqRedis(fail_dlq=True)
    assert asyncio.run(ar_main._process_state_entry(rc_fail, app, "2-0", {})) is False
    assert rc_fail.acked == []
