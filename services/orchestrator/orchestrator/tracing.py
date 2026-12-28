"""OpenTelemetry tracing façade for orchestrator backed by ``shared_runtime.tracing``."""

from __future__ import annotations

import functools
import inspect
from contextlib import contextmanager
from typing import Any

from thefactory_common.tracing import (
    extract_envelope_trace_context,
    extract_w3c_trace_context,
    inject_envelope_trace_context,
    inject_w3c_trace_context,
)

from shared_runtime.tracing import (
    LOGGER,
    TRUTHY_VALUES,
    _enabled,
    _sampling_ratio,
    current_span_id,
    current_trace_id,
    extract_trace_headers,
    inject_trace_headers,
    start_linked_span,
)
from shared_runtime.tracing import (
    configure_tracing as _shared_configure_tracing,
)


def configure_tracing(app: Any, *, service_name: str) -> bool:
    """Configure OTEL tracing for the orchestrator service."""
    if not _enabled():
        return False
    return _shared_configure_tracing(
        app,
        service_name=service_name,
        instrument_httpx=True,
        enabled=True,
    )


@contextmanager
def trace_from_carrier(
    operation_name: str,
    carrier: dict[str, Any] | None,
    attributes: dict[str, Any] | None = None,
):
    """Context manager to start a span linked to an upstream parent extracted from carrier."""
    if not _enabled() or not carrier:
        yield None
        return

    from opentelemetry import trace

    extracted_ctx = extract_w3c_trace_context(carrier)
    tracer = trace.get_tracer(__name__)
    with tracer.start_as_current_span(operation_name, context=extracted_ctx) as span:
        if attributes:
            for k, v in attributes.items():
                span.set_attribute(k, str(v))
        yield span


def _set_span_attributes(span: Any, attributes: dict[str, Any] | None) -> None:
    if attributes:
        for key, value in attributes.items():
            span.set_attribute(key, str(value))


def _make_sync_wrapper(func: Any, operation_name: str, attributes: dict[str, Any] | None) -> Any:
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            from opentelemetry import trace

            tracer = trace.get_tracer(__name__)
            with tracer.start_as_current_span(operation_name) as span:
                _set_span_attributes(span, attributes)
                return func(*args, **kwargs)
        except Exception:
            return func(*args, **kwargs)

    return wrapper


def _make_async_wrapper(func: Any, operation_name: str, attributes: dict[str, Any] | None) -> Any:
    @functools.wraps(func)
    async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            from opentelemetry import trace

            tracer = trace.get_tracer(__name__)
            with tracer.start_as_current_span(operation_name) as span:
                _set_span_attributes(span, attributes)
                return await func(*args, **kwargs)
        except Exception:
            return await func(*args, **kwargs)

    return async_wrapper


def trace_operation(operation_name: str, attributes: dict[str, Any] | None = None):
    """Decorator to trace a function call with OTEL spans."""

    def decorator(func: Any) -> Any:
        if not _enabled():
            return func
        if inspect.iscoroutinefunction(func):
            return _make_async_wrapper(func, operation_name, attributes)
        return _make_sync_wrapper(func, operation_name, attributes)

    return decorator


__all__ = [
    "LOGGER",
    "TRUTHY_VALUES",
    "_enabled",
    "_sampling_ratio",
    "configure_tracing",
    "current_span_id",
    "current_trace_id",
    "extract_envelope_trace_context",
    "extract_trace_headers",
    "extract_w3c_trace_context",
    "inject_envelope_trace_context",
    "inject_trace_headers",
    "inject_w3c_trace_context",
    "start_linked_span",
    "trace_from_carrier",
    "trace_operation",
]
