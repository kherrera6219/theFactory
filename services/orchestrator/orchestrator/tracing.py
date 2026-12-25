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
        instrument_httpx=False,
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


def trace_operation(operation_name: str, attributes: dict[str, Any] | None = None):
    """Decorator to trace a function call with OTEL spans."""

    def decorator(func):
        if not _enabled():
            return func

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            try:
                from opentelemetry import trace

                tracer = trace.get_tracer(__name__)
                with tracer.start_as_current_span(operation_name) as span:
                    if attributes:
                        for key, value in attributes.items():
                            span.set_attribute(key, str(value))
                    return func(*args, **kwargs)
            except Exception:
                return func(*args, **kwargs)

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            try:
                from opentelemetry import trace

                tracer = trace.get_tracer(__name__)
                with tracer.start_as_current_span(operation_name) as span:
                    if attributes:
                        for key, value in attributes.items():
                            span.set_attribute(key, str(value))
                    return await func(*args, **kwargs)
            except Exception:
                return await func(*args, **kwargs)

        if inspect.iscoroutinefunction(func):
            return async_wrapper
        return wrapper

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
    "extract_w3c_trace_context",
    "inject_envelope_trace_context",
    "inject_w3c_trace_context",
    "trace_from_carrier",
    "trace_operation",
]
