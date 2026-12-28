"""Shared logging configuration.

Each service calls ``configure_logging(service_name)`` once at import time,
before uvicorn initializes its own loggers. The output format is controlled
by the ``LOG_FORMAT`` env var:

- ``plain`` (default): human-readable one-line-per-record output
- ``json``: one JSON object per record, suitable for log aggregators

Log level comes from ``LOG_LEVEL`` (default ``INFO``).

Stdlib-only — no new dependency.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import UTC, datetime
from typing import Any

from shared_runtime.pii_guard import redact_pii

_STANDARD_ATTRS = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "taskName",
        "message",
        "asctime",
    }
)

_SENSITIVE_FIELD_NAMES = frozenset(
    {
        "api_key",
        "authorization",
        "cookie",
        "password",
        "passwd",
        "secret",
        "set_cookie",
        "token",
    }
)
_SENSITIVE_FIELD_SUBSTRINGS: tuple[str, ...] = (
    "password",
    "passwd",
    "passphrase",
    "secret",
    "api_key",
    "apikey",
    "access_key",
    "private_key",
    "signing_key",
    "encryption_key",
    "session_key",
    "credential",
    "authorization",
    "cookie",
    "token",
    "bearer",
    "jwt",
    "dsn",
)
_SAFE_TOKEN_METRIC_NAMES = frozenset(
    {
        "token_count",
        "tokens",
        "input_tokens",
        "output_tokens",
        "thinking_tokens",
        "cached_tokens",
        "cached_input_tokens",
        "cache_write_tokens",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "max_tokens",
        "max_output_tokens",
        "token_budget",
        "max_token_budget",
        "fencing_token",
    }
)
_REDACTED_CREDENTIAL = "[REDACTED-CREDENTIAL]"


def _is_sensitive_field_name(field_name: str | None) -> bool:
    if not field_name:
        return False
    normalized = field_name.strip().lower().replace("-", "_")
    if normalized in _SAFE_TOKEN_METRIC_NAMES:
        return False
    if normalized in _SENSITIVE_FIELD_NAMES:
        return True
    if normalized.endswith(("_tokens", "_token_count", "_token_budget")):
        return False
    return any(sub in normalized for sub in _SENSITIVE_FIELD_SUBSTRINGS)


def _redact_text(value: str) -> str:
    redacted, _ = redact_pii(value)
    return redacted


def _redact_log_value(value: Any, *, field_name: str | None = None, depth: int = 0) -> Any:
    if isinstance(value, dict):
        if depth >= 8:
            return _REDACTED_CREDENTIAL if _is_sensitive_field_name(field_name) else _redact_text(repr(value))
        parent_sensitive = _is_sensitive_field_name(field_name)
        return {
            str(key): _redact_log_value(
                item,
                field_name=field_name if parent_sensitive and not isinstance(item, dict) else str(key),
                depth=depth + 1,
            )
            for key, item in value.items()
        }
    if _is_sensitive_field_name(field_name):
        return _REDACTED_CREDENTIAL
    if isinstance(value, str):
        return _redact_text(value)
    if depth >= 8:
        return _redact_text(repr(value))
    if isinstance(value, (list, tuple)):
        return [_redact_log_value(item, depth=depth + 1) for item in value]
    return value


def _active_trace_context() -> tuple[str | None, str | None]:
    """Extract ``(trace_id, span_id)`` from the active OpenTelemetry span.

    Returns ``(None, None)`` when ``opentelemetry.trace`` is unavailable or no
    valid span is currently active.
    """
    try:
        from opentelemetry import trace
    except Exception:
        return None, None

    try:
        span = trace.get_current_span()
        if span is None:
            return None, None
        ctx = span.get_span_context()
    except Exception:
        return None, None

    if ctx is None or not getattr(ctx, "is_valid", False):
        return None, None

    trace_id = getattr(ctx, "trace_id", 0)
    span_id = getattr(ctx, "span_id", 0)
    if not isinstance(trace_id, int) or not isinstance(span_id, int):
        return None, None
    if trace_id == 0 or span_id == 0:
        return None, None
    return f"{trace_id:032x}", f"{span_id:016x}"


class TraceIdFilter(logging.Filter):
    """Inject the current OTEL trace/span IDs onto every log record.

    Attaching the IDs as record attributes lets the JSON formatter emit them
    as top-level fields, so aggregated logs can be correlated to OTEL traces.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """Attach trace and span identifiers to one log record."""
        trace_id, span_id = _active_trace_context()
        record.trace_id = trace_id
        record.span_id = span_id
        return True


class JsonFormatter(logging.Formatter):
    """Format log records as one JSON object per line."""

    def __init__(self, service_name: str) -> None:
        super().__init__()
        self._service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        """Serialize one log record as redacted JSON."""
        from shared_runtime.structured_logging import (
            get_current_agent_id,
            get_current_correlation_id,
            get_current_mission_id,
        )

        raw_mission_id = getattr(record, "mission_id", None)
        mission_id: str | None = (
            raw_mission_id.strip()
            if isinstance(raw_mission_id, str) and raw_mission_id.strip()
            else get_current_mission_id()
        )
        raw_corr = getattr(record, "correlation_id", None)
        correlation_id: str | None = (
            raw_corr.strip()
            if isinstance(raw_corr, str) and raw_corr.strip()
            else get_current_correlation_id()
        )
        raw_agent = getattr(record, "agent_id", None)
        agent_id: str | None = (
            raw_agent.strip()
            if isinstance(raw_agent, str) and raw_agent.strip()
            else get_current_agent_id()
        )
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "service": self._service_name,
            "mission_id": mission_id,
            "correlation_id": correlation_id,
            "agent_id": agent_id,
            "trace_id": getattr(record, "trace_id", None),
            "span_id": getattr(record, "span_id", None),
            "message": _redact_text(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = _redact_text(self.formatException(record.exc_info))
        # Surface any user-provided extra={} fields, but never overwrite core keys.
        for key, value in record.__dict__.items():
            if key in _STANDARD_ATTRS or key in payload:
                continue
            if key.startswith("_"):
                continue
            value = _redact_log_value(value, field_name=key)
            try:
                json.dumps(value)
            except (TypeError, ValueError):
                value = _redact_text(repr(value))
            payload[key] = value
        return json.dumps(payload, ensure_ascii=False)


class PiiRedactingFormatter(logging.Formatter):
    """Redact PII and credentials from fully rendered plain-text records."""

    def format(self, record: logging.LogRecord) -> str:
        """Format and redact one plain-text log record."""
        return _redact_text(super().format(record))


def configure_logging(service_name: str) -> None:
    """Wire the root logger to stdout with either plain or JSON formatting.

    Safe to call multiple times; subsequent calls replace the root handler.
    """

    log_format = os.getenv("LOG_FORMAT", "plain").strip().lower()
    log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()

    handler = logging.StreamHandler(sys.stdout)
    if log_format == "json":
        handler.addFilter(TraceIdFilter())
        handler.setFormatter(JsonFormatter(service_name=service_name))
    else:
        handler.setFormatter(
            PiiRedactingFormatter(
                fmt="%(asctime)s %(levelname)s %(name)s: %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%S%z",
            )
        )

    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(log_level)
