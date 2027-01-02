"""Shared OpenTelemetry tracing setup and span-context helpers for all services."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

LOGGER = logging.getLogger(__name__)
TRUTHY_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})
_TRACEPARENT_RE = re.compile(r"^00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$")
_MAX_TRACESTATE_LENGTH = 512
_ZERO_TRACE_ID = "0" * 32
_ZERO_SPAN_ID = "0" * 16


FORCED_FAILURE_SPAN_REASONS: frozenset[str] = frozenset(
    {"error", "spend_cap_exceeded", "security_block", "vm_live_failure"}
)


def should_force_sample_span(reason: str) -> bool:
    """Return True when *reason* requires forced failure span recording."""
    return str(reason or "").strip().lower() in FORCED_FAILURE_SPAN_REASONS


def _enabled() -> bool:
    return os.getenv("OTEL_TRACING_ENABLED", "true").strip().lower() in TRUTHY_VALUES


def _sampling_ratio() -> float:
    """Head-based trace sampling ratio (0.0-1.0).

    Defaults to 0.1 (10%) to bound production trace volume and storage; set
    ``OTEL_SAMPLING_RATIO=1.0`` in dev to capture every trace. A
    ``ParentBased`` sampler wraps this so child spans honor the parent's
    sampling decision.
    """
    try:
        ratio = float(os.getenv("OTEL_SAMPLING_RATIO", "0.1"))
    except ValueError:
        LOGGER.warning("invalid OTEL_SAMPLING_RATIO; falling back to 0.1")
        return 0.1
    return min(1.0, max(0.0, ratio))


def configure_tracing(
    app: Any,
    *,
    service_name: str,
    instrument_httpx: bool = True,
    enabled: bool | None = None,
) -> bool:
    """Configure OTEL tracing with ParentBased ratio sampling for a FastAPI app."""
    is_enabled = _enabled() if enabled is None else enabled
    if not is_enabled:
        return False

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased
    except Exception as exc:
        LOGGER.warning("tracing disabled (dependencies unavailable): %s", exc)
        return False

    raw_endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    if raw_endpoint is not None and not raw_endpoint.strip():
        LOGGER.info(
            "tracing exporter skipped for %s (OTEL_EXPORTER_OTLP_TRACES_ENDPOINT is empty)",
            service_name,
        )
        return False
    endpoint = (raw_endpoint or "http://jaeger:4318/v1/traces").strip()
    sampler = ParentBased(root=TraceIdRatioBased(_sampling_ratio()))
    resource = Resource.create({"service.name": service_name})
    provider = trace.get_tracer_provider()
    if not isinstance(provider, TracerProvider):
        provider = TracerProvider(resource=resource, sampler=sampler)
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        trace.set_tracer_provider(provider)

    try:
        FastAPIInstrumentor.instrument_app(app, excluded_urls="/health,/readyz,/metrics")
    except Exception as exc:
        LOGGER.warning("fastapi tracing instrumentation skipped: %s", exc)

    if instrument_httpx:
        try:
            from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

            HTTPXClientInstrumentor().instrument()
        except Exception as exc:
            LOGGER.warning("httpx tracing instrumentation skipped: %s", exc)

    LOGGER.info("tracing configured for %s via %s", service_name, endpoint)
    return True


def current_trace_id() -> str | None:
    """Return the active 32-hex OTEL trace ID, or ``None`` if unavailable."""
    try:
        from opentelemetry import trace
    except Exception:
        return None

    span = trace.get_current_span()
    context = span.get_span_context() if span is not None else None
    if context is None or not getattr(context, "is_valid", False):
        return None
    trace_id = getattr(context, "trace_id", 0)
    if not isinstance(trace_id, int) or trace_id == 0:
        return None
    return f"{trace_id:032x}"


def current_span_id() -> str | None:
    """Return the active 16-hex OTEL span ID, or ``None`` if unavailable."""
    try:
        from opentelemetry import trace
    except Exception:
        return None

    span = trace.get_current_span()
    context = span.get_span_context() if span is not None else None
    if context is None or not getattr(context, "is_valid", False):
        return None
    span_id = getattr(context, "span_id", 0)
    if not isinstance(span_id, int) or span_id == 0:
        return None
    return f"{span_id:016x}"


def parse_traceparent(value: str | None) -> tuple[str, str, str] | None:
    """Parse and validate a W3C v00 ``traceparent`` header.

    Returns ``(trace_id, parent_span_id, trace_flags)`` when valid, or ``None``
    when missing, malformed, using an invalid version (e.g. ``ff``), or
    containing an all-zero trace or parent-span identifier.
    """
    if not isinstance(value, str):
        return None
    match = _TRACEPARENT_RE.match(value.strip())
    if match is None:
        return None
    trace_id, parent_span_id, trace_flags = match.groups()
    if trace_id == _ZERO_TRACE_ID or parent_span_id == _ZERO_SPAN_ID:
        return None
    return trace_id, parent_span_id, trace_flags


def is_valid_traceparent(value: str | None) -> bool:
    """Return ``True`` if ``value`` is a valid W3C v00 ``traceparent`` header."""
    return parse_traceparent(value) is not None


def _normalize_tracestate(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or any(ch in cleaned for ch in ("\r", "\n", "\x00")):
        return None
    return cleaned[:_MAX_TRACESTATE_LENGTH]


def extract_trace_headers(carrier: Mapping[str, Any] | None) -> dict[str, str]:
    """Extract validated W3C ``traceparent`` and bounded ``tracestate`` headers.

    Lookup is case-insensitive. ``tracestate`` is capped at 512 characters and
    only emitted alongside a valid ``traceparent``.
    """
    if not isinstance(carrier, Mapping):
        return {}
    raw_traceparent: Any = None
    raw_tracestate: Any = None
    for key, value in carrier.items():
        if not isinstance(key, str):
            continue
        lowered = key.lower()
        if lowered == "traceparent" and raw_traceparent is None:
            raw_traceparent = value
        elif lowered == "tracestate" and raw_tracestate is None:
            raw_tracestate = value
    if not isinstance(raw_traceparent, str) or not is_valid_traceparent(raw_traceparent):
        return {}
    extracted: dict[str, str] = {"traceparent": raw_traceparent.strip()}
    tracestate = _normalize_tracestate(raw_tracestate)
    if tracestate is not None:
        extracted["tracestate"] = tracestate
    return extracted


def _has_valid_traceparent(carrier: Mapping[str, str]) -> bool:
    for key, value in carrier.items():
        if key.lower() == "traceparent" and is_valid_traceparent(value):
            return True
    return False


def inject_trace_headers(
    carrier: dict[str, str] | None = None,
    *,
    fallback_traceparent: str | None = None,
) -> dict[str, str]:
    """Inject W3C Trace Context headers using OpenTelemetry or a validated fallback."""
    target: dict[str, str] = carrier if carrier is not None else {}
    try:
        from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

        TraceContextTextMapPropagator().inject(target)
    except Exception as exc:
        LOGGER.debug("otel trace context inject unavailable: %s", exc)
    if (
        not _has_valid_traceparent(target)
        and isinstance(fallback_traceparent, str)
        and is_valid_traceparent(fallback_traceparent)
    ):
        target["traceparent"] = fallback_traceparent.strip()
    return target


def _enter_linked_otel_span(
    name: str,
    extracted: dict[str, str],
    attributes: Mapping[str, Any] | None,
) -> Any | None:
    try:
        from opentelemetry import trace
        from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

        parent_ctx = TraceContextTextMapPropagator().extract(extracted) if extracted else None
        tracer = trace.get_tracer(__name__)
        span_attrs = dict(attributes) if attributes else None
        return tracer.start_as_current_span(
            name,
            context=parent_ctx,
            attributes=span_attrs,
        )
    except Exception as exc:
        LOGGER.debug("otel linked span skipped for %s: %s", name, exc)
        return None


@contextmanager
def start_linked_span(
    name: str,
    *,
    carrier: Mapping[str, Any] | None = None,
    attributes: Mapping[str, Any] | None = None,
) -> Iterator[Any]:
    """Start an OTel span linked to the W3C context extracted from ``carrier``.

    Yields ``None`` cleanly when OpenTelemetry is unavailable or span creation
    cannot be initialized.
    """
    extracted = extract_trace_headers(carrier)
    span_cm = _enter_linked_otel_span(name, extracted, attributes)
    if span_cm is None:
        yield None
        return
    with span_cm as span:
        yield span


def record_forced_failure_span(
    name: str,
    *,
    reason: str,
    attributes: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Record a forced-sampled error span for recognized failure reasons."""
    normalized_reason = str(reason or "").strip().lower()
    force_sampled = should_force_sample_span(normalized_reason)
    merged_attrs: dict[str, Any] = dict(attributes) if attributes else {}
    merged_attrs["force_sample_reason"] = normalized_reason
    merged_attrs["force_sampled"] = force_sampled

    result: dict[str, Any] = {
        "name": name,
        "reason": normalized_reason,
        "force_sampled": force_sampled,
        "recorded": False,
        "trace_id": None,
        "span_id": None,
        "attributes": merged_attrs,
    }
    if not force_sampled:
        return result

    try:
        from opentelemetry import trace
        from opentelemetry.trace import Status, StatusCode

        tracer = trace.get_tracer(__name__)
        with tracer.start_as_current_span(name, attributes=merged_attrs) as span:
            span.set_status(Status(StatusCode.ERROR, normalized_reason))
            ctx = span.get_span_context()
            is_valid = bool(ctx is not None and getattr(ctx, "is_valid", False))
            is_recording_fn = getattr(span, "is_recording", None)
            is_recording = bool(is_recording_fn()) if callable(is_recording_fn) else False
            if is_valid:
                trace_id = getattr(ctx, "trace_id", 0)
                span_id = getattr(ctx, "span_id", 0)
                if isinstance(trace_id, int) and trace_id:
                    result["trace_id"] = f"{trace_id:032x}"
                if isinstance(span_id, int) and span_id:
                    result["span_id"] = f"{span_id:016x}"
            result["recorded"] = is_valid and is_recording
    except Exception as exc:
        LOGGER.debug("forced failure span skipped for %s: %s", name, exc)
    return result


def flush_traces(timeout_millis: int = 4000) -> bool:
    """Force-flush buffered OpenTelemetry spans via ``TracerProvider.force_flush``."""
    try:
        from opentelemetry import trace

        provider = trace.get_tracer_provider()
        force_flush = getattr(provider, "force_flush", None)
        if not callable(force_flush):
            return False
        return bool(force_flush(timeout_millis=max(1, int(timeout_millis))))
    except Exception as exc:
        LOGGER.debug("trace force_flush skipped: %s", exc)
        return False


__all__ = [
    "FORCED_FAILURE_SPAN_REASONS",
    "LOGGER",
    "TRUTHY_VALUES",
    "_enabled",
    "_sampling_ratio",
    "configure_tracing",
    "current_span_id",
    "current_trace_id",
    "extract_trace_headers",
    "flush_traces",
    "inject_trace_headers",
    "is_valid_traceparent",
    "parse_traceparent",
    "record_forced_failure_span",
    "should_force_sample_span",
    "start_linked_span",
]
