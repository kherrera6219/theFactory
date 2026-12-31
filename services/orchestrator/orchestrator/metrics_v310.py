"""Low-cardinality Prometheus metrics for v3.1.0 orchestration workflows.

Uses safe duplicate-registration lookup matching ``orchestrator_metrics.py`` so
modules remain safely re-importable across test runs. Every helper swallows
metric errors so observability can never disrupt mission or queue execution.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from prometheus_client import REGISTRY, Counter

LOGGER = logging.getLogger(__name__)

_SAFE_LABEL_RE = re.compile(r"[^a-z0-9_]+")

_MERGE_QUEUE_OUTCOMES: frozenset[str] = frozenset(
    {
        "merged",
        "conflict_escalated",
        "gate_failed",
        "cancelled",
        "lease_busy",
        "lease_lost",
        "queue_empty",
    }
)
_NIGHTSHIFT_STATUSES: frozenset[str] = frozenset(
    {
        "completed",
        "budget_capped",
        "failed",
        "emergency_stopped",
        "yielded_to_active_missions",
        "no_accepted_workspace",
    }
)
_NIGHTSHIFT_ROUTING_MODES: frozenset[str] = frozenset(
    {
        "local_ollama",
        "tier4_economy",
        "tiered_standard",
        "none",
    }
)
_SPRINT_DISPATCH_OUTCOMES: frozenset[str] = frozenset(
    {
        "dispatched",
        "empty",
        "inactive",
        "lease_busy",
    }
)
_EPIC_INTEGRATION_OUTCOMES: frozenset[str] = frozenset(
    {
        "passed",
        "blocked",
    }
)


def _get_metric(name: str) -> Any:
    return REGISTRY._names_to_collectors.get(name)


def _normalize_label(raw: str | None, allowed: frozenset[str], *, default: str = "other") -> str:
    cleaned = _SAFE_LABEL_RE.sub("_", str(raw or "").strip().lower()).strip("_")
    return cleaned if cleaned in allowed else default


MERGE_QUEUE_OUTCOMES_TOTAL = _get_metric("factory_merge_queue_outcomes_total") or Counter(
    "factory_merge_queue_outcomes_total",
    "Total Merge Queue processing outcomes",
    ("outcome",),
)

NIGHTSHIFT_RUNS_TOTAL = _get_metric("factory_nightshift_runs_total") or Counter(
    "factory_nightshift_runs_total",
    "Total Night Shift maintenance runs by terminal status and routing mode",
    ("status", "routing_mode"),
)

NIGHTSHIFT_SPEND_USD_TOTAL = _get_metric("factory_nightshift_spend_usd_total") or Counter(
    "factory_nightshift_spend_usd_total",
    "Cumulative Night Shift LLM spend in USD",
)

SPRINT_WAVE_DISPATCHES_TOTAL = _get_metric("factory_sprint_wave_dispatches_total") or Counter(
    "factory_sprint_wave_dispatches_total",
    "Total Sprint wave dispatch attempts by outcome",
    ("outcome",),
)

EPIC_INTEGRATIONS_TOTAL = _get_metric("factory_epic_integrations_total") or Counter(
    "factory_epic_integrations_total",
    "Total Multi-Department Epic integration verification outcomes",
    ("outcome",),
)


def record_merge_queue_outcome(outcome: str) -> None:
    """Increment ``factory_merge_queue_outcomes_total`` for *outcome*."""
    try:
        label = _normalize_label(outcome, _MERGE_QUEUE_OUTCOMES)
        MERGE_QUEUE_OUTCOMES_TOTAL.labels(outcome=label).inc()
    except Exception:  # noqa: BLE001
        LOGGER.debug("failed to record merge queue outcome metric", exc_info=True)


def record_nightshift_run(
    *,
    status: str,
    routing_mode: str,
    spent_usd: float = 0.0,
) -> None:
    """Record a Night Shift run outcome and any positive spend in USD."""
    try:
        s_label = _normalize_label(status, _NIGHTSHIFT_STATUSES)
        r_label = _normalize_label(routing_mode, _NIGHTSHIFT_ROUTING_MODES, default="other")
        NIGHTSHIFT_RUNS_TOTAL.labels(status=s_label, routing_mode=r_label).inc()
        spend = float(spent_usd or 0.0)
        if spend > 0.0:
            NIGHTSHIFT_SPEND_USD_TOTAL.inc(spend)
    except Exception:  # noqa: BLE001
        LOGGER.debug("failed to record nightshift run metric", exc_info=True)


def record_sprint_wave_dispatch(outcome: str) -> None:
    """Increment ``factory_sprint_wave_dispatches_total`` for *outcome*."""
    try:
        label = _normalize_label(outcome, _SPRINT_DISPATCH_OUTCOMES)
        SPRINT_WAVE_DISPATCHES_TOTAL.labels(outcome=label).inc()
    except Exception:  # noqa: BLE001
        LOGGER.debug("failed to record sprint wave dispatch metric", exc_info=True)


def record_epic_integration(outcome: str) -> None:
    """Increment ``factory_epic_integrations_total`` for *outcome*."""
    try:
        label = _normalize_label(outcome, _EPIC_INTEGRATION_OUTCOMES)
        EPIC_INTEGRATIONS_TOTAL.labels(outcome=label).inc()
    except Exception:  # noqa: BLE001
        LOGGER.debug("failed to record epic integration metric", exc_info=True)


__all__ = [
    "EPIC_INTEGRATIONS_TOTAL",
    "MERGE_QUEUE_OUTCOMES_TOTAL",
    "NIGHTSHIFT_RUNS_TOTAL",
    "NIGHTSHIFT_SPEND_USD_TOTAL",
    "SPRINT_WAVE_DISPATCHES_TOTAL",
    "record_epic_integration",
    "record_merge_queue_outcome",
    "record_nightshift_run",
    "record_sprint_wave_dispatch",
]
