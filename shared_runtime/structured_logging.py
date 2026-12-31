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
    _active_trace_context,
    _redact_log_value,
    _redact_text,
)

_MISSION_PATH_RE = re.compile(r"/missions/([^/]+)")
_PROJECT_PATH_RE = re.compile(r"/projects/([^/]+)")
_SPRINT_PATH_RE = re.compile(r"/sprints/([^/]+)")
_EPIC_PATH_RE = re.compile(r"/epics/([^/]+)")
_NIGHTSHIFT_PATH_RE = re.compile(r"/nightshift/(?!inbox$|proposals/)([^/]+)")

_TRUTHY_ENV_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})

_CURRENT_MISSION_ID: ContextVar[str | None] = ContextVar(
    "thefactory_structured_mission_id",
    default=None,
)
_CURRENT_PROJECT_ID: ContextVar[str | None] = ContextVar(
    "thefactory_structured_project_id",
    default=None,
)
_CURRENT_SPRINT_ID: ContextVar[str | None] = ContextVar(
    "thefactory_structured_sprint_id",
    default=None,
)
_CURRENT_EPIC_ID: ContextVar[str | None] = ContextVar(
    "thefactory_structured_epic_id",
    default=None,
)
_CURRENT_CORRELATION_ID: ContextVar[str | None] = ContextVar(
    "thefactory_structured_correlation_id",
    default=None,
)
_CURRENT_AGENT_ID: ContextVar[str | None] = ContextVar(
    "thefactory_structured_agent_id",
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


def get_current_project_id() -> str | None:
    """Return the active project ID bound in the current context, if any."""
    return _CURRENT_PROJECT_ID.get()


def get_current_sprint_id() -> str | None:
    """Return the active sprint ID bound in the current context, if any."""
    return _CURRENT_SPRINT_ID.get()


def get_current_epic_id() -> str | None:
    """Return the active epic ID bound in the current context, if any."""
    return _CURRENT_EPIC_ID.get()


def get_current_correlation_id() -> str | None:
    """Return the active correlation ID bound in the current context, if any."""
    return _CURRENT_CORRELATION_ID.get()


def get_current_agent_id() -> str | None:
    """Return the active agent ID bound in the current context, if any."""
    return _CURRENT_AGENT_ID.get()


def _normalize_ctx_value(value: str | None) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


@contextmanager
def mission_log_context(mission_id: str | None) -> Iterator[str | None]:
    """Bind *mission_id* to the active execution context and reset on exit."""
    normalized = _normalize_ctx_value(mission_id)
    token: Token[str | None] = _CURRENT_MISSION_ID.set(normalized)
    try:
        yield normalized
    finally:
        _CURRENT_MISSION_ID.reset(token)


@contextmanager
def project_log_context(project_id: str | None) -> Iterator[str | None]:
    """Bind *project_id* to the active execution context and reset on exit."""
    normalized = _normalize_ctx_value(project_id)
    token: Token[str | None] = _CURRENT_PROJECT_ID.set(normalized)
    try:
        yield normalized
    finally:
        _CURRENT_PROJECT_ID.reset(token)


@contextmanager
def sprint_log_context(sprint_id: str | None) -> Iterator[str | None]:
    """Bind *sprint_id* to the active execution context and reset on exit."""
    normalized = _normalize_ctx_value(sprint_id)
    token: Token[str | None] = _CURRENT_SPRINT_ID.set(normalized)
    try:
        yield normalized
    finally:
        _CURRENT_SPRINT_ID.reset(token)


@contextmanager
def epic_log_context(epic_id: str | None) -> Iterator[str | None]:
    """Bind *epic_id* to the active execution context and reset on exit."""
    normalized = _normalize_ctx_value(epic_id)
    token: Token[str | None] = _CURRENT_EPIC_ID.set(normalized)
    try:
        yield normalized
    finally:
        _CURRENT_EPIC_ID.reset(token)


@contextmanager
def correlation_log_context(correlation_id: str | None) -> Iterator[str | None]:
    """Bind *correlation_id* to the active execution context and reset on exit."""
    normalized = _normalize_ctx_value(correlation_id)
    token: Token[str | None] = _CURRENT_CORRELATION_ID.set(normalized)
    try:
        yield normalized
    finally:
        _CURRENT_CORRELATION_ID.reset(token)


@contextmanager
def agent_log_context(agent_id: str | None) -> Iterator[str | None]:
    """Bind *agent_id* to the active execution context and reset on exit."""
    normalized = _normalize_ctx_value(agent_id)
    token: Token[str | None] = _CURRENT_AGENT_ID.set(normalized)
    try:
        yield normalized
    finally:
        _CURRENT_AGENT_ID.reset(token)


def _resolve_record_field(
    record: logging.LogRecord,
    attr: str,
    fallback: str | None,
) -> str | None:
    raw = getattr(record, attr, None)
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return fallback


class JsonLogFormatter(logging.Formatter):
    """Format log records as single-line JSON with mission and trace correlation."""

    def __init__(self, service_name: str = "thefactory") -> None:
        super().__init__()
        self.service_name: str = service_name

    def format(self, record: logging.LogRecord) -> str:
        """Render *record* as a single-line JSON string."""
        trace_id, span_id = _active_trace_context()
        mission_id = _resolve_record_field(record, "mission_id", _CURRENT_MISSION_ID.get())
        correlation_id = _resolve_record_field(
            record, "correlation_id", _CURRENT_CORRELATION_ID.get()
        )
        agent_id = _resolve_record_field(record, "agent_id", _CURRENT_AGENT_ID.get())

        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "message": _redact_text(record.getMessage()),
            "mission_id": mission_id,
            "correlation_id": correlation_id,
            "agent_id": agent_id,
            "trace_id": trace_id,
            "span_id": span_id,
        }
        for ctx_key, ctx_fallback in (
            ("project_id", _CURRENT_PROJECT_ID.get()),
            ("sprint_id", _CURRENT_SPRINT_ID.get()),
            ("epic_id", _CURRENT_EPIC_ID.get()),
        ):
            resolved = _resolve_record_field(record, ctx_key, ctx_fallback)
            if resolved is not None:
                payload[ctx_key] = resolved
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


def _extract_path_or_header(
    path: str,
    headers: Any,
    pattern: re.Pattern[str],
    header_names: tuple[str, ...],
) -> str | None:
    if path:
        match = pattern.search(path)
        if match:
            value = match.group(1).strip()
            if value:
                return value[:128]
    for name in header_names:
        raw = headers.get(name)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()[:128]
    return None


def _extract_request_log_context(request: Any) -> dict[str, str | None]:
    url = getattr(request, "url", None)
    raw_path = getattr(url, "path", "") if url is not None else ""
    path = raw_path if isinstance(raw_path, str) else ""
    headers = getattr(request, "headers", None) or {}
    project_id = _extract_path_or_header(path, headers, _PROJECT_PATH_RE, ("x-project-id",))
    if not project_id and path:
        ns_match = _NIGHTSHIFT_PATH_RE.search(path)
        if ns_match:
            ns_val = ns_match.group(1).strip()
            if ns_val:
                project_id = ns_val[:128]
    return {
        "mission_id": _extract_path_or_header(path, headers, _MISSION_PATH_RE, ("x-mission-id",)),
        "project_id": project_id,
        "sprint_id": _extract_path_or_header(path, headers, _SPRINT_PATH_RE, ("x-sprint-id",)),
        "epic_id": _extract_path_or_header(path, headers, _EPIC_PATH_RE, ("x-epic-id",)),
        "correlation_id": _extract_path_or_header(
            "", headers, _MISSION_PATH_RE, ("x-correlation-id", "x-request-id")
        ),
        "agent_id": _extract_path_or_header("", headers, _MISSION_PATH_RE, ("x-agent-id",)),
    }


def install_mission_log_context_middleware(app: Any) -> None:
    """Install HTTP middleware binding mission, project, sprint, and epic log context.

    Extracts ``mission_id``, ``project_id``, ``sprint_id``, and ``epic_id`` from
    ``/missions/...``, ``/projects/...``, ``/sprints/...``, ``/epics/...``, and
    ``/nightshift/...`` paths or matching ``X-*`` request headers.
    """

    @app.middleware("http")
    async def _mission_log_context_middleware(
        request: Any,
        call_next: Callable[[Any], Awaitable[Any]],
    ) -> Any:
        ctx = _extract_request_log_context(request)
        with (
            mission_log_context(ctx["mission_id"]),
            project_log_context(ctx["project_id"]),
            sprint_log_context(ctx["sprint_id"]),
            epic_log_context(ctx["epic_id"]),
            correlation_log_context(ctx["correlation_id"]),
            agent_log_context(ctx["agent_id"]),
        ):
            return await call_next(request)
