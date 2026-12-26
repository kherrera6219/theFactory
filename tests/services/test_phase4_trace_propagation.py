"""Tests for Phase 4 W3C Trace Context propagation across streams, Protocol Bus, and sandbox runner."""

from __future__ import annotations

import asyncio
import builtins
import json
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
_ORCH = str(ROOT / "services" / "orchestrator")
if _ORCH not in sys.path:
    sys.path.insert(0, _ORCH)

from orchestrator import sandbox_exec, sandbox_runner  # noqa: E402
from orchestrator.protocol_bus_consumer import ProtocolBusConsumer  # noqa: E402

from shared_runtime import redis_stream_consumer as rsc  # noqa: E402
from shared_runtime import tracing  # noqa: E402

VALID_TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
VALID_SPAN_ID = "00f067aa0ba902b7"
VALID_FLAGS = "01"
VALID_TRACEPARENT = f"00-{VALID_TRACE_ID}-{VALID_SPAN_ID}-{VALID_FLAGS}"
ALT_TRACEPARENT = "00-11111111111111111111111111111111-2222222222222222-00"


# ---------------------------------------------------------------------------
# 1. W3C traceparent validation & parsing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (VALID_TRACEPARENT, (VALID_TRACE_ID, VALID_SPAN_ID, VALID_FLAGS)),
        (f"  {VALID_TRACEPARENT}  ", (VALID_TRACE_ID, VALID_SPAN_ID, VALID_FLAGS)),
        (ALT_TRACEPARENT, ("1" * 32, "2" * 16, "00")),
    ],
)
def test_parse_and_validate_valid_traceparent(
    raw: str, expected: tuple[str, str, str]
) -> None:
    assert tracing.parse_traceparent(raw) == expected
    assert tracing.is_valid_traceparent(raw) is True


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "   ",
        123,  # type: ignore[arg-type]
        f"ff-{VALID_TRACE_ID}-{VALID_SPAN_ID}-01",
        f"01-{VALID_TRACE_ID}-{VALID_SPAN_ID}-01",
        f"00-{'0' * 32}-{VALID_SPAN_ID}-01",
        f"00-{VALID_TRACE_ID}-{'0' * 16}-01",
        f"00-{VALID_TRACE_ID.upper()}-{VALID_SPAN_ID}-01",
        f"00-{VALID_TRACE_ID[:-1]}-{VALID_SPAN_ID}-01",
        f"00-{VALID_TRACE_ID}-{VALID_SPAN_ID}-001",
        f"00-{VALID_TRACE_ID}-{VALID_SPAN_ID}-01-extra",
        f"00-{'g' * 32}-{VALID_SPAN_ID}-01",
    ],
)
def test_parse_and_validate_rejects_invalid_traceparent(raw: Any) -> None:
    assert tracing.parse_traceparent(raw) is None
    assert tracing.is_valid_traceparent(raw) is False


# ---------------------------------------------------------------------------
# 2. extract_trace_headers & inject_trace_headers
# ---------------------------------------------------------------------------


def test_extract_trace_headers_case_insensitive_and_bounded_tracestate() -> None:
    assert tracing.extract_trace_headers(None) == {}
    assert tracing.extract_trace_headers(["not-a-mapping"]) == {}  # type: ignore[arg-type]
    assert tracing.extract_trace_headers({"tracestate": "vendor=1"}) == {}
    assert tracing.extract_trace_headers({"traceparent": "bad", "tracestate": "vendor=1"}) == {}

    long_state = "vendor=" + ("a" * 700)
    extracted = tracing.extract_trace_headers(
        {
            123: "ignored",  # type: ignore[dict-item]
            "TraceParent": f" {VALID_TRACEPARENT} ",
            "TRACESTATE": long_state,
        }
    )
    assert extracted["traceparent"] == VALID_TRACEPARENT
    assert len(extracted["tracestate"]) == 512
    assert extracted["tracestate"].startswith("vendor=aaa")

    # Control characters in tracestate are rejected while valid traceparent stays.
    cleaned = tracing.extract_trace_headers(
        {"traceparent": VALID_TRACEPARENT, "tracestate": "vendor=1\r\ninjected=2"}
    )
    assert cleaned == {"traceparent": VALID_TRACEPARENT}


def test_inject_trace_headers_fallback_and_otel_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    # No active span -> fallback populates carrier.
    target: dict[str, str] = {"x-custom": "1"}
    result = tracing.inject_trace_headers(target, fallback_traceparent=VALID_TRACEPARENT)
    assert result is target
    assert result["traceparent"] == VALID_TRACEPARENT
    assert result["x-custom"] == "1"

    # Invalid fallback is ignored.
    assert tracing.inject_trace_headers(fallback_traceparent="ff-bad") == {}

    # Existing valid carrier header is preserved over fallback.
    preserved = tracing.inject_trace_headers(
        {"TraceParent": ALT_TRACEPARENT},
        fallback_traceparent=VALID_TRACEPARENT,
    )
    assert preserved["TraceParent"] == ALT_TRACEPARENT
    assert "traceparent" not in preserved

    # When OTel propagator raises/unavailable, fallback still succeeds.
    real_import = builtins.__import__

    def _block_otel(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith("opentelemetry"):
            raise ImportError("otel missing")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _block_otel)
    assert tracing.inject_trace_headers(fallback_traceparent=VALID_TRACEPARENT) == {
        "traceparent": VALID_TRACEPARENT
    }
    assert tracing.current_trace_id() is None
    assert tracing.current_span_id() is None


def test_start_linked_span_with_real_otel_provider_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from opentelemetry import trace as otel_trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer(__name__)

    with (
        patch.object(otel_trace, "get_tracer", return_value=tracer),
        tracing.start_linked_span(
            "test.linked",
            carrier={"traceparent": VALID_TRACEPARENT, "tracestate": "congo=t61rcWkgMzE"},
            attributes={"component": "unit"},
        ) as span,
    ):
        assert span is not None
        active_trace = tracing.current_trace_id()
        active_span = tracing.current_span_id()
        assert active_trace == VALID_TRACE_ID
        assert active_span is not None and active_span != VALID_SPAN_ID
        injected = tracing.inject_trace_headers(fallback_traceparent=ALT_TRACEPARENT)
        assert injected["traceparent"].startswith(f"00-{VALID_TRACE_ID}-{active_span}-")

    finished = exporter.get_finished_spans()
    assert len(finished) == 1
    recorded = finished[0]
    assert recorded.name == "test.linked"
    assert recorded.parent is not None
    assert f"{recorded.parent.span_id:016x}" == VALID_SPAN_ID
    assert f"{recorded.context.trace_id:032x}" == VALID_TRACE_ID
    assert recorded.attributes["component"] == "unit"

    # Exceptions inside the body propagate rather than being swallowed.
    with pytest.raises(RuntimeError, match="body boom"):
        with tracing.start_linked_span("test.error", carrier={"traceparent": VALID_TRACEPARENT}):
            raise RuntimeError("body boom")

    # When OTel import fails, start_linked_span yields None cleanly.
    real_import = builtins.__import__

    def _block_otel(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith("opentelemetry"):
            raise ImportError("otel missing")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _block_otel)
    with tracing.start_linked_span("test.noop", carrier={"traceparent": VALID_TRACEPARENT}) as span:
        assert span is None


def test_tracing_config_helpers_and_sampling_ratio(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OTEL_TRACING_ENABLED", "false")
    assert tracing._enabled() is False
    assert tracing.configure_tracing(FastAPI(), service_name="unit", enabled=False) is False

    monkeypatch.setenv("OTEL_SAMPLING_RATIO", "not-a-float")
    assert tracing._sampling_ratio() == 0.1
    monkeypatch.setenv("OTEL_SAMPLING_RATIO", "2.5")
    assert tracing._sampling_ratio() == 1.0
    monkeypatch.setenv("OTEL_SAMPLING_RATIO", "-0.5")
    assert tracing._sampling_ratio() == 0.0


# ---------------------------------------------------------------------------
# 3. shared_runtime.redis_stream_consumer trace helpers
# ---------------------------------------------------------------------------


def test_redis_stream_trace_helpers_handle_bytes_and_str() -> None:
    original = {"envelope": "{}", "sender": "AGENT-01-PM"}
    injected = rsc.inject_stream_trace_fields(original, fallback_traceparent=VALID_TRACEPARENT)
    assert "traceparent" not in original
    assert injected["traceparent"] == VALID_TRACEPARENT
    assert injected["sender"] == "AGENT-01-PM"

    extracted_bytes = rsc.extract_stream_trace_carrier(
        {
            b"envelope": b'{"protocol":"omega"}',
            b"TraceParent": VALID_TRACEPARENT.encode("utf-8"),
            b"tracestate": bytearray(b"k=v"),
            123: b"ignored",
            b"other": 456,
        }
    )
    assert extracted_bytes == {"traceparent": VALID_TRACEPARENT, "tracestate": "k=v"}

    assert rsc.extract_stream_trace_carrier(None) == {}
    assert rsc.extract_stream_trace_carrier({b"traceparent": b"invalid"}) == {}
    assert rsc.extract_stream_trace_carrier({b"traceparent": 999}) == {}


# ---------------------------------------------------------------------------
# 4. ProtocolBusConsumer trace propagation
# ---------------------------------------------------------------------------


class _OneShotStreamRedis:
    def __init__(self, channel: str, entry: tuple[str, dict[Any, Any]]) -> None:
        self._channel = channel
        self._entry = entry
        self._delivered = False

    async def xread(self, streams: dict[str, str], count: int = 20, block: int = 0) -> list[Any]:
        _ = streams, count, block
        if self._delivered:
            await asyncio.sleep(0)
            return []
        self._delivered = True
        return [(self._channel, [self._entry])]


def test_protocol_bus_consumer_propagates_stream_traceparent_and_wraps_span() -> None:
    channel = "protocol:omega:broadcast"
    envelope = {"protocol": "omega", "sender": "AGENT-01-PM"}
    entry = (
        "1-0",
        {
            b"envelope": json.dumps(envelope).encode("utf-8"),
            b"payload": json.dumps({"content": {"mission_id": "m-42"}}).encode("utf-8"),
            b"sender": b"AGENT-01-PM",
            b"traceparent": VALID_TRACEPARENT.encode("utf-8"),
            b"tracestate": b"vendor=ok",
        },
    )
    received: list[dict[str, Any]] = []
    spans: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    @contextmanager
    def _fake_span(name: str, *, carrier: Any = None, attributes: Any = None):
        spans.append((name, dict(carrier or {}), dict(attributes or {})))
        yield None

    async def _handler(message: dict[str, Any]) -> None:
        received.append(message)
        consumer.stop()

    consumer = ProtocolBusConsumer(
        redis_client=_OneShotStreamRedis(channel, entry),
        agent_id="AGENT-03-BROKER",
        handlers={"omega": _handler},
        block_ms=1,
    )

    with patch("orchestrator.protocol_bus_consumer.start_linked_span", side_effect=_fake_span):
        asyncio.run(asyncio.wait_for(consumer.start(), timeout=2.0))

    assert len(received) == 1
    assert received[0]["traceparent"] == VALID_TRACEPARENT
    assert spans == [
        (
            "protocol_bus.omega",
            {"traceparent": VALID_TRACEPARENT, "tracestate": "vendor=ok"},
            {"protocol.lane": "omega", "agent.id": "AGENT-03-BROKER"},
        )
    ]


def test_protocol_bus_consumer_extracts_from_envelope_and_payload_metadata() -> None:
    # Envelope metadata fallback
    msg_env = ProtocolBusConsumer._decode_entry(
        "protocol:sigma:broadcast",
        "1-0",
        {
            "envelope": json.dumps({"protocol": "sigma", "metadata": {"traceparent": VALID_TRACEPARENT}}),
            "payload": json.dumps({"content": {}}),
            "sender": "AGENT-06-IS",
        },
    )
    assert msg_env is not None and msg_env["traceparent"] == VALID_TRACEPARENT

    # Payload metadata fallback
    msg_payload = ProtocolBusConsumer._decode_entry(
        "protocol:delta:broadcast",
        "2-0",
        {
            "envelope": json.dumps({"protocol": "delta"}),
            "payload": json.dumps({"metadata": {"TRACEPARENT": ALT_TRACEPARENT}}),
            "sender": "AGENT-13-PODA-AUDIT",
        },
    )
    assert msg_payload is not None and msg_payload["traceparent"] == ALT_TRACEPARENT

    # Absent or invalid traceparent is omitted so handlers see legacy shape.
    msg_none = ProtocolBusConsumer._decode_entry(
        "protocol:beta:broadcast",
        "3-0",
        {
            "envelope": json.dumps({"protocol": "beta", "traceparent": "bad"}),
            "payload": json.dumps(["not-a-dict"]),
            "sender": "AGENT-14-PYTHON",
        },
    )
    assert msg_none is not None
    assert "traceparent" not in msg_none
    assert msg_none["payload"] == {}

    # Direct top-level traceparent on envelope, non-mapping source, and invalid JSON payload.
    assert ProtocolBusConsumer._extract_trace_carrier(
        {}, {"traceparent": VALID_TRACEPARENT}, None
    ) == {"traceparent": VALID_TRACEPARENT}
    assert ProtocolBusConsumer._extract_trace_carrier({}, None, None) == {}
    assert ProtocolBusConsumer._decode_json_dict("{not-json") == {}
    assert ProtocolBusConsumer._decode_json_dict("", entry_id="1-0") == {}


# ---------------------------------------------------------------------------
# 5. sandbox_runner trace header acceptance & span wrapping
# ---------------------------------------------------------------------------


def test_sandbox_runner_accepts_valid_and_invalid_traceparent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INTERNAL_SERVICE_API_KEY", "runner-key")
    recorded_spans: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    @contextmanager
    def _fake_span(name: str, *, carrier: Any = None, attributes: Any = None):
        recorded_spans.append((name, dict(carrier or {}), dict(attributes or {})))
        yield None

    async def _local(**kwargs: Any) -> sandbox_exec.SandboxResult:
        return sandbox_exec.SandboxResult(
            exit_code=0,
            stdout="ok",
            stderr="",
            timed_out=False,
            timeout_seconds=30,
            memory_limit_mb=256,
            base_image=kwargs["base_image"],
        )

    monkeypatch.setattr(sandbox_runner, "run_in_sandbox_local", _local)
    monkeypatch.setattr(sandbox_runner, "start_linked_span", _fake_span)

    client = TestClient(sandbox_runner.app)
    payload = {
        "workspace_dir": "/sandbox-workspace/job",
        "base_image": "python:3.12-slim",
        "command": "pytest -q",
    }

    resp_valid = client.post(
        "/internal/sandbox/execute",
        headers={
            "Authorization": "Bearer runner-key",
            "traceparent": VALID_TRACEPARENT,
            "tracestate": "tenant=alpha",
        },
        json=payload,
    )
    assert resp_valid.status_code == 200

    resp_invalid = client.post(
        "/internal/sandbox/execute",
        headers={
            "Authorization": "Bearer runner-key",
            "traceparent": "ff-invalid-traceparent",
        },
        json=payload,
    )
    assert resp_invalid.status_code == 200

    assert recorded_spans == [
        (
            "sandbox.execute",
            {"traceparent": VALID_TRACEPARENT, "tracestate": "tenant=alpha"},
            {"sandbox.image": "python:3.12-slim"},
        ),
        (
            "sandbox.execute",
            {"traceparent": "ff-invalid-traceparent"},
            {"sandbox.image": "python:3.12-slim"},
        ),
    ]
