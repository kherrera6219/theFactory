"""Structured single-line JSON logging with mission and OpenTelemetry trace context.

Provides:
- :class:`JsonLogFormatter` emitting single-line JSON log records containing
  ``ts``, ``level``, ``service``, ``logger``, ``message``, ``mission_id``,
  ``trace_id``, ``span_id``, and (when ``exc_info`` is present) ``exception``.
- :func:`mission_log_context` binding ``mission_id`` via :class:`contextvars.ContextVar`
  with guaranteed token reset on exit.
- :func:`configure_structured_logging` wiring root logging for JSON or plain
  output, respecting ``STRUCTURED_JSON_LOGS=true``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from typing import Any, TextIO

from shared_runtime.logging_config import (
    PiiRedactingFormatter,
    _redact_log_value,
    _redact_text,
)

_MISSION_PATH_RE = re.compile(r"/missions/([^/]+)")

_TRUTHY_ENV_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})

_CURRENT_MISSION_ID: ContextVar[str | None] = ContextVar(
    "thefactory_structured_mission_id",
    default=None,
)

_STANDARD_RECORD_ATTRS: frozenset[str] = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "message",
        "module",
        "msecs",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
    }
)


def get_current_mission_id() -> str | None:
    """Return the active mission ID bound in the current context, if any."""
    return _CURRENT_MISSION_ID.get()


@contextmanager
def mission_log_context(mission_id: str | None) -> Iterator[str | None]:
    """Bind *mission_id* to the active execution context and reset on exit."""
    normalized: str | None = (
        mission_id.strip() if isinstance(mission_id, str) and mission_id.strip() else None
    )
    token: Token[str | None] = _CURRENT_MISSION_ID.set(normalized)
    try:
        yield normalized
    finally:
        _CURRENT_MISSION_ID.reset(token)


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


class JsonLogFormatter(logging.Formatter):
    """Format log records as single-line JSON with mission and trace correlation."""

    def __init__(self, service_name: str = "thefactory") -> None:
        super().__init__()
        self.service_name: str = service_name

    def format(self, record: logging.LogRecord) -> str:
        """Render *record* as a single-line JSON string."""
        trace_id, span_id = _active_trace_context()
        raw_mission_id = getattr(record, "mission_id", None)
        if isinstance(raw_mission_id, str) and raw_mission_id.strip():
            mission_id: str | None = raw_mission_id.strip()
        else:
            mission_id = _CURRENT_MISSION_ID.get()

        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "message": _redact_text(record.getMessage()),
            "mission_id": mission_id,
            "trace_id": trace_id,
            "span_id": span_id,
        }
        if record.exc_info:
            payload["exception"] = _redact_text(self.formatException(record.exc_info))

        for key, value in record.__dict__.items():
            if key in _STANDARD_RECORD_ATTRS or key in payload or key.startswith("_"):
                continue
            redacted = _redact_log_value(value, field_name=key)
            try:
                json.dumps(redacted)
                payload[key] = redacted
            except (TypeError, ValueError):
                payload[key] = _redact_text(repr(redacted))

        return json.dumps(payload, ensure_ascii=False)


def _resolve_log_level(level: str | int | None) -> int:
    """Resolve a numeric log level from an explicit value or ``LOG_LEVEL``."""
    if isinstance(level, int):
        return level
    name = (level if isinstance(level, str) else os.getenv("LOG_LEVEL", "INFO")).strip().upper()
    mapping = logging.getLevelNamesMapping()
    return mapping.get(name, logging.INFO)


def configure_structured_logging(
    service_name: str,
    *,
    json_enabled: bool | None = None,
    level: str | int | None = None,
    stream: TextIO | None = None,
) -> logging.Logger:
    """Configure the root logger for structured JSON or plain-text output.

    When *json_enabled* is ``None``, JSON mode is controlled by
    ``STRUCTURED_JSON_LOGS`` (truthy values: ``1``, ``true``, ``yes``, ``on``)
    or ``LOG_FORMAT=json``.
    """
    if json_enabled is None:
        use_json = (
            os.getenv("STRUCTURED_JSON_LOGS", "").strip().lower() in _TRUTHY_ENV_VALUES
            or os.getenv("LOG_FORMAT", "").strip().lower() == "json"
        )
    else:
        use_json = bool(json_enabled)
    handler: logging.StreamHandler[TextIO] = logging.StreamHandler(stream or sys.stdout)
    if use_json:
        handler.setFormatter(JsonLogFormatter(service_name=service_name))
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
    root.setLevel(_resolve_log_level(level))
    return root


def install_mission_log_context_middleware(app: Any) -> None:
    """Install HTTP middleware binding ``mission_log_context`` per request.

    Extracts ``mission_id`` from ``/missions/{mission_id}`` in the request path
    or from the ``X-Mission-Id`` request header.
    """

    @app.middleware("http")
    async def _mission_log_context_middleware(
        request: Any,
        call_next: Callable[[Any], Awaitable[Any]],
    ) -> Any:
        mission_id: str | None = None
        url = getattr(request, "url", None)
        path = getattr(url, "path", "") if url is not None else ""
        if isinstance(path, str):
            match = _MISSION_PATH_RE.search(path)
            if match:
                mission_id = match.group(1)
        if not mission_id:
            headers = getattr(request, "headers", None) or {}
            header_val = headers.get("x-mission-id")
            if isinstance(header_val, str) and header_val.strip():
                mission_id = header_val.strip()[:128]
        with mission_log_context(mission_id):
            return await call_next(request)
