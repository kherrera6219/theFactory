"""Unit tests for shared_runtime.structured_logging."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import sys
from collections.abc import Iterator
from datetime import datetime
from types import SimpleNamespace

import pytest

from shared_runtime.structured_logging import (
    JsonLogFormatter,
    configure_structured_logging,
    get_current_mission_id,
    mission_log_context,
)


@pytest.fixture(autouse=True)
def _restore_root_logger() -> Iterator[None]:
    root = logging.getLogger()
    orig_handlers = list(root.handlers)
    orig_level = root.level
    yield
    for handler in list(root.handlers):
        root.removeHandler(handler)
    for handler in orig_handlers:
        root.addHandler(handler)
    root.setLevel(orig_level)


def _make_record(
    message: str = "hello",
    *,
    level: int = logging.INFO,
    logger_name: str = "thefactory.test",
    exc_info: object = None,
    **extra: object,
) -> logging.LogRecord:
    record = logging.LogRecord(
        name=logger_name,
        level=level,
        pathname=__file__,
        lineno=42,
        msg=message,
        args=(),
        exc_info=exc_info,  # type: ignore[arg-type]
    )
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_json_log_formatter_emits_single_line_schema_without_context() -> None:
    formatter = JsonLogFormatter(service_name="orchestrator")
    rendered = formatter.format(_make_record("line1\nline2", extra_tag="v1", _private="hidden"))

    assert "\n" not in rendered
    payload = json.loads(rendered)

    assert payload["level"] == "INFO"
    assert payload["service"] == "orchestrator"
    assert payload["logger"] == "thefactory.test"
    assert payload["message"] == "line1\nline2"
    assert payload["mission_id"] is None
    assert payload["trace_id"] is None
    assert payload["span_id"] is None
    assert "exception" not in payload
    assert payload["extra_tag"] == "v1"
    assert "_private" not in payload

    parsed_ts = datetime.fromisoformat(payload["ts"])
    assert parsed_ts.tzinfo is not None


def test_json_log_formatter_handles_non_serializable_extra_and_mission_override() -> None:
    class _Opaque:
        def __repr__(self) -> str:
            return "<Opaque>"

    formatter = JsonLogFormatter(service_name="api-gateway")
    with mission_log_context("mission-from-ctx"):
        rendered = formatter.format(
            _make_record("evt", mission_id="mission-explicit", opaque=_Opaque())
        )
    payload = json.loads(rendered)
    assert payload["mission_id"] == "mission-explicit"
    assert payload["opaque"] == "<Opaque>"


def test_json_log_formatter_includes_exception_as_single_line_json() -> None:
    formatter = JsonLogFormatter(service_name="orchestrator")
    try:
        raise RuntimeError("boom-details")
    except RuntimeError:
        exc_info = sys.exc_info()

    rendered = formatter.format(
        _make_record("failed operation", level=logging.ERROR, exc_info=exc_info)
    )
    assert "\n" not in rendered
    payload = json.loads(rendered)
    assert payload["level"] == "ERROR"
    assert "exception" in payload
    assert "RuntimeError: boom-details" in payload["exception"]


def test_mission_log_context_nests_and_resets_on_exception() -> None:
    formatter = JsonLogFormatter(service_name="orchestrator")
    assert get_current_mission_id() is None

    with mission_log_context("mission-outer") as outer_id:
        assert outer_id == "mission-outer"
        assert get_current_mission_id() == "mission-outer"
        assert json.loads(formatter.format(_make_record("outer")))["mission_id"] == "mission-outer"

        with mission_log_context("  mission-inner  ") as inner_id:
            assert inner_id == "mission-inner"
            assert (
                json.loads(formatter.format(_make_record("inner")))["mission_id"]
                == "mission-inner"
            )

        assert get_current_mission_id() == "mission-outer"

        with mission_log_context("   ") as blank_id:
            assert blank_id is None
            assert get_current_mission_id() is None

        assert get_current_mission_id() == "mission-outer"

        with pytest.raises(ValueError, match="inner-error"):
            with mission_log_context("mission-failing"):
                assert get_current_mission_id() == "mission-failing"
                raise ValueError("inner-error")

        assert get_current_mission_id() == "mission-outer"

    assert get_current_mission_id() is None


def test_mission_log_context_isolates_concurrent_async_tasks() -> None:
    formatter = JsonLogFormatter(service_name="orchestrator")

    async def _worker(mission_id: str, delay: float) -> tuple[str | None, str | None]:
        with mission_log_context(mission_id):
            before = json.loads(formatter.format(_make_record("start")))["mission_id"]
            await asyncio.sleep(delay)
            after = json.loads(formatter.format(_make_record("end")))["mission_id"]
            return before, after

    async def _run() -> list[tuple[str | None, str | None]]:
        return list(
            await asyncio.gather(
                _worker("mission-alpha", 0.02),
                _worker("mission-beta", 0.01),
            )
        )

    results = asyncio.run(_run())
    assert results == [("mission-alpha", "mission-alpha"), ("mission-beta", "mission-beta")]
    assert get_current_mission_id() is None


def test_json_log_formatter_reads_active_otel_span_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider

    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)
    provider = TracerProvider()
    orig_provider = trace._TRACER_PROVIDER
    trace._TRACER_PROVIDER = provider
    try:
        tracer = trace.get_tracer("test-structured-logging")
        formatter = JsonLogFormatter(service_name="orchestrator")

        outside = json.loads(formatter.format(_make_record("outside")))
        assert outside["trace_id"] is None
        assert outside["span_id"] is None

        with tracer.start_as_current_span("phase-build") as span:
            ctx = span.get_span_context()
            expected_trace_id = f"{ctx.trace_id:032x}"
            expected_span_id = f"{ctx.span_id:016x}"
            inside = json.loads(formatter.format(_make_record("inside")))
            assert inside["trace_id"] == expected_trace_id
            assert inside["span_id"] == expected_span_id
    finally:
        trace._TRACER_PROVIDER = orig_provider
        provider.shutdown()


def test_json_log_formatter_falls_back_when_opentelemetry_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "opentelemetry", None)
    monkeypatch.setitem(sys.modules, "opentelemetry.trace", None)

    formatter = JsonLogFormatter(service_name="orchestrator")
    payload = json.loads(formatter.format(_make_record("no-otel")))
    assert payload["trace_id"] is None
    assert payload["span_id"] is None


def test_json_log_formatter_handles_broken_or_invalid_span_safely(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    formatter = JsonLogFormatter(service_name="orchestrator")

    # 1. get_current_span raises
    broken_trace = SimpleNamespace(
        get_current_span=lambda: (_ for _ in ()).throw(RuntimeError("otel error"))
    )
    monkeypatch.setitem(sys.modules, "opentelemetry", SimpleNamespace(trace=broken_trace))
    monkeypatch.setitem(sys.modules, "opentelemetry.trace", broken_trace)
    payload = json.loads(formatter.format(_make_record("broken")))
    assert payload["trace_id"] is None
    assert payload["span_id"] is None

    # 2. get_current_span returns None
    none_trace = SimpleNamespace(get_current_span=lambda: None)
    monkeypatch.setitem(sys.modules, "opentelemetry", SimpleNamespace(trace=none_trace))
    monkeypatch.setitem(sys.modules, "opentelemetry.trace", none_trace)
    payload_none = json.loads(formatter.format(_make_record("none-span")))
    assert payload_none["trace_id"] is None
    assert payload_none["span_id"] is None

    # 3. span context reports valid=True with zero/non-int IDs
    bad_ctx_span = SimpleNamespace(
        get_span_context=lambda: SimpleNamespace(is_valid=True, trace_id="not-int", span_id=0)
    )
    bad_ctx_trace = SimpleNamespace(get_current_span=lambda: bad_ctx_span)
    monkeypatch.setitem(sys.modules, "opentelemetry", SimpleNamespace(trace=bad_ctx_trace))
    monkeypatch.setitem(sys.modules, "opentelemetry.trace", bad_ctx_trace)
    payload_bad_ids = json.loads(formatter.format(_make_record("bad-ids")))
    assert payload_bad_ids["trace_id"] is None
    assert payload_bad_ids["span_id"] is None

    zero_ctx_span = SimpleNamespace(
        get_span_context=lambda: SimpleNamespace(is_valid=True, trace_id=0, span_id=1)
    )
    zero_ctx_trace = SimpleNamespace(get_current_span=lambda: zero_ctx_span)
    monkeypatch.setitem(sys.modules, "opentelemetry", SimpleNamespace(trace=zero_ctx_trace))
    monkeypatch.setitem(sys.modules, "opentelemetry.trace", zero_ctx_trace)
    payload_zero = json.loads(formatter.format(_make_record("zero-id")))
    assert payload_zero["trace_id"] is None
    assert payload_zero["span_id"] is None


def test_configure_structured_logging_respects_env_and_explicit_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Default (env unset): plain formatter
    monkeypatch.delenv("STRUCTURED_JSON_LOGS", raising=False)
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    plain_stream = io.StringIO()
    root = configure_structured_logging("orchestrator", stream=plain_stream)
    assert len(root.handlers) == 1
    assert not isinstance(root.handlers[0].formatter, JsonLogFormatter)
    logging.getLogger("sample.plain").info("plain message")
    assert "plain message" in plain_stream.getvalue()

    # 2. STRUCTURED_JSON_LOGS=true enables JSON output
    monkeypatch.setenv("STRUCTURED_JSON_LOGS", "true")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    json_stream = io.StringIO()
    root = configure_structured_logging("sandbox-runner", stream=json_stream)
    assert len(root.handlers) == 1
    assert isinstance(root.handlers[0].formatter, JsonLogFormatter)
    assert root.level == logging.DEBUG
    with mission_log_context("mission-42"):
        logging.getLogger("sample.json").debug("structured hello")
    line = json_stream.getvalue().strip()
    assert "\n" not in line
    record = json.loads(line)
    assert record["service"] == "sandbox-runner"
    assert record["level"] == "DEBUG"
    assert record["message"] == "structured hello"
    assert record["mission_id"] == "mission-42"

    # 3. Explicit json_enabled=False overrides STRUCTURED_JSON_LOGS=true
    override_plain = io.StringIO()
    root = configure_structured_logging(
        "sandbox-runner", json_enabled=False, level=logging.WARNING, stream=override_plain
    )
    assert not isinstance(root.handlers[0].formatter, JsonLogFormatter)
    assert root.level == logging.WARNING

    # 4. Explicit json_enabled=True overrides STRUCTURED_JSON_LOGS=false
    monkeypatch.setenv("STRUCTURED_JSON_LOGS", "false")
    override_json = io.StringIO()
    root = configure_structured_logging(
        "api-gateway", json_enabled=True, level="NOT_A_LEVEL", stream=override_json
    )
    assert isinstance(root.handlers[0].formatter, JsonLogFormatter)
    assert root.level == logging.INFO
