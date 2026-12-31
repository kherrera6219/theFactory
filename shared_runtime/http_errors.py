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
  :class:`FactoryError`, :class:`RequestValidationError`,
  :class:`starlette.exceptions.HTTPException`, and uncaught :class:`Exception`
  instances. Every error response includes ``X-Correlation-Id`` and never
  exposes stack traces or secret tokens.
"""

from __future__ import annotations

import logging
import os
import uuid
from collections.abc import Sequence
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from shared_runtime.errors import ErrorCategory, ErrorSeverity, FactoryError, wrap_unexpected
from shared_runtime.pii_guard import redact_pii

SEVERITY_HTTP_STATUS: dict[ErrorSeverity, int] = {
    ErrorSeverity.INFO: 200,
    ErrorSeverity.WARNING: 400,
    ErrorSeverity.RECOVERABLE: 400,
    ErrorSeverity.CRITICAL: 500,
    ErrorSeverity.FATAL: 500,
}

CATEGORY_HTTP_STATUS: dict[ErrorCategory, int] = {
    ErrorCategory.VALIDATION: 400,
    ErrorCategory.SIGNATURE: 401,
    ErrorCategory.PERMISSION: 403,
    ErrorCategory.INTEGRITY: 409,
    ErrorCategory.CONFIGURATION: 503,
    ErrorCategory.DATABASE: 503,
    ErrorCategory.MODEL_EXECUTION: 503,
}

_SEMANTIC_CATEGORY_STATUS: dict[str, int] = {
    "AUTH": 401,
    "AUTHENTICATION": 401,
    "UNAUTHORIZED": 401,
    "FORBIDDEN": 403,
    "NOT_FOUND": 404,
    "CONFLICT": 409,
    "RATE_LIMIT": 429,
    "TOO_MANY_REQUESTS": 429,
    "DEPENDENCY": 503,
    "SERVICE_UNAVAILABLE": 503,
}

PROBLEM_JSON_MEDIA_TYPE = "application/problem+json"

_MAX_CORRELATION_ID_LEN = 128
_MAX_VALIDATION_INPUT_LEN = 200


def resolve_http_status(exc: FactoryError) -> int:
    """Resolve an HTTP status code from semantic ``ErrorCategory`` then ``ErrorSeverity``."""
    category = exc.category
    if isinstance(category, ErrorCategory):
        mapped = CATEGORY_HTTP_STATUS.get(category)
        if mapped is not None:
            return mapped
    token = getattr(category, "code_token", "")
    semantic = _SEMANTIC_CATEGORY_STATUS.get(str(token).upper())
    if semantic is not None:
        return semantic
    return SEVERITY_HTTP_STATUS.get(exc.severity, 500)


def _problem_json_default_enabled() -> bool:
    return os.getenv("API_PROBLEM_JSON_DEFAULT", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _request_path(request: Request) -> str:
    url = getattr(request, "url", None)
    return str(getattr(url, "path", "") or "")


def _http_status_title(status_code: int) -> str:
    try:
        return HTTPStatus(status_code).phrase
    except ValueError:
        return f"HTTP {status_code}"


def prefers_problem_json(request: Request) -> bool:
    """Return True when RFC 9457 ``application/problem+json`` is negotiated or default-enabled."""
    if _problem_json_default_enabled():
        return True
    headers = getattr(request, "headers", None) or {}
    accept = str(headers.get("accept") or "").lower()
    return PROBLEM_JSON_MEDIA_TYPE in accept


def build_problem_payload(
    *,
    error_code: str,
    title: str,
    status: int,
    instance: str,
    detail: Any,
    correlation_id: str,
) -> dict[str, Any]:
    """Build an RFC 9457 problem-details payload keeping backward-compatible keys."""
    return {
        "type": f"urn:thefactory:error:{error_code.lower()}",
        "title": title,
        "status": status,
        "instance": instance,
        "detail": detail,
        "error_code": error_code,
        "correlation_id": correlation_id,
    }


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
        # "vault" holds provider API keys, whose formats redact_pii may not recognize.
        return {
            str(k): "[REDACTED]" if str(k).lower() == "vault" else redact_error_value(v)
            for k, v in value.items()
        }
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


def _build_error_response(
    request: Request,
    *,
    status_code: int,
    detail: Any,
    error_code: str,
    title: str,
    correlation_id: str,
    extra_headers: dict[str, str] | None = None,
) -> JSONResponse:
    headers = dict(extra_headers or {})
    if "x-correlation-id" not in {k.lower() for k in headers}:
        headers["X-Correlation-Id"] = correlation_id
    if prefers_problem_json(request):
        return JSONResponse(
            status_code=status_code,
            content=build_problem_payload(
                error_code=error_code,
                title=title,
                status=status_code,
                instance=_request_path(request),
                detail=detail,
                correlation_id=correlation_id,
            ),
            headers=headers,
            media_type=PROBLEM_JSON_MEDIA_TYPE,
        )
    return JSONResponse(
        status_code=status_code,
        content={"detail": detail},
        headers=headers,
    )


def build_http_error_response(
    request: Request,
    exc: StarletteHTTPException,
) -> JSONResponse:
    """Render an ``HTTPException`` using legacy JSON or RFC 9457 ``problem+json``."""
    correlation_id = extract_correlation_id(request)
    return _build_error_response(
        request,
        status_code=exc.status_code,
        detail=redact_error_value(exc.detail),
        error_code=f"FACTORY-HTTP-{exc.status_code}",
        title=_http_status_title(exc.status_code),
        correlation_id=correlation_id,
        extra_headers=dict(getattr(exc, "headers", None) or {}),
    )


def install_standard_error_handlers(
    app: FastAPI,
    *,
    component: str,
    logger: logging.Logger | None = None,
) -> None:
    """Register standard ``FactoryError``, validation, HTTP, and catch-all handlers."""
    log = logger or logging.getLogger(component)

    @app.exception_handler(FactoryError)
    async def _factory_error_handler(request: Request, exc: FactoryError) -> JSONResponse:
        if exc.correlation_id is None:
            exc.correlation_id = extract_correlation_id(request)
        log.warning("FactoryError %s: %s", exc.error_code, exc.to_dict())
        return _build_error_response(
            request,
            status_code=resolve_http_status(exc),
            detail=exc.to_user_payload(),
            error_code=exc.error_code,
            title=exc.category.value,
            correlation_id=exc.correlation_id,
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
            _request_path(request),
            correlation_id,
            len(sanitized),
        )
        return _build_error_response(
            request,
            status_code=422,
            detail=sanitized,
            error_code="FACTORY-VALIDATION-001",
            title="RequestValidationError",
            correlation_id=correlation_id,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_exception_handler(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        return build_http_error_response(request, exc)

    @app.exception_handler(Exception)
    async def _unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        correlation_id = extract_correlation_id(request)
        wrapped = wrap_unexpected(
            exc,
            component=component,
            operation=f"{request.method} {_request_path(request)}",
            correlation_id=correlation_id,
        )
        log.error(
            "Unhandled exception %s: %s",
            wrapped.error_code,
            wrapped.to_dict(),
            exc_info=exc,
        )
        return _build_error_response(
            request,
            status_code=500,
            detail=wrapped.to_user_payload(),
            error_code=wrapped.error_code,
            title=wrapped.category.value,
            correlation_id=correlation_id,
        )
