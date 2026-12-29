from __future__ import annotations

import asyncio
import logging
import os
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response

from shared_runtime.pagination import (
    apply_collection_query,
    attach_pagination_headers,
    decode_cursor,
)

from .. import storage
from ..agent_integrations import build_agent_integration_record, build_agent_integrations_snapshot
from ..agent_registry import AGENT_REGISTRY, normalize_language
from ..auth import AuthContext
from ..heartbeat_service import (
    AGENT_HEARTBEAT_STALE_SECONDS,
    _state_for_agent,
    _workload_for_agent,
    probe_agent_health,
)
from ..mission_attention import is_system_mission, mission_is_blocked
from ..models import AlertStateUpdate, MissionRecord
from ..protocol_bus_producer import fetch_lane_activity
from ._deps import INTERNAL_AUTH_DEP, MUTATION_AUTH_DEP

LOGGER = logging.getLogger(__name__)

router = APIRouter()

# Alerts are recomputed fresh from live health signals on every request (see
# _build_operational_alerts) — there is no incident-record table to persist
# acknowledge/resolve state against. Overlaying a Redis-backed ack, keyed by
# the alert's stable alert_id and expiring after ALERT_ACK_TTL_SECONDS, lets
# an operator's "Acknowledge"/"Mark Resolved" survive a refresh without
# permanently silencing a still-broken condition forever.
ALERT_ACK_REDIS_PREFIX = "alert:ack"
ALERT_ACK_TTL_SECONDS = int(os.getenv("ALERT_ACK_TTL_SECONDS", "86400"))

# Every alert_id _build_operational_alerts can ever emit — fetched up front so
# an ack made while a condition is transiently absent (e.g. acknowledging a
# consumer-restart blip right as it recovers) still applies if it recurs
# before the TTL expires.
KNOWN_ALERT_IDS = (
    "runtime-redis-unavailable",
    "runtime-db-unavailable",
    "runtime-protocol-not-ready",
    "runtime-consumer-not-running",
    "missions-failed-present",
    "missions-completion-blocked",
    "nightshift-proposals-pending",
    "nightshift-budget-cap-reached",
)


def _alert_ack_redis_key(alert_id: str) -> str:
    return f"{ALERT_ACK_REDIS_PREFIX}:{alert_id}"


async def _load_alert_ack_states(redis_client: Any, alert_ids: list[str]) -> dict[str, str]:
    if redis_client is None or not alert_ids:
        return {}
    states: dict[str, str] = {}
    for alert_id in alert_ids:
        try:
            raw = await redis_client.get(_alert_ack_redis_key(alert_id))
        except Exception as exc:  # pragma: no cover - defensive, matches idempotency pattern
            LOGGER.warning("failed to read alert ack state for %s: %s", alert_id, exc)
            continue
        if raw:
            states[alert_id] = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
    return states


async def _save_alert_ack_state(redis_client: Any, alert_id: str, state: str) -> None:
    await redis_client.set(
        _alert_ack_redis_key(alert_id),
        state,
        ex=ALERT_ACK_TTL_SECONDS,
    )


# ---------------------------------------------------------------------------
# Operations snapshot helpers (moved from main.py)
# ---------------------------------------------------------------------------


def _normalize_pod_name(value: str) -> str:
    return value.strip().lower().replace(" ", "").replace("-", "").replace("_", "")


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    candidate = value
    if candidate.endswith("Z"):
        candidate = candidate[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _append_blocked_mission_alert(
    alerts: list[dict[str, Any]],
    *,
    now: str,
    blocked_completion_count: int,
    blocked_mission_ids: list[str] | None,
    blocked_since: str | None,
) -> None:
    if blocked_mission_ids is not None:
        blocked_ids = list(blocked_mission_ids)
        if not blocked_ids:
            return
        noun = "mission is" if len(blocked_ids) == 1 else "missions are"
        alerts.append(
            {
                "alert_id": "missions-completion-blocked",
                "severity": "high",
                "state": "open",
                "title": f"{len(blocked_ids)} {noun} blocked before completion",
                "source": "mission-lifecycle",
                "created_at": blocked_since or now,
                "mission_ids": blocked_ids,
                "recommendation": (
                    "Open each mission's chain trace: the MISSION_COMPLETION_BLOCKED "
                    "entry names the gate (runtime QC, spend cap, equivalence, "
                    "security) and why it refused completion."
                ),
            }
        )
    elif blocked_completion_count > 0:
        alerts.append(
            {
                "alert_id": "missions-completion-blocked",
                "severity": "high",
                "state": "open",
                "title": "Mission completion blocked by missing artifacts",
                "source": "mission-lifecycle",
                "created_at": blocked_since or now,
                "recommendation": (
                    "Review mission chain trace and ensure pod assignment or LogicNode "
                    "evidence exists before completion."
                ),
            }
        )


def _build_operational_alerts(
    *,
    redis_ready: bool,
    db_ready: bool,
    protocol_ready: bool,
    consumer_running: bool,
    state_counts: dict[str, int],
    blocked_completion_count: int,
    limit: int,
    ack_states: dict[str, str] | None = None,
    blocked_mission_ids: list[str] | None = None,
    blocked_since: str | None = None,
) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    now = datetime.now(UTC).isoformat()

    checks = (
        (not redis_ready, "runtime-redis-unavailable", "critical", "Redis unavailable", "orchestrator-runtime", "Restore Redis connectivity before accepting new mission intake load."),
        (not db_ready, "runtime-db-unavailable", "critical", "Postgres unavailable", "orchestrator-runtime", "Restore database access before mission lifecycle transitions continue."),
        (not protocol_ready, "runtime-protocol-not-ready", "high", "Protocol validator not ready", "orchestrator-runtime", "Verify protocol/topic definitions and schema loading paths."),
        (not consumer_running, "runtime-consumer-not-running", "high", "Intake consumer not running", "orchestrator-runtime", "Restart the intake consumer group and inspect runtime self-heal logs."),
    )
    for triggered, alert_id, severity, title, source, rec in checks:
        if triggered:
            alerts.append({"alert_id": alert_id, "severity": severity, "state": "open", "title": title, "source": source, "created_at": now, "recommendation": rec})

    failed_count = int(state_counts.get("FAILED", 0))
    if failed_count > 0:
        alerts.append(
            {
                "alert_id": "missions-failed-present",
                "severity": "medium",
                "state": "open",
                "title": "Failed missions present",
                "source": "mission-lifecycle",
                "created_at": now,
                "recommendation": f"Review {failed_count} failed mission(s) and replay or remediate as needed.",
            }
        )
    _append_blocked_mission_alert(
        alerts, now=now, blocked_completion_count=blocked_completion_count,
        blocked_mission_ids=blocked_mission_ids, blocked_since=blocked_since,
    )
    if ack_states:
        for alert in alerts:
            if (acked_state := ack_states.get(alert["alert_id"])):
                alert["state"] = acked_state
    return alerts[:limit]


def _build_specialist_lookup() -> tuple[dict[tuple[str, str], str], dict[str, list[str]]]:
    specialist_lookup: dict[tuple[str, str], str] = {}
    specialist_missions: dict[str, list[str]] = {}
    for agent in AGENT_REGISTRY:
        if agent.category != "specialist":
            continue
        specialist_missions[agent.agent_id] = []
        pod_key = _normalize_pod_name(agent.pod)
        for specialty in agent.specialties:
            specialist_lookup[(pod_key, normalize_language(specialty))] = agent.agent_id
    return specialist_lookup, specialist_missions


def _index_active_missions_by_pod_and_specialist(
    active_mission_ids: set[str],
    mission_by_id: dict[str, MissionRecord],
    pod_assignments: list[dict[str, Any]],
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    assignment_by_mission: dict[str, str] = {}
    active_ids_by_pod: dict[str, list[str]] = defaultdict(list)
    for assignment in pod_assignments:
        mission_id = str(assignment.get("mission_id", ""))
        pod_key = _normalize_pod_name(str(assignment.get("pod_name", "")))
        if not mission_id or not pod_key:
            continue
        assignment_by_mission[mission_id] = pod_key
        if mission_id in active_mission_ids:
            active_ids_by_pod[pod_key].append(mission_id)

    specialist_lookup, specialist_missions = _build_specialist_lookup()
    for mission_id in sorted(active_mission_ids):
        assigned_pod = assignment_by_mission.get(mission_id)
        mission = mission_by_id.get(mission_id)
        if not assigned_pod or mission is None:
            continue
        normalized_language = normalize_language(mission.requested_target_language)
        specialist_id: str | None = specialist_lookup.get((assigned_pod, normalized_language))
        if specialist_id is None and assigned_pod == "poda":
            specialist_id = "AGENT-14-PYTHON"
        if specialist_id is not None:
            specialist_missions.setdefault(specialist_id, []).append(mission_id)
    return active_ids_by_pod, specialist_missions


def _count_recent_complete_events(recent_events: list[Any]) -> int:
    count = 0
    for event in recent_events:
        if hasattr(event, "new_state"):
            new_state = getattr(event, "new_state", "")
            candidate = getattr(new_state, "value", new_state)
        elif isinstance(event, dict):
            candidate = event.get("new_state", "")
        else:
            candidate = ""
        if str(candidate).upper() == "COMPLETE":
            count += 1
    return count


def _resolve_agent_related_missions(
    agent: Any,
    pod_key: str,
    *,
    sorted_active_ids: list[str],
    sorted_verified_ids: list[str],
    sorted_complete_ids: list[str],
    active_ids_by_pod: dict[str, list[str]],
    specialist_missions: dict[str, list[str]],
    deployment_backlog: int,
) -> tuple[int, list[str]]:
    if agent.category in {"interface", "executive"}:
        return len(sorted_active_ids), sorted_active_ids
    if agent.category == "support":
        if agent.short_code == "HW":
            rel = sorted(active_ids_by_pod.get("podb", []))
            return len(rel), rel
        if agent.short_code == "TESTER":
            return len(sorted_verified_ids), sorted_verified_ids
        if agent.short_code == "DEPLOY":
            return deployment_backlog, sorted_complete_ids
        return len(sorted_active_ids), sorted_active_ids
    if agent.category in {"pod_manager", "pod_audit"}:
        rel = sorted(active_ids_by_pod.get(pod_key, []))
        return len(rel), rel
    rel = sorted(specialist_missions.get(agent.agent_id, []))
    return len(rel), rel


def _apply_live_heartbeat_overrides(
    live_record: dict[str, Any],
    generated_at: datetime,
    *,
    related_missions: list[str],
    live_health_probe: bool,
    latency_ms: Any,
    rss_bytes: Any,
) -> tuple[str, int, int, list[str], str, int | None, str, bool, Any, Any]:
    heartbeat_source = "live"
    state = str(live_record.get("state", "IDLE")).upper()
    queue_depth = max(0, int(live_record.get("queue_depth", 0)))
    workload_pct = min(100, max(0, int(live_record.get("workload_pct", 0))))
    live_missions = live_record.get("active_mission_ids", [])
    if isinstance(live_missions, list):
        related_missions = [mid for mid in (str(v) for v in live_missions) if mid][:25]
    metadata = live_record.get("metadata", {})
    if isinstance(metadata, dict):
        if metadata.get("source") == "orchestrator-autofill":
            live_health_probe, latency_ms, rss_bytes = False, None, None
        else:
            if "live_health_probe" in metadata:
                live_health_probe = bool(metadata["live_health_probe"])
            if "latency_ms" in metadata:
                latency_ms = float(metadata["latency_ms"]) if metadata["latency_ms"] is not None else None
            if "rss_bytes" in metadata:
                rss_bytes = int(metadata["rss_bytes"]) if metadata["rss_bytes"] is not None else None
    heartbeat_iso = str(live_record.get("last_heartbeat", generated_at.isoformat()))
    heartbeat_age_seconds: int | None = None
    heartbeat_dt = _parse_iso_datetime(heartbeat_iso)
    if heartbeat_dt is not None:
        heartbeat_age_seconds = max(0, int((generated_at - heartbeat_dt).total_seconds()))
        if heartbeat_age_seconds > AGENT_HEARTBEAT_STALE_SECONDS:
            heartbeat_source = "stale"
            if state not in {"ERROR", "PAUSED"}:
                state = "PAUSED"
    return (state, queue_depth, workload_pct, related_missions, heartbeat_iso, heartbeat_age_seconds, heartbeat_source, live_health_probe, latency_ms, rss_bytes)


def _build_agent_entry(
    agent: Any,
    *,
    generated_at: datetime,
    runtime: dict[str, bool],
    heartbeat_map: dict[str, dict[str, Any]],
    integration_map: dict[str, dict[str, Any]],
    sorted_active_ids: list[str],
    sorted_verified_ids: list[str],
    sorted_complete_ids: list[str],
    active_ids_by_pod: dict[str, list[str]],
    specialist_missions: dict[str, list[str]],
    deployment_backlog: int,
) -> dict[str, Any]:
    pod_key = _normalize_pod_name(agent.pod)
    live_record = heartbeat_map.get(agent.agent_id)
    persona_profile = integration_map.get(agent.agent_id, {}).get("persona_profile", {})
    queue_depth, related_missions = _resolve_agent_related_missions(
        agent, pod_key, sorted_active_ids=sorted_active_ids, sorted_verified_ids=sorted_verified_ids,
        sorted_complete_ids=sorted_complete_ids, active_ids_by_pod=active_ids_by_pod,
        specialist_missions=specialist_missions, deployment_backlog=deployment_backlog,
    )
    probe = probe_agent_health(agent)
    live_health_probe = bool(probe.get("live_health_probe", False))
    latency_ms = probe.get("latency_ms")
    rss_bytes = probe.get("rss_bytes")
    if live_record is not None:
        state, queue_depth, workload_pct, related_missions, heartbeat_iso, heartbeat_age_seconds, heartbeat_source, live_health_probe, latency_ms, rss_bytes = _apply_live_heartbeat_overrides(
            live_record, generated_at, related_missions=related_missions,
            live_health_probe=live_health_probe, latency_ms=latency_ms, rss_bytes=rss_bytes,
        )
    else:
        heartbeat_source = "heuristic"
        state = _state_for_agent(category=agent.category, short_code=agent.short_code, queue_depth=queue_depth, runtime=runtime)
        workload_pct = _workload_for_agent(category=agent.category, state=state, queue_depth=queue_depth)
        heartbeat_iso = (generated_at - timedelta(seconds=(agent.index % 9) * 3)).isoformat()
        heartbeat_age_seconds = None
    return {
        "index": agent.index, "agent_id": agent.agent_id, "short_code": agent.short_code,
        "name": agent.name, "tier": agent.tier, "pod": agent.pod, "role": agent.role,
        "category": agent.category, "specialties": list(agent.specialties), "state": state,
        "queue_depth": queue_depth, "workload_pct": workload_pct, "last_heartbeat_iso": heartbeat_iso,
        "active_mission_ids": related_missions[:25], "runtime_class": agent.runtime_class,
        "heartbeat_source": heartbeat_source, "heartbeat_age_seconds": heartbeat_age_seconds,
        "persona_profile": persona_profile if isinstance(persona_profile, dict) else {},
        "live_health_probe": live_health_probe, "latency_ms": latency_ms, "rss_bytes": rss_bytes,
    }


def _build_operations_agents_snapshot(
    *,
    generated_at: datetime,
    runtime: dict[str, bool],
    missions: list[MissionRecord],
    pod_assignments: list[dict[str, Any]],
    recent_events: list[Any],
    agent_heartbeats: list[dict[str, Any]],
) -> dict[str, Any]:
    from ..models import MissionState

    missions = [m for m in missions if not is_system_mission(m.mission_id)]
    blocked_mission_ids = {m.mission_id for m in missions if mission_is_blocked(m)}
    active_states = {MissionState.queued, MissionState.running, MissionState.verified}
    active_mission_ids = {m.mission_id for m in missions if m.state in active_states and m.mission_id not in blocked_mission_ids}
    verified_mission_ids = {m.mission_id for m in missions if m.state == MissionState.verified and m.mission_id not in blocked_mission_ids}
    complete_mission_ids = {m.mission_id for m in missions if m.state == MissionState.complete}
    mission_by_id = {m.mission_id: m for m in missions}

    active_ids_by_pod, specialist_missions = _index_active_missions_by_pod_and_specialist(
        active_mission_ids, mission_by_id, pod_assignments
    )
    pod_active_counts = {pod: len(ids) for pod, ids in active_ids_by_pod.items()}
    deployment_backlog = max(len(complete_mission_ids), _count_recent_complete_events(recent_events))
    sorted_active_ids = sorted(active_mission_ids)
    sorted_verified_ids = sorted(verified_mission_ids)
    sorted_complete_ids = sorted(complete_mission_ids)
    heartbeat_map = {str(r.get("agent_id", "")): r for r in agent_heartbeats if isinstance(r, dict) and str(r.get("agent_id", ""))}
    integration_map = {r["agent_id"]: r for r in (build_agent_integration_record(a) for a in AGENT_REGISTRY)}

    agents_payload = [
        _build_agent_entry(
            agent, generated_at=generated_at, runtime=runtime, heartbeat_map=heartbeat_map,
            integration_map=integration_map, sorted_active_ids=sorted_active_ids,
            sorted_verified_ids=sorted_verified_ids, sorted_complete_ids=sorted_complete_ids,
            active_ids_by_pod=active_ids_by_pod, specialist_missions=specialist_missions,
            deployment_backlog=deployment_backlog,
        )
        for agent in AGENT_REGISTRY
    ]
    state_counts: dict[str, int] = defaultdict(int)
    tier_counts: dict[str, int] = defaultdict(int)
    pod_counts: dict[str, int] = defaultdict(int)
    for record in agents_payload:
        state_counts[str(record["state"])] += 1
        tier_counts[str(record["tier"])] += 1
        pod_counts[str(record["pod"])] += 1

    return {
        "generated_at": generated_at.isoformat(),
        "total_agents": len(agents_payload),
        "runtime": runtime,
        "mission_backlog": {
            "active": len(active_mission_ids),
            "verified": len(verified_mission_ids),
            "blocked": len(blocked_mission_ids),
            "complete": len(complete_mission_ids),
            "assigned_active": sum(pod_active_counts.values()),
        },
        "tier_counts": dict(sorted(tier_counts.items())),
        "pod_counts": dict(sorted(pod_counts.items())),
        "state_counts": dict(sorted(state_counts.items())),
        "agents": agents_payload,
    }


async def _blocked_mission_ids(app: Any) -> list[str]:
    """Completion-blocked mission ids; [] if storage cannot answer.

    The summary and alerts feeds must keep working when this optional lookup
    fails, so a storage error degrades to "none known" instead of a 500.
    """
    try:
        return await asyncio.to_thread(
            storage.list_completion_blocked_mission_ids, app.state.settings
        )
    except Exception as exc:  # noqa: BLE001 - feed stays up; cause is logged
        LOGGER.warning("failed to list completion-blocked missions: %s", type(exc).__name__)
        return []


@router.get("/internal/operations/summary")
async def get_operations_summary(
    request: Request,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    from . import operations as _ops_facade

    _fetch_lanes = getattr(_ops_facade, "fetch_lane_activity", fetch_lane_activity)

    app = request.app
    _main._initialize_app_state(app)
    redis_ready, db_ready = await _main.ensure_runtime_ready(app)
    state_counts = await asyncio.to_thread(storage.mission_state_counts, app.state.settings)
    blocked_mission_ids = await _blocked_mission_ids(app) if db_ready else []
    pod_assignments = await asyncio.to_thread(storage.list_pod_assignments, app.state.settings, 500)

    pod_counts: dict[str, int] = {}
    for record in pod_assignments:
        pod_name = str(record.get("pod_name", "unknown"))
        pod_counts[pod_name] = pod_counts.get(pod_name, 0) + 1

    protocol_ready = bool(getattr(app.state, "protocol_ready", False))
    consumer_task = getattr(app.state, "consumer_task", None)
    consumer_running = consumer_task is not None and not consumer_task.done()

    # Optional adapter, observability, lane, and DB diagnostics probes run concurrently with bounds
    (
        (qdrant_ready, milvus_ready, neo4j_ready, object_storage_ready),
        jaeger_ready,
        lane_activity,
        db_diagnostics,
    ) = await asyncio.gather(
        _main.probe_optional_stores(app.state.settings, only_when_enabled=True),
        _main.probe_jaeger_ready(),
        _main._run_bounded_probe(
            "lane_activity",
            partial(_fetch_lanes, settings=app.state.settings),
            timeout_seconds=3.0,
            default=None,
        ),
        (
            asyncio.to_thread(storage.get_database_diagnostics, app.state.settings)
            if db_ready and hasattr(storage, "get_database_diagnostics")
            else asyncio.sleep(0, result=None)
        ),
    )

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "topology_mode": app.state.settings.topology_mode,
        "runtime": {
            "redis_ready": redis_ready,
            "db_ready": db_ready,
            "qdrant_ready": qdrant_ready,
            "milvus_ready": milvus_ready,
            "neo4j_ready": neo4j_ready,
            "object_storage_ready": object_storage_ready,
            "jaeger_ready": jaeger_ready,
            "protocol_ready": protocol_ready,
            "consumer_running": consumer_running,
            **_main._langgraph_runtime_payload(app),
        },
        "mission_state_counts": state_counts,
        "blocked_mission_ids": blocked_mission_ids,
        "knowledge_embedding_provider": str(
            getattr(app.state.settings, "knowledge_embedding_provider", "") or "none"
        ).lower(),
        "pod_assignment_counts": pod_counts,
        "active_lifecycle_tasks": len(getattr(app.state, "lifecycle_tasks", {})),
        "lane_activity": lane_activity,
        "database_diagnostics": db_diagnostics,
    }


@router.get("/internal/operations/agents")
async def get_operations_agents(
    request: Request,
    mission_limit: int = Query(default=1000, ge=50, le=5000),
    assignment_limit: int = Query(default=1000, ge=50, le=5000),
    event_limit: int = Query(default=300, ge=50, le=2000),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    app = request.app
    _main._initialize_app_state(app)
    redis_ready, db_ready = await _main.ensure_runtime_ready(app)
    protocol_ready = bool(getattr(app.state, "protocol_ready", False))
    consumer_task = getattr(app.state, "consumer_task", None)
    consumer_running = consumer_task is not None and not consumer_task.done()
    qdrant_ready, milvus_ready, neo4j_ready, object_storage_ready = (
        await _main.probe_optional_stores(app.state.settings, only_when_enabled=False)
    )

    missions: list[MissionRecord] = []
    pod_assignments: list[dict[str, Any]] = []
    recent_events: list[Any] = []
    agent_heartbeats: list[dict[str, Any]] = []
    runtime_error: str | None = None

    if db_ready:
        try:
            missions = await asyncio.to_thread(
                storage.list_missions,
                app.state.settings,
                mission_limit,
            )
            pod_assignments = await asyncio.to_thread(
                storage.list_pod_assignments,
                app.state.settings,
                assignment_limit,
            )
            recent_events = await asyncio.to_thread(
                storage.list_recent_mission_events,
                app.state.settings,
                event_limit,
            )
            agent_heartbeats = await asyncio.to_thread(
                storage.list_agent_heartbeats,
                app.state.settings,
                500,
            )
        except Exception:
            # str(exc) on a storage failure carries the driver's message, which
            # for psycopg includes the connection string -- host, port, database
            # and user. This snapshot is served to the operator console, so that
            # detail crossed a trust boundary for no operational gain: the
            # console only needs to know the data is unavailable. The full
            # exception, traceback included, goes to the service log where an
            # operator can already read it.
            db_ready = False
            runtime_error = "operations data temporarily unavailable"
            LOGGER.exception("operations agents snapshot could not read storage")

    runtime = {
        "redis_ready": redis_ready,
        "db_ready": db_ready,
        "qdrant_ready": qdrant_ready,
        "milvus_ready": milvus_ready,
        "neo4j_ready": neo4j_ready,
        "object_storage_ready": object_storage_ready,
        "protocol_ready": protocol_ready,
        "consumer_running": consumer_running,
        **_main._langgraph_runtime_payload(app),
    }
    snapshot = _build_operations_agents_snapshot(
        generated_at=datetime.now(UTC),
        runtime=runtime,
        missions=missions,
        pod_assignments=pod_assignments,
        recent_events=recent_events,
        agent_heartbeats=agent_heartbeats,
    )
    if runtime_error:
        snapshot["runtime_error"] = runtime_error
    return snapshot


@router.get("/internal/operations/agent-integrations")
async def get_operations_agent_integrations(
    request: Request,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    return build_agent_integrations_snapshot()


_OPS_EVENT_SORT_FIELDS = ("ts", "created_at", "event_type", "new_state", "to_state", "mission_id")
_OPS_EVENT_SORT_ALIASES = {"created_at": "ts", "to_state": "new_state"}
_OPS_AGENT_EVENT_SORT_FIELDS = ("created_at", "event_id", "agent_id", "event_type", "new_state")
_OPS_LOGICNODE_SORT_FIELDS = ("created_at", "mission_id", "node_id")
_OPS_POD_ASSIGNMENT_SORT_FIELDS = ("updated_at", "assigned_at", "mission_id", "pod_name")
_MAX_OPS_FETCH = 1000


def _opt_str(value: Any) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return None


def _raw_cursor(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _opt_offset(value: Any) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return max(0, value)
    return 0


def _paginate_ops_fetch_limit(
    *,
    limit: int,
    offset: int,
    cursor: str | None,
    sort_by: str | None,
    sort_dir: str | None,
    response: Any,
    has_filter: bool = False,
    default_sort_fields: tuple[str, ...] = (),
) -> int:
    start = decode_cursor(cursor).offset if cursor is not None else offset
    non_default_sort = bool(
        (sort_by and sort_by not in default_sort_fields) or sort_dir == "asc"
    )
    if has_filter or non_default_sort:
        return _MAX_OPS_FETCH
    if response is None and offset == 0 and cursor is None and not sort_by and not sort_dir:
        return limit
    return min(_MAX_OPS_FETCH, start + limit + 1)


@router.get("/internal/operations/events")
async def get_operations_events(
    request: Request,
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    event_type: str | None = Query(default=None, max_length=128),
    response: Response = None,  # type: ignore[assignment]
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    eff_offset, eff_cursor = _opt_offset(offset), _raw_cursor(cursor)
    eff_sort_by, eff_sort_dir = _opt_str(sort_by), _opt_str(sort_dir)
    event_type_f = _opt_str(event_type)
    try:
        fetch_limit = _paginate_ops_fetch_limit(
            limit=limit, offset=eff_offset, cursor=eff_cursor, sort_by=eff_sort_by,
            sort_dir=eff_sort_dir, response=response, has_filter=bool(event_type_f),
            default_sort_fields=("ts", "created_at"),
        )
        events = await asyncio.to_thread(storage.list_recent_mission_events, app.state.settings, fetch_limit)
        dumped = [event.model_dump() for event in events]
        page = apply_collection_query(
            dumped, limit=limit, offset=eff_offset, cursor=eff_cursor, sort_by=eff_sort_by,
            sort_dir=eff_sort_dir, allowed_sort_fields=_OPS_EVENT_SORT_FIELDS,
            default_sort_field="ts", field_aliases=_OPS_EVENT_SORT_ALIASES,
            filter_fn=(
                (lambda item: str(item.get("event_type") or "").upper() == event_type_f.upper())
                if event_type_f else None
            ),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if response is not None:
        attach_pagination_headers(response, request.url, page, limit=limit)
    return page.items


@router.get("/internal/operations/agent-events")
async def get_operations_agent_events(
    request: Request,
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    response: Response = None,  # type: ignore[assignment]
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    eff_offset, eff_cursor = _opt_offset(offset), _raw_cursor(cursor)
    eff_sort_by, eff_sort_dir = _opt_str(sort_by), _opt_str(sort_dir)
    try:
        fetch_limit = _paginate_ops_fetch_limit(
            limit=limit, offset=eff_offset, cursor=eff_cursor, sort_by=eff_sort_by,
            sort_dir=eff_sort_dir, response=response, default_sort_fields=("created_at",),
        )
        rows = await asyncio.to_thread(storage.list_recent_agent_events, app.state.settings, fetch_limit)
        page = apply_collection_query(
            rows, limit=limit, offset=eff_offset, cursor=eff_cursor, sort_by=eff_sort_by,
            sort_dir=eff_sort_dir, allowed_sort_fields=_OPS_AGENT_EVENT_SORT_FIELDS,
            default_sort_field="created_at",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if response is not None:
        attach_pagination_headers(response, request.url, page, limit=limit)
    return page.items


@router.get("/internal/operations/logicnodes")
async def get_operations_logicnodes(
    request: Request,
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    mission_id: str | None = Query(default=None, min_length=1),
    response: Response = None,  # type: ignore[assignment]
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    eff_offset, eff_cursor = _opt_offset(offset), _raw_cursor(cursor)
    eff_sort_by, eff_sort_dir = _opt_str(sort_by), _opt_str(sort_dir)
    mission_f = _opt_str(mission_id)
    try:
        fetch_limit = _paginate_ops_fetch_limit(
            limit=limit, offset=eff_offset, cursor=eff_cursor, sort_by=eff_sort_by,
            sort_dir=eff_sort_dir, response=response, default_sort_fields=("created_at",),
        )
        if mission_f:
            await _main._fetch_existing_mission(app, mission_f)
            rows = await asyncio.to_thread(storage.list_logicnodes, app.state.settings, mission_f, fetch_limit)
        else:
            rows = await asyncio.to_thread(storage.list_recent_logicnodes, app.state.settings, fetch_limit)
        page = apply_collection_query(
            rows, limit=limit, offset=eff_offset, cursor=eff_cursor, sort_by=eff_sort_by,
            sort_dir=eff_sort_dir, allowed_sort_fields=_OPS_LOGICNODE_SORT_FIELDS,
            default_sort_field="created_at",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if response is not None:
        attach_pagination_headers(response, request.url, page, limit=limit)
    return page.items


@router.get("/internal/operations/pod-assignments")
async def get_operations_pod_assignments(
    request: Request,
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    response: Response = None,  # type: ignore[assignment]
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    eff_offset, eff_cursor = _opt_offset(offset), _raw_cursor(cursor)
    eff_sort_by, eff_sort_dir = _opt_str(sort_by), _opt_str(sort_dir)
    try:
        fetch_limit = _paginate_ops_fetch_limit(
            limit=limit, offset=eff_offset, cursor=eff_cursor, sort_by=eff_sort_by,
            sort_dir=eff_sort_dir, response=response, default_sort_fields=("updated_at",),
        )
        rows = await asyncio.to_thread(storage.list_pod_assignments, app.state.settings, fetch_limit)
        page = apply_collection_query(
            rows, limit=limit, offset=eff_offset, cursor=eff_cursor, sort_by=eff_sort_by,
            sort_dir=eff_sort_dir, allowed_sort_fields=_OPS_POD_ASSIGNMENT_SORT_FIELDS,
            default_sort_field="updated_at",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if response is not None:
        attach_pagination_headers(response, request.url, page, limit=limit)
    return page.items


@router.get("/internal/operations/alerts")
async def get_operations_alerts(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    _main._initialize_app_state(app)
    redis_ready, db_ready = await _main.ensure_runtime_ready(app)
    state_counts = await asyncio.to_thread(storage.mission_state_counts, app.state.settings)
    recent_events = await asyncio.to_thread(
        storage.list_recent_mission_events,
        app.state.settings,
        500,
    )
    blocked_events = [
        event
        for event in recent_events
        if getattr(event, "event_type", "") == "MISSION_COMPLETION_BLOCKED"
    ]
    blocked_completion_count = len(blocked_events)
    blocked_mission_ids = await _blocked_mission_ids(app) if db_ready else []
    blocked_set = set(blocked_mission_ids)
    blocked_times = [
        event.ts
        for event in blocked_events
        if getattr(event, "mission_id", None) in blocked_set and getattr(event, "ts", None)
    ]
    blocked_since = min(blocked_times).isoformat() if blocked_times else None
    protocol_ready = bool(getattr(app.state, "protocol_ready", False))
    consumer_task = getattr(app.state, "consumer_task", None)
    consumer_running = consumer_task is not None and not consumer_task.done()
    redis_client = getattr(app.state, "redis", None) if redis_ready else None
    ack_states = await _load_alert_ack_states(redis_client, list(KNOWN_ALERT_IDS))
    alerts = _build_operational_alerts(
        redis_ready=redis_ready,
        db_ready=db_ready,
        protocol_ready=protocol_ready,
        consumer_running=consumer_running,
        state_counts=state_counts,
        blocked_completion_count=blocked_completion_count,
        limit=limit,
        ack_states=ack_states,
        blocked_mission_ids=blocked_mission_ids,
        blocked_since=blocked_since,
    )
    if db_ready and len(alerts) < limit:
        from .nightshift import append_nightshift_operational_alerts

        await append_nightshift_operational_alerts(app, alerts, ack_states=ack_states)
    return alerts[:limit]


@router.post("/internal/operations/alerts/{alert_id}/state")
async def update_operations_alert_state(
    request: Request,
    alert_id: str,
    payload: AlertStateUpdate,
    _: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Persist an operator's acknowledge/resolve action on a synthetic alert.

    These alerts have no incident-record table (see _build_operational_alerts) —
    this only silences re-alerting for this alert_id in the operations feed
    until it clears or ALERT_ACK_TTL_SECONDS elapses, whichever comes first.
    """
    import orchestrator.main as _main

    app = request.app
    _main._initialize_app_state(app)
    redis_ready, _db_ready = await _main.ensure_runtime_ready(app)
    redis_client = getattr(app.state, "redis", None)
    if not redis_ready or redis_client is None:
        raise HTTPException(status_code=503, detail="redis is not available to persist alert state")

    await _save_alert_ack_state(redis_client, alert_id, payload.state)
    return {"alert_id": alert_id, "state": payload.state}
