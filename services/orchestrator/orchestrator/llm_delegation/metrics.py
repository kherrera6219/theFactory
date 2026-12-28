"""llm_delegation/metrics.py — Prometheus instrumentation for LLM API calls.

Previously the delegation layer had no latency / token / cost / error metrics,
leaving model performance and spend completely unobservable. These counters and
histograms are wired into the provider transport (``providers._call_provider``)
and the token-usage recorder (``config._record_usage_event``).

All recording helpers are non-fatal: observability must never break a mission.
"""
from __future__ import annotations

import logging

from prometheus_client import REGISTRY, Counter, Histogram

LOGGER = logging.getLogger(__name__)


def _get_metric(name: str):
    return REGISTRY._names_to_collectors.get(name)


LLM_REQUESTS_TOTAL = _get_metric("factory_llm_requests_total") or Counter(
    "factory_llm_requests_total",
    "Total LLM API requests",
    ("provider", "model", "agent_id", "status"),  # success | error | timeout | rate_limited
)

LLM_REQUEST_DURATION_SECONDS = (
    _get_metric("factory_llm_request_duration_seconds")
    or Histogram(
        "factory_llm_request_duration_seconds",
        "LLM API request duration",
        ("provider", "model"),
        buckets=(0.5, 1, 2, 5, 10, 30, 60, 120),
    )
)

LLM_TOKENS_TOTAL = _get_metric("factory_llm_tokens_total") or Counter(
    "factory_llm_tokens_total",
    "Total LLM tokens used",
    (
        "provider",
        "model",
        "token_type",
    ),  # prompt | completion | thinking | cached_input | cache_write
)

LLM_ESTIMATED_COST_USD_TOTAL = (
    _get_metric("factory_llm_estimated_cost_usd_total")
    or Counter(
        "factory_llm_estimated_cost_usd_total",
        "Estimated total LLM cost in USD",
        ("provider", "model"),
    )
)

LLM_COST_LEDGER_WRITE_FAILURES_TOTAL = (
    _get_metric("factory_llm_cost_ledger_write_failures_total")
    or Counter(
        "factory_llm_cost_ledger_write_failures_total",
        "Total failed LLM cost ledger persistence attempts",
    )
)


def record_ledger_write_failure() -> None:
    """Increment the cost-ledger persistence failure counter. Never raises."""
    try:
        LLM_COST_LEDGER_WRITE_FAILURES_TOTAL.inc()
    except Exception:  # noqa: BLE001
        LOGGER.warning("failed to increment cost ledger failure metric", exc_info=True)


def record_llm_request(
    *,
    provider: str,
    model: str,
    agent_id: str,
    status: str,
    duration_seconds: float | None = None,
) -> None:
    """Record one LLM request outcome and (optionally) its latency. Never raises."""
    try:
        LLM_REQUESTS_TOTAL.labels(
            provider=provider or "unknown",
            model=model or "unknown",
            agent_id=agent_id or "unknown",
            status=status,
        ).inc()
        if duration_seconds is not None:
            LLM_REQUEST_DURATION_SECONDS.labels(
                provider=provider or "unknown", model=model or "unknown"
            ).observe(max(0.0, duration_seconds))
    except Exception:  # noqa: BLE001
        LOGGER.warning("failed to record llm request metric", exc_info=True)


def record_llm_usage(
    *,
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    thinking_tokens: int = 0,
    cached_input_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> None:
    """Record token counts and cache/thinking-aware estimated cost. Never raises."""
    try:
        prov = provider or "unknown"
        mod = model or "unknown"
        for token_type, count in (
            ("prompt", input_tokens),
            ("completion", output_tokens),
            ("thinking", thinking_tokens),
            ("cached_input", cached_input_tokens),
            ("cache_write", cache_write_tokens),
        ):
            if count:
                LLM_TOKENS_TOTAL.labels(
                    provider=prov, model=mod, token_type=token_type
                ).inc(int(count))

        from ..llm_cost_ledger import estimate_cost_with_cache_breakdown

        breakdown = estimate_cost_with_cache_breakdown(
            provider,
            model,
            input_tokens,
            output_tokens,
            thinking_tokens=thinking_tokens,
            cached_input_tokens=cached_input_tokens,
            cache_write_tokens=cache_write_tokens,
        )
        cost = breakdown.get("cost_usd")
        if breakdown.get("pricing_known") and cost:
            LLM_ESTIMATED_COST_USD_TOTAL.labels(provider=prov, model=mod).inc(float(cost))
    except Exception:  # noqa: BLE001
        LOGGER.warning("failed to record llm usage metric", exc_info=True)
