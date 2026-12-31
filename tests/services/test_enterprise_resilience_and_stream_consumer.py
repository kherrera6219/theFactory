"""Behavioral tests for shared stream consumer, HTTP problem+json, unified logging,
DLQ ack-safety, jittered backoff, circuit-breaker single-probe gate, and bus defaults.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import logging
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from redis.exceptions import ResponseError
from redis.exceptions import TimeoutError as RedisTimeoutError

from shared_runtime import http_errors, logging_config, structured_logging
from shared_runtime import redis_stream_consumer as rsc
from shared_runtime.errors import ErrorCategory, ErrorSeverity, FactoryError

ROOT = Path(__file__).resolve().parents[2]
for _svc in (
    ROOT / "services" / "audit-worker",
    ROOT / "services" / "pod-worker",
    ROOT / "services" / "orchestrator",
):
    if str(_svc) not in sys.path:
        sys.path.insert(0, str(_svc))

audit_worker_main = importlib.import_module("audit_worker.main")
pod_orch_client = importlib.import_module("pod_worker.orchestrator_client")
from orchestrator import app_lifecycle, knowledge_lake, llm_delegation  # noqa: E402
from orchestrator.llm_delegation import health as llm_health  # noqa: E402
from orchestrator.llm_delegation import providers_http  # noqa: E402

# ---------------------------------------------------------------------------
# 1. shared_runtime.redis_stream_consumer
# ---------------------------------------------------------------------------


def test_compute_backoff_with_jitter_bounds_and_clamping(monkeypatch: pytest.MonkeyPatch) -> None:
    assert rsc.compute_backoff_with_jitter(0, base=0.0, cap=10.0) == 0.0
    assert rsc.compute_backoff_with_jitter(2, base=1.0, cap=0.0) == 0.0

    seen_bounds: list[tuple[float, float]] = []

    def _fake_uniform(low: float, high: float) -> float:
        seen_bounds.append((low, high))
        return high * 0.5

    monkeypatch.setattr(rsc.random, "uniform", _fake_uniform)
    assert rsc.compute_backoff_with_jitter(-3, base=0.5, cap=30.0) == 0.25
    assert rsc.compute_backoff_with_jitter(2, base=0.5, cap=30.0) == 1.0
    assert rsc.compute_backoff_with_jitter(10, base=0.5, cap=5.0) == 2.5
    assert seen_bounds == [(0.0, 0.5), (0.0, 2.0), (0.0, 5.0)]


def test_ensure_consumer_group_handles_busygroup_and_errors() -> None:
    class _BusyRedis:
        async def xgroup_create(self, **_kwargs: Any) -> None:
            raise ResponseError("BUSYGROUP already exists")

    class _FailRedis:
        async def xgroup_create(self, **_kwargs: Any) -> None:
            raise ResponseError("OOM out of memory")

    class _OkRedis:
        def __init__(self) -> None:
            self.calls: list[dict[str, Any]] = []

        async def xgroup_create(self, **kwargs: Any) -> None:
            self.calls.append(kwargs)

    ok_redis = _OkRedis()
    asyncio.run(rsc.ensure_consumer_group(ok_redis, stream="s", group="g"))
    assert ok_redis.calls == [{"name": "s", "groupname": "g", "id": "0", "mkstream": True}]

    asyncio.run(rsc.ensure_consumer_group(_BusyRedis(), stream="s", group="g"))
    with pytest.raises(ResponseError, match="OOM"):
        asyncio.run(rsc.ensure_consumer_group(_FailRedis(), stream="s", group="g"))


def test_iter_stream_entries_filters_malformed_shapes() -> None:
    assert list(rsc.iter_stream_entries(None)) == []
    records = [
        "bad-stream",
        ("s", "entries-not-list"),
        (
            "s",
            [
                "bad-entry",
                ("1-0", "not-a-dict"),
                ("2-0", {"k": "v"}),
            ],
        ),
    ]
    assert list(rsc.iter_stream_entries(records)) == [("2-0", {"k": "v"})]


def test_reclaim_stale_entries_branches() -> None:
    assert (
        asyncio.run(
            rsc.reclaim_stale_entries(
                SimpleNamespace(),
                stream="s",
                group="g",
                consumer="c",
                min_idle_ms=100,
            )
        )
        == []
    )

    class _CancelRedis:
        async def xautoclaim(self, **_kwargs: Any) -> Any:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            rsc.reclaim_stale_entries(
                _CancelRedis(), stream="s", group="g", consumer="c", min_idle_ms=5000
            )
        )

    class _ErrRedis:
        async def xautoclaim(self, **_kwargs: Any) -> Any:
            raise RuntimeError("boom")

    assert (
        asyncio.run(
            rsc.reclaim_stale_entries(
                _ErrRedis(), stream="s", group="g", consumer="c", min_idle_ms=5000
            )
        )
        == []
    )

    class _MixedRedis:
        def __init__(self) -> None:
            self.last_min_idle = 0

        async def xautoclaim(self, **kwargs: Any) -> Any:
            self.last_min_idle = kwargs["min_idle_time"]
            return (
                "0-0",
                [
                    "bad",
                    ("1-0", "not-dict"),
                    ("2-0", {"payload": "ok"}),
                ],
            )

    mixed = _MixedRedis()
    reclaimed = asyncio.run(
        rsc.reclaim_stale_entries(
            mixed, stream="s", group="g", consumer="c", min_idle_ms=100
        )
    )
    assert mixed.last_min_idle == 1000
    assert reclaimed == [("2-0", {"payload": "ok"})]


def test_handle_stream_response_error_and_read_stream_batch_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []

    async def _fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(rsc.asyncio, "sleep", _fake_sleep)

    # NOGROUP with default ensure_consumer_group
    created: list[str] = []

    class _CreateRedis:
        async def xgroup_create(self, **kwargs: Any) -> None:
            created.append(kwargs["groupname"])

    asyncio.run(
        rsc.handle_stream_response_error(
            _CreateRedis(),
            ResponseError("NOGROUP missing"),
            stream="s",
            group="g-default",
        )
    )
    assert created == ["g-default"]

    # NOGROUP where ensure_group_fn raises CancelledError propagates
    async def _cancel_fn(_rc: Any) -> None:
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            rsc.handle_stream_response_error(
                _CreateRedis(),
                ResponseError("NOGROUP missing"),
                stream="s",
                group="g",
                ensure_group_fn=_cancel_fn,
            )
        )

    # NOGROUP where ensure_group_fn fails -> backs off
    async def _boom_fn(_rc: Any) -> None:
        raise RuntimeError("recreate fail")

    asyncio.run(
        rsc.handle_stream_response_error(
            _CreateRedis(),
            ResponseError("NOGROUP missing"),
            stream="s",
            group="g",
            ensure_group_fn=_boom_fn,
            backoff_seconds=0.25,
        )
    )
    assert sleeps == [0.25]

    # Single-pass "0" drain with entries -> returns drained_pass=True without reading ">"
    seen_streams: list[dict[str, str]] = []

    class _BatchRedis:
        def __init__(self, responses: list[Any]) -> None:
            self._responses = responses

        async def xreadgroup(self, **kwargs: Any) -> Any:
            seen_streams.append(dict(kwargs["streams"]))
            item = self._responses.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item

    r1 = _BatchRedis([[("s", [("1-0", {"a": "b"})])]])
    records, drained, drained_pass, cont = asyncio.run(
        rsc.read_stream_batch_once(r1, stream="s", group="g", consumer="c", pending_drained=False)
    )
    assert drained is True and drained_pass is True and cont is False
    assert records == [("s", [("1-0", {"a": "b"})])]
    assert seen_streams == [{"s": "0"}]

    # Empty "0" falls through to ">"
    seen_streams.clear()
    r2 = _BatchRedis([[], [("s", [("2-0", {"c": "d"})])]])
    records, drained, drained_pass, cont = asyncio.run(
        rsc.read_stream_batch_once(r2, stream="s", group="g", consumer="c", pending_drained=False)
    )
    assert drained is True and drained_pass is False and cont is False
    assert seen_streams == [{"s": "0"}, {"s": ">"}]

    # Timeout keeps pending_drained state
    r3 = _BatchRedis([RedisTimeoutError("idle")])
    records, drained, drained_pass, cont = asyncio.run(
        rsc.read_stream_batch_once(r3, stream="s", group="g", consumer="c", pending_drained=True)
    )
    assert records is None and drained is True and drained_pass is False and cont is True

    # Non-NOGROUP ResponseError and generic Exception reset pending_drained=False & back off
    sleeps.clear()
    r4 = _BatchRedis([ResponseError("WRONGTYPE"), RuntimeError("net down")])
    _, drained4, _, cont4 = asyncio.run(
        rsc.read_stream_batch_once(
            r4, stream="s", group="g", consumer="c", pending_drained=True, backoff_seconds=0.5
        )
    )
    _, drained5, _, cont5 = asyncio.run(
        rsc.read_stream_batch_once(
            r4, stream="s", group="g", consumer="c", pending_drained=True, backoff_seconds=0.5
        )
    )
    assert drained4 is False and cont4 is True
    assert drained5 is False and cont5 is True
    assert sleeps == [0.5, 0.5]

    # CancelledError propagates
    r_cancel = _BatchRedis([asyncio.CancelledError()])
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            rsc.read_stream_batch_once(
                r_cancel, stream="s", group="g", consumer="c", pending_drained=True
            )
        )


# ---------------------------------------------------------------------------
# 2. shared_runtime.http_errors — semantic status & RFC 9457 content negotiation
# ---------------------------------------------------------------------------


def test_http_errors_semantic_status_and_problem_json() -> None:
    class _Body(BaseModel):
        count: int

    app = FastAPI()
    http_errors.install_standard_error_handlers(
        app, component="test-svc", logger=logging.getLogger("test-svc")
    )

    @app.get("/perm")
    def _perm() -> None:
        raise FactoryError(
            category=ErrorCategory.PERMISSION,
            component="test-svc",
            operation="read",
            user_message="Forbidden.",
        )

    @app.get("/integrity")
    def _integrity() -> None:
        raise FactoryError(
            category=ErrorCategory.INTEGRITY,
            component="test-svc",
            operation="write",
            user_message="Conflict.",
        )

    @app.get("/db")
    def _db() -> None:
        raise FactoryError(
            category=ErrorCategory.DATABASE,
            component="test-svc",
            operation="query",
            user_message="Unavailable.",
        )

    @app.get("/boom")
    def _boom() -> None:
        raise RuntimeError("unexpected")

    @app.post("/val")
    def _val(body: _Body) -> dict[str, int]:
        return {"count": body.count}

    client = TestClient(app, raise_server_exceptions=False)

    # Semantic status codes
    assert client.get("/perm").status_code == 403
    assert client.get("/integrity").status_code == 409
    assert client.get("/db").status_code == 503

    # Future semantic category token helper coverage
    for token, expected in (
        ("AUTH", 401),
        ("RATE_LIMIT", 429),
        ("NOT_FOUND", 404),
        ("CONFLICT", 409),
        ("DEPENDENCY", 503),
    ):
        fake_exc = SimpleNamespace(
            category=SimpleNamespace(code_token=token),
            severity=ErrorSeverity.RECOVERABLE,
        )
        assert http_errors.resolve_http_status(fake_exc) == expected  # type: ignore[arg-type]

    # RFC 9457 content negotiation
    headers = {"Accept": "application/problem+json", "X-Request-Id": "corr-9457"}
    resp = client.get("/perm", headers=headers)
    assert resp.status_code == 403
    assert resp.headers["content-type"].startswith("application/problem+json")
    body = resp.json()
    assert body["type"] == "urn:thefactory:error:factory-permission-001"
    assert body["title"] == "PermissionError"
    assert body["status"] == 403
    assert body["instance"] == "/perm"
    assert body["error_code"] == "FACTORY-PERMISSION-001"
    assert body["correlation_id"] == "corr-9457"
    assert body["detail"]["error_code"] == "FACTORY-PERMISSION-001"

    val_resp = client.post("/val", json={"count": "nope"}, headers=headers)
    assert val_resp.status_code == 422
    assert val_resp.headers["content-type"].startswith("application/problem+json")
    assert val_resp.json()["instance"] == "/val"

    boom_resp = client.get("/boom", headers=headers)
    assert boom_resp.status_code == 500
    assert boom_resp.headers["content-type"].startswith("application/problem+json")
    assert boom_resp.json()["error_code"] == "FACTORY-UNEXPECTED-001"


# ---------------------------------------------------------------------------
# 3. Unified JSON logging schema ("exception" + None trace/span defaults)
# ---------------------------------------------------------------------------


def test_logging_config_and_structured_logging_emit_unified_schema() -> None:
    try:
        raise ValueError("unified-boom")
    except ValueError:
        exc_info = sys.exc_info()

    record = logging.LogRecord(
        name="t.log",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="failed",
        args=(),
        exc_info=exc_info,
    )
    filt = logging_config.TraceIdFilter()
    filt.filter(record)
    assert record.trace_id is None
    assert record.span_id is None

    p1 = json.loads(logging_config.JsonFormatter("svc").format(record))
    p2 = json.loads(structured_logging.JsonLogFormatter("svc").format(record))

    for payload in (p1, p2):
        assert "exception" in payload
        assert "exc" not in payload
        assert "ValueError: unified-boom" in payload["exception"]
        assert payload["trace_id"] is None
        assert payload["span_id"] is None


# ---------------------------------------------------------------------------
# 4. audit-worker _write_dlq returns bool; ack ONLY when DLQ xadd succeeds
# ---------------------------------------------------------------------------


def test_audit_worker_dlq_failure_prevents_xack(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class _DlqFailRedis:
        def __init__(self) -> None:
            self.xack_calls: list[tuple[str, str, str]] = []

        async def xadd(self, *_args: Any, **_kwargs: Any) -> str:
            raise ConnectionError("redis down")

        async def xack(self, stream: str, group: str, entry_id: str) -> int:
            self.xack_calls.append((stream, group, entry_id))
            return 1

    class _DlqOkRedis(_DlqFailRedis):
        async def xadd(self, *_args: Any, **_kwargs: Any) -> str:
            return "1-0"

    assert (
        asyncio.run(
            audit_worker_main._write_dlq(_DlqFailRedis(), "1-0", {"envelope": "{}"}, "bad")
        )
        is False
    )
    assert (
        asyncio.run(
            audit_worker_main._write_dlq(_DlqOkRedis(), "1-0", {"envelope": "{}"}, "bad")
        )
        is True
    )

    fail_redis = _DlqFailRedis()
    app = SimpleNamespace(state=SimpleNamespace(redis=fail_redis, processed=0, errors=0))
    acked = asyncio.run(
        audit_worker_main._process_state_entry(fail_redis, app, "1-0", {})
    )
    assert acked is False
    assert fail_redis.xack_calls == []

    ok_redis = _DlqOkRedis()
    acked_ok = asyncio.run(
        audit_worker_main._process_state_entry(ok_redis, app, "2-0", {})
    )
    assert acked_ok is True
    assert ok_redis.xack_calls == [(audit_worker_main.STATE_STREAM, audit_worker_main.CONSUMER_GROUP, "2-0")]

    # Transient exception logs exc_info=True
    monkeypatch.setattr(audit_worker_main, "_validate_envelope", lambda _e: None)

    async def _boom_dispatch(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("transient outage")

    monkeypatch.setattr(audit_worker_main, "_dispatch_audit_event", _boom_dispatch)
    entry = {
        "envelope": json.dumps({"topic": "artifact.rir.verified"}),
        "payload": json.dumps({"event_type": "MISSION_VERIFIED", "mission_id": "m-1"}),
    }
    with caplog.at_level(logging.WARNING):
        acked_transient = asyncio.run(
            audit_worker_main._process_state_entry(ok_redis, app, "3-0", entry)
        )
    assert acked_transient is False
    assert any(rec.exc_info is not None for rec in caplog.records if "3-0" in rec.message)


def test_audit_worker_and_pod_worker_use_jitter_and_exc_info(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []

    async def _fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(audit_worker_main, "REQUEST_MAX_RETRIES", 2)
    monkeypatch.setattr(audit_worker_main.asyncio, "sleep", _fake_sleep)
    monkeypatch.setattr(
        audit_worker_main, "compute_backoff_with_jitter", lambda attempt, base=0.5, cap=30.0: 0.123
    )

    class _Resp503:
        status_code = 503

    class _Client503:
        def __init__(self, timeout: float) -> None:
            _ = timeout

        async def __aenter__(self) -> _Client503:
            return self

        async def __aexit__(self, *_a: Any) -> None:
            return None

        async def post(self, *_a: Any, **_kw: Any) -> _Resp503:
            return _Resp503()

    monkeypatch.setattr(audit_worker_main.httpx, "AsyncClient", _Client503)
    assert asyncio.run(audit_worker_main._post_audit("m-1", "FAIL", "s", {})) is False
    assert sleeps == [0.123]

    # pod-worker orchestrator_client uses jitter and exc_info=True on handoff failure
    sleeps.clear()
    monkeypatch.setattr(pod_orch_client.asyncio, "sleep", _fake_sleep)
    monkeypatch.setattr(
        pod_orch_client, "compute_backoff_with_jitter", lambda attempt, base=0.5, cap=30.0: 0.456
    )

    class _Req503Client(_Client503):
        async def request(self, *_a: Any, **_kw: Any) -> _Resp503:
            return _Resp503()

    fake_wm = SimpleNamespace(
        httpx=SimpleNamespace(AsyncClient=_Req503Client, HTTPError=httpx.HTTPError),
        REQUEST_TIMEOUT_SECONDS=1.0,
        REQUEST_MAX_RETRIES=2,
        ORCHESTRATOR_URL="http://orch",
        POD_NAME="podA",
    )
    asyncio.run(
        pod_orch_client._send_with_retries(
            fake_wm, "GET", "/health", json_body=None, params=None, headers={}
        )
    )
    assert sleeps == [0.456]

    class _BadModule:
        def model_dump(self, by_alias: bool = True) -> dict[str, Any]:
            _ = by_alias
            raise RuntimeError("dump boom")

    with patch.object(pod_orch_client.LOGGER, "warning") as mock_warn:
        asyncio.run(pod_orch_client.handoff_refined_ir("m-handoff", _BadModule()))
    mock_warn.assert_called_once()
    assert "m-handoff" in str(mock_warn.call_args.args)
    assert mock_warn.call_args.kwargs.get("exc_info") is True


# ---------------------------------------------------------------------------
# 5. llm_delegation.health — single-probe half-open gate + quota-detail reset
# ---------------------------------------------------------------------------


def test_circuit_breaker_single_probe_half_open_and_reset() -> None:
    llm_health.reset_circuit_breakers()
    provider = "openai"
    for _ in range(llm_health.CIRCUIT_OPEN_THRESHOLD):
        llm_health.record_failure(provider, now=100.0)
    after = 100.0 + llm_health.CIRCUIT_OPEN_SECONDS + 1.0

    # Concurrent callers racing when cooldown expires: strictly ONE admitted
    barrier = threading.Barrier(8)
    results: list[bool] = []
    lock = threading.Lock()

    def _probe() -> None:
        barrier.wait()
        res = llm_health.is_circuit_open(provider, now=after)
        with lock:
            results.append(res)

    threads = [threading.Thread(target=_probe) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results.count(False) == 1
    assert results.count(True) == 7
    assert llm_health.get_circuit_state(provider, now=after) == "half_open"

    # Failed probe re-opens immediately
    llm_health.record_failure(provider, now=after)
    assert llm_health.get_circuit_state(provider, now=after) == "open"
    assert llm_health.is_circuit_open(provider, now=after + 1.0) is True

    # quota_exhausted_providers does NOT consume half-open gate and reset clears it
    llm_health.record_quota_exhausted("gemini", "spend cap hit", now=200.0)
    after_quota = 200.0 + llm_health.QUOTA_OPEN_SECONDS + 1.0
    assert llm_health.quota_exhausted_providers(now=after_quota) == {}
    assert llm_health.is_circuit_open("gemini", now=after_quota) is False  # probe still free!
    llm_health.reset_circuit_breakers()
    assert llm_health._provider_quota_detail == {}
    assert llm_health._provider_half_open_in_flight == set()


# ---------------------------------------------------------------------------
# 6. llm_delegation.providers_http — client reuse & jittered backoff
# ---------------------------------------------------------------------------


def test_providers_http_reuses_single_client_and_jitters(monkeypatch: pytest.MonkeyPatch) -> None:
    created_clients: list[int] = []
    responses = [
        httpx.Response(503, request=httpx.Request("POST", "https://example.test")),
        httpx.Response(200, request=httpx.Request("POST", "https://example.test")),
    ]

    class _ReusableClient:
        def __init__(self, timeout: float) -> None:
            _ = timeout
            created_clients.append(1)

        async def __aenter__(self) -> _ReusableClient:
            return self

        async def __aexit__(self, *_a: Any) -> bool:
            return False

        async def post(self, *_a: Any, **_kw: Any) -> httpx.Response:
            return responses.pop(0)

    sleeps: list[float] = []

    async def _sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(llm_delegation.httpx, "AsyncClient", _ReusableClient)
    monkeypatch.setattr(llm_delegation.asyncio, "sleep", _sleep)
    monkeypatch.setattr(llm_delegation, "_LLM_MAX_RETRIES", 3)
    monkeypatch.setattr(llm_delegation, "_LLM_RETRY_BASE_SECONDS", 2.0)
    monkeypatch.setattr(
        providers_http, "compute_backoff_with_jitter", lambda attempt, base=0.5, cap=30.0: 0.75
    )

    resp = asyncio.run(
        providers_http._post_with_retry(
            "https://example.test",
            json_payload={"prompt": "hi"},
            headers={},
            timeout=5.0,
            call_context="unit",
        )
    )
    assert resp is not None and resp.status_code == 200
    assert len(created_clients) == 1
    assert sleeps == [0.75]


# ---------------------------------------------------------------------------
# 7. knowledge_lake — Qdrant/Milvus errors logged at WARNING with exc_info
# ---------------------------------------------------------------------------


def test_knowledge_lake_vector_errors_log_warning_with_exc_info(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    settings = SimpleNamespace(
        qdrant_enabled=True,
        qdrant_collection="col",
        qdrant_vector_size=4,
        milvus_enabled=True,
        milvus_vector_size=4,
    )
    monkeypatch.setattr(
        "orchestrator.knowledge_embeddings.vector_for_content",
        lambda *_a, **_kw: [0.1, 0.2, 0.3, 0.4],
    )
    monkeypatch.setattr(
        "orchestrator.qdrant_store.ensure_collection",
        lambda _s: (_ for _ in ()).throw(RuntimeError("qdrant down")),
    )
    monkeypatch.setattr(
        "orchestrator.milvus_store.search_knowledge",
        lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("milvus down")),
    )

    with caplog.at_level(logging.WARNING):
        rows = knowledge_lake._vector_search(
            settings=settings, language_key="python", concept_key="async", top_k=3
        )
    assert rows == []
    qdrant_recs = [r for r in caplog.records if "Qdrant error" in r.message]
    milvus_recs = [r for r in caplog.records if "_milvus_vector_search error" in r.message]
    assert qdrant_recs and qdrant_recs[0].levelno == logging.WARNING and qdrant_recs[0].exc_info
    assert milvus_recs and milvus_recs[0].levelno == logging.WARNING and milvus_recs[0].exc_info


# ---------------------------------------------------------------------------
# 8. app_lifecycle — PROTOCOL_BUS_USE_CONSUMER_GROUP defaults to True
# ---------------------------------------------------------------------------


def test_protocol_bus_consumer_group_defaults_true_and_allows_opt_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_flags: list[bool] = []

    class _FakeConsumer:
        def __init__(self, **kwargs: Any) -> None:
            captured_flags.append(bool(kwargs["use_consumer_group"]))

        def stop(self) -> None:
            return None

        async def start(self) -> None:
            raise asyncio.CancelledError

    async def _run_once() -> None:
        app = FastAPI()
        app.state.settings = SimpleNamespace(protocol_bus_consumer_enabled=True)
        app.state.redis = object()
        with (
            patch.object(app_lifecycle, "ensure_runtime_ready", AsyncMock(return_value=(True, True))),
            patch("orchestrator.protocol_bus_consumer.ProtocolBusConsumer", _FakeConsumer),
        ):
            with pytest.raises(asyncio.CancelledError):
                await app_lifecycle.protocol_bus_consumer_loop(app)

    monkeypatch.delenv("PROTOCOL_BUS_USE_CONSUMER_GROUP", raising=False)
    asyncio.run(_run_once())
    monkeypatch.setenv("PROTOCOL_BUS_USE_CONSUMER_GROUP", "false")
    asyncio.run(_run_once())

    assert captured_flags == [True, False]


def test_redis_stream_consumer_mutation_boundaries() -> None:
    # 1) extract_stream_trace_carrier handles None and valid Mapping
    assert rsc.extract_stream_trace_carrier(None) == {}
    tp = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
    carrier = rsc.extract_stream_trace_carrier({b"traceparent": tp.encode("utf-8")})
    assert carrier.get("traceparent") == tp

    # 2) _extract_claimed_entries keeps only valid 2-tuples with dict fields
    claimed = rsc._extract_claimed_entries(
        ["0-0", [("1-0", {"k": "v"}), ("only-one",), "bad", ("2-0", "not-dict")]]
    )
    assert claimed == [("1-0", {"k": "v"})]

    # 3) _parse_xpending_delivery_count reads exact 4-element tuple
    assert rsc._parse_xpending_delivery_count([("1-0", "consumer", 100, 4)]) == 4
    assert rsc._parse_xpending_delivery_count([("1-0", "consumer", 100)]) == 1

    # 4) _resolve_error_types resolves defaults when either tuple is empty
    timeouts, responses = rsc._resolve_error_types((), ())
    assert timeouts and responses
    timeouts2, responses2 = rsc._resolve_error_types((ValueError,), ())
    assert timeouts2 == (ValueError,)
    assert responses2
    timeouts3, responses3 = rsc._resolve_error_types((), (KeyError,))
    assert timeouts3
    assert responses3 == (KeyError,)

