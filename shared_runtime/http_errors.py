"""Shared FastAPI exception handlers implementing the Local-First Error Standard.

Kept separate from :mod:`shared_runtime.errors` so the core error model remains
stdlib-only and usable without FastAPI installed.

Provides:
- :func:`extract_correlation_id` — reuses ``request.state.correlation_id``,
  ``X-Request-Id``, or ``X-Correlation-Id`` (capped to 128 chars), otherwise
  generates a UUID string.
- :func:`sanitize_validation_errors` — clones FastAPI/Pydantic validation error
  entries, redacts PII/secrets from ``msg`` and ``input``, and caps oversized
  ``input`` previews while preserving ``loc``, ``msg``, and ``type``.
- :func:`install_standard_error_handlers` — attaches consistent handlers for
  :class:`FactoryError`, :class:`RequestValidationError`, and uncaught
  :class:`Exception` instances. Every error response includes
  ``X-Correlation-Id`` and never exposes stack traces or secret tokens.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from shared_runtime.errors import ErrorSeverity, FactoryError, wrap_unexpected
from shared_runtime.pii_guard import redact_pii

SEVERITY_HTTP_STATUS: dict[ErrorSeverity, int] = {
    ErrorSeverity.INFO: 200,
    ErrorSeverity.WARNING: 400,
    ErrorSeverity.RECOVERABLE: 400,
    ErrorSeverity.CRITICAL: 500,
    ErrorSeverity.FATAL: 500,
}

_MAX_CORRELATION_ID_LEN = 128
_MAX_VALIDATION_INPUT_LEN = 200


def extract_correlation_id(request: Request) -> str:
    """Return a bounded correlation ID for ``request``."""
    state_value = getattr(getattr(request, "state", None), "correlation_id", None)
    if isinstance(state_value, str) and state_value.strip():
        return state_value.strip()[:_MAX_CORRELATION_ID_LEN]
    headers = getattr(request, "headers", None) or {}
    header = (
        headers.get("x-request-id")
        or headers.get("x-correlation-id")
        or ""
    ).strip()
    if header:
        return header[:_MAX_CORRELATION_ID_LEN]
    return str(uuid.uuid4())


def redact_error_value(value: Any) -> Any:
    """Recursively redact recognized secrets/PII from JSON-compatible error data."""
    if isinstance(value, str):
        cleaned, _ = redact_pii(value)
        return cleaned
    if isinstance(value, list):
        return [redact_error_value(item) for item in value]
    if isinstance(value, tuple):
        return [redact_error_value(item) for item in value]
    if isinstance(value, dict):
        return {str(k): redact_error_value(v) for k, v in value.items()}
    return value


def _sanitize_validation_input(value: Any) -> Any:
    if isinstance(value, str):
        cleaned, _ = redact_pii(value)
        if len(cleaned) > _MAX_VALIDATION_INPUT_LEN:
            return f"{cleaned[:_MAX_VALIDATION_INPUT_LEN]}..."
        return cleaned
    if isinstance(value, (dict, list, tuple)):
        return redact_error_value(value)
    return value


def sanitize_validation_errors(errors: Sequence[Any]) -> list[Any]:
    """Return JSON-safe, secret-redacted copies of FastAPI validation errors."""
    sanitized: list[Any] = []
    for item in errors:
        if not isinstance(item, dict):
            sanitized.append(redact_error_value(item))
            continue
        entry: dict[str, Any] = {}
        for key, value in item.items():
            if key == "msg" and isinstance(value, str):
                cleaned, _ = redact_pii(value)
                entry[key] = cleaned
            elif key == "input":
                entry[key] = _sanitize_validation_input(value)
            elif key == "ctx":
                entry[key] = redact_error_value(value)
            else:
                entry[key] = value
        sanitized.append(entry)
    return sanitized


def install_standard_error_handlers(
    app: FastAPI,
    *,
    component: str,
    logger: logging.Logger | None = None,
) -> None:
    """Register standard ``FactoryError``, validation, and catch-all handlers."""
    log = logger or logging.getLogger(component)

    @app.exception_handler(FactoryError)
    async def _factory_error_handler(request: Request, exc: FactoryError) -> JSONResponse:
        if exc.correlation_id is None:
            exc.correlation_id = extract_correlation_id(request)
        log.warning("FactoryError %s: %s", exc.error_code, exc.to_dict())
        status = SEVERITY_HTTP_STATUS.get(exc.severity, 500)
        return JSONResponse(
            status_code=status,
            content={"detail": exc.to_user_payload()},
            headers={"X-Correlation-Id": exc.correlation_id},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        correlation_id = extract_correlation_id(request)
        sanitized = sanitize_validation_errors(exc.errors())
        log.warning(
            "RequestValidationError on %s %s (correlation_id=%s, count=%d)",
            request.method,
            request.url.path,
            correlation_id,
            len(sanitized),
        )
        return JSONResponse(
            status_code=422,
            content={"detail": sanitized},
            headers={"X-Correlation-Id": correlation_id},
        )

    @app.exception_handler(Exception)
    async def _unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        correlation_id = extract_correlation_id(request)
        wrapped = wrap_unexpected(
            exc,
            component=component,
            operation=f"{request.method} {request.url.path}",
            correlation_id=correlation_id,
        )
        log.error(
            "Unhandled exception %s: %s",
            wrapped.error_code,
            wrapped.to_dict(),
            exc_info=exc,
        )
        return JSONResponse(
            status_code=500,
            content={"detail": wrapped.to_user_payload()},
            headers={"X-Correlation-Id": correlation_id},
        )
