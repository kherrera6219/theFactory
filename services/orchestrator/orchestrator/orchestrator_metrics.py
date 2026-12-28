from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from typing import Any

from prometheus_client import REGISTRY, Counter, Gauge, Histogram

LOGGER = logging.getLogger(__name__)
_LAST_ACTIVE_REFRESH_AT: float = 0.0
_ACTIVE_REFRESH_MIN_INTERVAL_SECONDS: float = 10.0


def _get_metric(name: str):
    return REGISTRY._names_to_collectors.get(name)


# Using a helper to avoid "Duplicated timeseries" error in tests
REQUEST_COUNTER = _get_metric("orchestrator_http_requests_total") or Counter(
    "orchestrator_http_requests_total",
    "Total HTTP requests served by orchestrator",
    ("method", "path", "status_code"),
)

REQUEST_LATENCY = _get_metric("orchestrator_http_request_duration_seconds") or Histogram(
    "orchestrator_http_request_duration_seconds",
    "HTTP request latency in seconds for orchestrator",
    ("method", "path"),
)

LLM_FALLBACK_TOTAL = _get_metric("llm_fallback_total") or Counter(
    "llm_fallback_total",
    "Count of silent LLM fallbacks",
    ("agent_id", "reason"),
)

# ---------------------------------------------------------------------------
# Mission lifecycle, AI, RQCA & RAG metrics
# ---------------------------------------------------------------------------

MISSION_TRANSITIONS_TOTAL = _get_metric("factory_mission_transitions_total") or Counter(
    "factory_mission_transitions_total",
    "Total mission state transitions",
    ("from_state", "to_state", "engine"),  # engine = v2 | langgraph | legacy
)

MISSION_OUTCOMES_TOTAL = _get_metric("factory_mission_outcomes_total") or Counter(
    "factory_mission_outcomes_total",
    "Total mission terminal outcomes",
    ("outcome",),  # complete | failed | timeout
)

MISSIONS_ACTIVE = _get_metric("factory_missions_active") or Gauge(
    "factory_missions_active",
    "Currently active missions by state",
    ("state",),  # QUEUED | RUNNING | VERIFIED
)

MISSION_OLDEST_RUNNING_SECONDS = (
    _get_metric("factory_mission_oldest_running_seconds")
    or Gauge(
        "factory_mission_oldest_running_seconds",
        "Age in seconds of the oldest mission currently in RUNNING state",
    )
)

MISSION_DURATION_SECONDS = _get_metric("factory_mission_duration_seconds") or Histogram(
    "factory_mission_duration_seconds",
    "Mission duration from intake to terminal state",
    ("outcome",),  # complete | failed
    buckets=(30, 60, 120, 300, 600, 1200, 1800, 3600),
)

# Unix timestamp of the most recent mission transition. Retained for backwards
# compatibility alongside ``factory_mission_oldest_running_seconds``.
MISSION_LAST_TRANSITION_TIMESTAMP = (
    _get_metric("factory_mission_last_transition_timestamp")
    or Gauge(
        "factory_mission_last_transition_timestamp",
        "Unix timestamp of the most recent mission state transition",
    )
)

RQCA_VERDICTS_TOTAL = _get_metric("factory_rqca_verdicts_total") or Counter(
    "factory_rqca_verdicts_total",
    "Total RQCA runtime QC verdicts recorded",
    ("verdict", "language"),
)

RAG_RETRIEVAL_TOTAL = _get_metric("factory_rag_retrieval_total") or Counter(
    "factory_rag_retrieval_total",
    "Total Knowledge Lake / RAG retrieval calls",
    ("backend", "status"),
)

RAG_RETRIEVAL_DURATION_SECONDS = (
    _get_metric("factory_rag_retrieval_duration_seconds")
    or Histogram(
        "factory_rag_retrieval_duration_seconds",
        "Knowledge Lake / RAG retrieval latency in seconds",
        ("backend",),
        buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
    )
)

AI_MISSION_COST_USD = _get_metric("factory_ai_mission_cost_usd") or Histogram(
    "factory_ai_mission_cost_usd",
    "Estimated LLM cost per mission in USD",
    ("outcome",),
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 25.0),
)

# Active-gauge states we track explicitly. Other intermediate states are not
# surfaced on the gauge to keep cardinality bounded and the alert query simple.
_ACTIVE_GAUGE_STATES = ("QUEUED", "RUNNING", "VERIFIED")
_TERMINAL_STATES = {"COMPLETE", "FAILED"}


def record_mission_transition(
    *,
    from_state: str | None,
    to_state: str,
    engine: str,
    started_at_epoch: float | None = None,
) -> None:
    """Record Prometheus metrics for a single mission state transition.

    Never raises — observability must not break the mission pipeline. Called
    from ``insert_mission_event`` where authoritative previous→new state is known.
    """
    try:
        from_label = from_state or "none"
        MISSION_TRANSITIONS_TOTAL.labels(
            from_state=from_label, to_state=to_state, engine=engine
        ).inc()
        MISSION_LAST_TRANSITION_TIMESTAMP.set(time.time())

        if from_state in _ACTIVE_GAUGE_STATES and from_state != to_state:
            MISSIONS_ACTIVE.labels(state=from_state).dec()
        if to_state in _ACTIVE_GAUGE_STATES and from_state != to_state:
            MISSIONS_ACTIVE.labels(state=to_state).inc()

        if to_state in _TERMINAL_STATES:
            outcome = "complete" if to_state == "COMPLETE" else "failed"
            MISSION_OUTCOMES_TOTAL.labels(outcome=outcome).inc()
            if started_at_epoch is not None:
                duration = max(0.0, time.time() - started_at_epoch)
                MISSION_DURATION_SECONDS.labels(outcome=outcome).observe(duration)
    except Exception:  # noqa: BLE001
        LOGGER.warning("failed to record mission transition metric", exc_info=True)


def _mission_age_seconds(created_at: Any, now_ts: float) -> float:
    if isinstance(created_at, datetime):
        dt = created_at if created_at.tzinfo is not None else created_at.replace(tzinfo=UTC)
        return max(0.0, now_ts - dt.timestamp())
    if isinstance(created_at, str) and created_at.strip():
        try:
            parsed = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
            dt = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
            return max(0.0, now_ts - dt.timestamp())
        except ValueError:
            return 0.0
    return 0.0


def refresh_active_mission_metrics(
    settings: Any,
    *,
    force: bool = False,
    now_epoch: float | None = None,
) -> dict[str, Any]:
    """Reconcile ``factory_missions_active`` and ``factory_mission_oldest_running_seconds`` from DB."""
    global _LAST_ACTIVE_REFRESH_AT
    now_mono = time.monotonic()
    if not force and (now_mono - _LAST_ACTIVE_REFRESH_AT) < _ACTIVE_REFRESH_MIN_INTERVAL_SECONDS:
        return {"refreshed": False}

    try:
        from . import storage
        from .models import MissionState

        state_enums = (MissionState.queued, MissionState.running, MissionState.verified)
        active_missions = storage.list_missions_in_states(settings, state_enums, 2000)
        counts = {state: 0 for state in _ACTIVE_GAUGE_STATES}
        now_ts = float(now_epoch if now_epoch is not None else time.time())
        oldest_running = 0.0
        for mission in active_missions or ():
            state_val = str(getattr(mission.state, "value", mission.state)).upper()
            if state_val in counts:
                counts[state_val] += 1
            if state_val == "RUNNING":
                age = _mission_age_seconds(getattr(mission, "created_at", None), now_ts)
                if age > oldest_running:
                    oldest_running = age

        for state_label, count in counts.items():
            MISSIONS_ACTIVE.labels(state=state_label).set(count)
        MISSION_OLDEST_RUNNING_SECONDS.set(oldest_running)
        _LAST_ACTIVE_REFRESH_AT = now_mono
        return {
            "refreshed": True,
            "counts": counts,
            "oldest_running_seconds": round(oldest_running, 2),
        }
    except Exception:  # noqa: BLE001
        LOGGER.debug("failed to refresh active mission metrics from DB", exc_info=True)
        return {"refreshed": False}


def record_rqca_verdict(*, verdict: str, language: str = "unknown") -> None:
    """Record a single RQCA runtime QC verdict."""
    try:
        normalized_verdict = str(verdict or "UNKNOWN").strip().upper() or "UNKNOWN"
        normalized_lang = str(language or "unknown").strip().lower() or "unknown"
        RQCA_VERDICTS_TOTAL.labels(verdict=normalized_verdict, language=normalized_lang).inc()
    except Exception:  # noqa: BLE001
        LOGGER.debug("failed to record RQCA verdict metric", exc_info=True)


def observe_rag_retrieval(
    *,
    backend: str,
    status: str,
    duration_seconds: float,
) -> None:
    """Record latency and outcome for a Knowledge Lake / RAG retrieval."""
    try:
        b_label = str(backend or "unknown").strip().lower() or "unknown"
        s_label = str(status or "unknown").strip().lower() or "unknown"
        RAG_RETRIEVAL_TOTAL.labels(backend=b_label, status=s_label).inc()
        RAG_RETRIEVAL_DURATION_SECONDS.labels(backend=b_label).observe(
            max(0.0, float(duration_seconds))
        )
    except Exception:  # noqa: BLE001
        LOGGER.debug("failed to record RAG retrieval metric", exc_info=True)


def observe_ai_mission_cost(*, outcome: str, cost_usd: float) -> None:
    """Record estimated LLM spend in USD for a completed or failed mission."""
    try:
        o_label = str(outcome or "unknown").strip().lower() or "unknown"
        AI_MISSION_COST_USD.labels(outcome=o_label).observe(max(0.0, float(cost_usd)))
    except Exception:  # noqa: BLE001
        LOGGER.debug("failed to record AI mission cost metric", exc_info=True)
