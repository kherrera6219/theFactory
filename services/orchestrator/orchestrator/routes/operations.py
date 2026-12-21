from __future__ import annotations

import asyncio
import logging
import os
import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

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

    if not redis_ready:
        alerts.append(
            {
                "alert_id": "runtime-redis-unavailable",
                "severity": "critical",
                "state": "open",
                "title": "Redis unavailable",
                "source": "orchestrator-runtime",
                "created_at": now,
                "recommendation": (
                    "Restore Redis connectivity before accepting new mission intake load."
                ),
            }
        )
    if not db_ready:
        alerts.append(
            {
                "alert_id": "runtime-db-unavailable",
                "severity": "critical",
                "state": "open",
                "title": "Postgres unavailable",
                "source": "orchestrator-runtime",
                "created_at": now,
                "recommendation": (
                    "Restore database access before mission lifecycle transitions continue."
                ),
            }
        )
    if not protocol_ready:
        alerts.append(
            {
                "alert_id": "runtime-protocol-not-ready",
                "severity": "high",
                "state": "open",
                "title": "Protocol validator not ready",
                "source": "orchestrator-runtime",
                "created_at": now,
                "recommendation": "Verify protocol/topic definitions and schema loading paths.",
            }
        )
    if not consumer_running:
        alerts.append(
            {
                "alert_id": "runtime-consumer-not-running",
                "severity": "high",
                "state": "open",
                "title": "Intake consumer not running",
                "source": "orchestrator-runtime",
                "created_at": now,
                "recommendation": (
                    "Restart the intake consumer group and inspect runtime self-heal logs."
                ),
            }
        )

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
                "recommendation": (
                    f"Review {failed_count} failed mission(s) and replay or remediate as needed."
                ),
            }
        )
    if blocked_mission_ids is not None:
        # Current state, not a count of past events: the alert names the
        # missions still parked by a completion gate and clears once they move.
        blocked_ids = list(blocked_mission_ids)
        if blocked_ids:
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

    if ack_states:
        for alert in alerts:
            acked_state = ack_states.get(alert["alert_id"])
            if acked_state:
                alert["state"] = acked_state

    return alerts[:limit]


def _build_operations_agents_snapshot(
    *,
    generated_at: datetime,
    runtime: dict[str, bool],
    missions: list[MissionRecord],
    pod_assignments: list[dict[str, Any]],
    recent_events: list[Any],
    agent_heartbeats: list[dict[str, Any]],
) -> dict[str, Any]:
    from ..models import MissionState  # local import avoids re-declaring at module level

    # Internal Knowledge Lake rows are not work, and a completion-blocked
    # mission is parked waiting for an operator, not being worked on.
    missions = [mission for mission in missions if not is_system_mission(mission.mission_id)]
    blocked_mission_ids = {
        mission.mission_id for mission in missions if mission_is_blocked(mission)
    }
    active_states = {MissionState.queued, MissionState.running, MissionState.verified}
    active_missions = [
        mission
        for mission in missions
        if mission.state in active_states and mission.mission_id not in blocked_mission_ids
    ]
    active_mission_ids = {mission.mission_id for mission in active_missions}
    verified_mission_ids = {
        mission.mission_id
        for mission in missions
        if mission.state == MissionState.verified and mission.mission_id not in blocked_mission_ids
    }
    complete_mission_ids = {
        mission.mission_id for mission in missions if mission.state == MissionState.complete
    }
    mission_by_id = {mission.mission_id: mission for mission in missions}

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

    specialist_lookup: dict[tuple[str, str], str] = {}
    specialist_missions: dict[str, list[str]] = {}
    for agent in AGENT_REGISTRY:
        if agent.category != "specialist":
            continue
        specialist_missions[agent.agent_id] = []
        pod_key = _normalize_pod_name(agent.pod)
        for specialty in agent.specialties:
            specialist_lookup[(pod_key, normalize_language(specialty))] = agent.agent_id

    for mission_id in sorted(active_mission_ids):
        pod_key = assignment_by_mission.get(mission_id)
        if not pod_key:
            continue
        mission = mission_by_id.get(mission_id)
        if mission is None:
            continue
        normalized_language = normalize_language(mission.requested_target_language)
        specialist_id = specialist_lookup.get((pod_key, normalized_language))
        if specialist_id is None and pod_key == "poda":
            specialist_id = "AGENT-14-PYTHON"
        if specialist_id is not None:
            specialist_missions.setdefault(specialist_id, []).append(mission_id)

    pod_active_counts = {pod: len(ids) for pod, ids in active_ids_by_pod.items()}
    recent_complete_events = 0
    for event in recent_events:
        if hasattr(event, "new_state"):
            new_state = getattr(event, "new_state", "")
            candidate = getattr(new_state, "value", new_state)
        elif isinstance(event, dict):
            candidate = event.get("new_state", "")
        else:
            candidate = ""
        if str(candidate).upper() == "COMPLETE":
            recent_complete_events += 1
    deployment_backlog = max(len(complete_mission_ids), recent_complete_events)

    sorted_active_ids = sorted(active_mission_ids)
    sorted_verified_ids = sorted(verified_mission_ids)
    sorted_complete_ids = sorted(complete_mission_ids)
    heartbeat_map = {
        str(record.get("agent_id", "")): record
        for record in agent_heartbeats
        if isinstance(record, dict) and str(record.get("agent_id", ""))
    }
    integration_map = {
        record["agent_id"]: record
        for record in (build_agent_integration_record(agent) for agent in AGENT_REGISTRY)
    }

    agents_payload: list[dict[str, Any]] = []
    for agent in AGENT_REGISTRY:
        pod_key = _normalize_pod_name(agent.pod)
        live_record = heartbeat_map.get(agent.agent_id)
        integration_record = integration_map.get(agent.agent_id, {})
        persona_profile = integration_record.get("persona_profile", {})
        heartbeat_age_seconds: int | None = None
        heartbeat_source = "heuristic"

        if agent.category in {"interface", "executive"}:
            queue_depth = len(active_mission_ids)
            related_missions = sorted_active_ids
        elif agent.category == "support":
            if agent.short_code == "HW":
                related_missions = sorted(active_ids_by_pod.get("podb", []))
                queue_depth = len(related_missions)
            elif agent.short_code == "TESTER":
                related_missions = sorted_verified_ids
                queue_depth = len(related_missions)
            elif agent.short_code == "DEPLOY":
                related_missions = sorted_complete_ids
                queue_depth = deployment_backlog
            else:
                related_missions = sorted_active_ids
                queue_depth = len(related_missions)
        elif agent.category in {"pod_manager", "pod_audit"}:
            related_missions = sorted(active_ids_by_pod.get(pod_key, []))
            queue_depth = len(related_missions)
        else:
            related_missions = sorted(specialist_missions.get(agent.agent_id, []))
            queue_depth = len(related_missions)

        probe = probe_agent_health(agent)
        live_health_probe = bool(probe.get("live_health_probe", False))
        latency_ms = probe.get("latency_ms")
        rss_bytes = probe.get("rss_bytes")

        if live_record is not None:
            heartbeat_source = "live"
            state = str(live_record.get("state", "IDLE")).upper()
            queue_depth = max(0, int(live_record.get("queue_depth", 0)))
            workload_pct = min(100, max(0, int(live_record.get("workload_pct", 0))))
            live_missions = live_record.get("active_mission_ids", [])
            if isinstance(live_missions, list):
                related_missions = [
                    mission_id
                    for mission_id in (str(value) for value in live_missions)
                    if mission_id
                ][:25]
            metadata = live_record.get("metadata", {})
            if isinstance(metadata, dict):
                if metadata.get("source") == "orchestrator-autofill":
                    live_health_probe = False
                    latency_ms = None
                    rss_bytes = None
                else:
                    if "live_health_probe" in metadata:
                        live_health_probe = bool(metadata["live_health_probe"])
                    if "latency_ms" in metadata:
                        raw_latency = metadata["latency_ms"]
                        latency_ms = float(raw_latency) if raw_latency is not None else None
                    if "rss_bytes" in metadata:
                        raw_rss = metadata["rss_bytes"]
                        rss_bytes = int(raw_rss) if raw_rss is not None else None
            heartbeat_iso = str(live_record.get("last_heartbeat", generated_at.isoformat()))
            heartbeat_dt = _parse_iso_datetime(heartbeat_iso)
            if heartbeat_dt is not None:
                heartbeat_age_seconds = max(0, int((generated_at - heartbeat_dt).total_seconds()))
                if heartbeat_age_seconds > AGENT_HEARTBEAT_STALE_SECONDS:
                    heartbeat_source = "stale"
                    if state not in {"ERROR", "PAUSED"}:
                        state = "PAUSED"
        else:
            state = _state_for_agent(
                category=agent.category,
                short_code=agent.short_code,
                queue_depth=queue_depth,
                runtime=runtime,
            )
            workload_pct = _workload_for_agent(
                category=agent.category,
                state=state,
                queue_depth=queue_depth,
            )
            heartbeat_iso = (generated_at - timedelta(seconds=(agent.index % 9) * 3)).isoformat()
            heartbeat_age_seconds = None

        agents_payload.append(
            {
                "index": agent.index,
                "agent_id": agent.agent_id,
                "short_code": agent.short_code,
                "name": agent.name,
                "tier": agent.tier,
                "pod": agent.pod,
                "role": agent.role,
                "category": agent.category,
                "specialties": list(agent.specialties),
                "state": state,
                "queue_depth": queue_depth,
                "workload_pct": workload_pct,
                "last_heartbeat_iso": heartbeat_iso,
                "active_mission_ids": related_missions[:25],
                "runtime_class": agent.runtime_class,
                "heartbeat_source": heartbeat_source,
                "heartbeat_age_seconds": heartbeat_age_seconds,
                "persona_profile": persona_profile if isinstance(persona_profile, dict) else {},
                "live_health_probe": live_health_probe,
                "latency_ms": latency_ms,
                "rss_bytes": rss_bytes,
            }
        )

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
            partial(fetch_lane_activity, settings=app.state.settings),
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


@router.get("/internal/operations/events")
async def get_operations_events(
    request: Request,
    limit: int = Query(default=200, ge=1, le=1000),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    events = await asyncio.to_thread(storage.list_recent_mission_events, app.state.settings, limit)
    return [event.model_dump() for event in events]


@router.get("/internal/operations/agent-events")
async def get_operations_agent_events(
    request: Request,
    limit: int = Query(default=200, ge=1, le=1000),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    return await asyncio.to_thread(storage.list_recent_agent_events, app.state.settings, limit)


@router.get("/internal/operations/logicnodes")
async def get_operations_logicnodes(
    request: Request,
    limit: int = Query(default=200, ge=1, le=1000),
    mission_id: str | None = Query(default=None, min_length=1),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    if mission_id:
        await _main._fetch_existing_mission(app, mission_id)
        return await asyncio.to_thread(
            storage.list_logicnodes,
            app.state.settings,
            mission_id,
            limit,
        )
    return await asyncio.to_thread(storage.list_recent_logicnodes, app.state.settings, limit)


@router.get("/internal/operations/pod-assignments")
async def get_operations_pod_assignments(
    request: Request,
    limit: int = Query(default=200, ge=1, le=1000),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    return await asyncio.to_thread(storage.list_pod_assignments, app.state.settings, limit)


@router.get("/internal/operations/projects")
async def get_operations_projects(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    return await asyncio.to_thread(storage.summarize_projects, app.state.settings, limit)


@router.get("/internal/operations/projects/{project_id}/audit-events")
async def get_project_audit_events(
    request: Request,
    project_id: str,
    limit: int = Query(default=200, ge=1, le=1000),
    mission_id: str | None = Query(default=None, min_length=1),
    agent_id: str | None = Query(default=None, min_length=1),
    tool_name: str | None = Query(default=None, min_length=1),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    return await asyncio.to_thread(
        storage.list_project_agent_action_events,
        app.state.settings,
        project_id,
        limit,
        mission_id=mission_id,
        agent_id=agent_id,
        tool_name=tool_name,
    )


class ProjectDecisionCreate(BaseModel):
    decision_key: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1, max_length=300)
    value: str = Field(min_length=1, max_length=2000)
    rationale: str | None = Field(default=None, max_length=2000)
    source: str = Field(default="owner", max_length=64)
    owner: str = Field(default="operator", max_length=160)
    effective_revision: str | None = Field(default=None, max_length=160)
    status: str = Field(default="approved", max_length=64)
    supersede_active: bool = False


class ProjectDecisionPatch(BaseModel):
    status: str = Field(min_length=1, max_length=64)
    value: str | None = Field(default=None, max_length=2000)
    title: str | None = Field(default=None, max_length=300)
    rationale: str | None = Field(default=None, max_length=2000)
    effective_revision: str | None = Field(default=None, max_length=160)


class ProjectVersionRestoreRequest(BaseModel):
    new_workspace_id: str | None = Field(default=None, max_length=120)
    tested_recovery_migrations: list[str] = Field(default_factory=list)


_SAFE_ROUTE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _validate_route_id(raw: str, label: str) -> str:
    cleaned = str(raw or "").strip()
    if not _SAFE_ROUTE_ID_RE.fullmatch(cleaned) or ".." in cleaned:
        raise HTTPException(status_code=400, detail=f"invalid {label}")
    return cleaned


@router.get("/internal/operations/projects/{project_id}/decisions")
async def get_project_decisions(
    request: Request,
    project_id: str,
    include_suggested: bool = Query(default=True),
    include_superseded: bool = Query(default=False),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    safe_pid = _validate_route_id(project_id, "project_id")
    app = request.app
    await _main._ensure_db_ready(app)
    active = await asyncio.to_thread(
        storage.list_project_decisions,
        app.state.settings,
        safe_pid,
        include_superseded=include_superseded,
    )
    suggested = (
        await asyncio.to_thread(
            storage.list_project_decisions,
            app.state.settings,
            safe_pid,
            status="suggested",
        )
        if include_suggested
        else []
    )
    return {
        "project_id": safe_pid,
        "active_decisions": active,
        "pending_suggestions": suggested,
    }


@router.post("/internal/operations/projects/{project_id}/decisions")
async def create_project_decision(
    request: Request,
    project_id: str,
    payload: ProjectDecisionCreate,
    _: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    safe_pid = _validate_route_id(project_id, "project_id")
    app = request.app
    await _main._ensure_db_ready(app)
    return await asyncio.to_thread(
        storage.upsert_project_decision,
        app.state.settings,
        project_id=safe_pid,
        decision_key=payload.decision_key,
        title=payload.title,
        value=payload.value,
        rationale=payload.rationale,
        source=payload.source,
        owner=payload.owner,
        effective_revision=payload.effective_revision,
        status=payload.status,
        supersede_active=payload.supersede_active,
    )


@router.patch("/internal/operations/projects/{project_id}/decisions/{decision_id}")
async def patch_project_decision(
    request: Request,
    project_id: str,
    decision_id: str,
    payload: ProjectDecisionPatch,
    _: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    safe_pid = _validate_route_id(project_id, "project_id")
    safe_did = _validate_route_id(decision_id, "decision_id")
    app = request.app
    await _main._ensure_db_ready(app)
    try:
        updated = await asyncio.to_thread(
            storage.update_project_decision_status,
            app.state.settings,
            safe_pid,
            safe_did,
            status=payload.status,
            value=payload.value,
            title=payload.title,
            rationale=payload.rationale,
            effective_revision=payload.effective_revision,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="decision not found")
    return updated


@router.get("/internal/operations/projects/{project_id}/decisions/export")
async def export_project_decisions_endpoint(
    request: Request,
    project_id: str,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    safe_pid = _validate_route_id(project_id, "project_id")
    app = request.app
    await _main._ensure_db_ready(app)
    return await asyncio.to_thread(storage.export_project_decisions, app.state.settings, safe_pid)


@router.get("/internal/operations/projects/{project_id}/versions")
async def get_project_versions(
    request: Request,
    project_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    safe_pid = _validate_route_id(project_id, "project_id")
    app = request.app
    await _main._ensure_db_ready(app)
    return await asyncio.to_thread(storage.list_accepted_versions, app.state.settings, safe_pid, limit=limit)


@router.post("/internal/operations/projects/{project_id}/versions/{version_id}/restore")
async def restore_project_version(
    request: Request,
    project_id: str,
    version_id: str,
    payload: ProjectVersionRestoreRequest,
    _: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    from ..workspace import MissionWorkspace, WorkspaceError, build_version_restore_plan

    safe_pid = _validate_route_id(project_id, "project_id")
    safe_vid = _validate_route_id(version_id, "version_id")
    app = request.app
    await _main._ensure_db_ready(app)
    ver = await asyncio.to_thread(storage.get_accepted_version, app.state.settings, safe_pid, safe_vid)
    if ver is None:
        raise HTTPException(status_code=404, detail="accepted version not found")

    restored_workspace: dict[str, Any] | None = None
    ws_id = str(ver.get("workspace_id") or "").strip()
    git_commit = str(ver.get("git_commit") or "").strip()
    if ws_id and git_commit:
        try:
            source_ws = await asyncio.to_thread(MissionWorkspace.open, ws_id, settings=app.state.settings)
            new_ws = await asyncio.to_thread(
                MissionWorkspace.restore_version_to_new_workspace,
                source_ws,
                target_commit=git_commit,
                new_workspace_id=payload.new_workspace_id,
                settings=app.state.settings,
            )
            restored_workspace = {
                "workspace_id": new_ws.workspace_id,
                "base_commit": new_ws.base_commit,
            }
        except WorkspaceError as exc:
            LOGGER.warning(
                "workspace restore failed for project=%s version=%s: %s",
                safe_pid,
                safe_vid,
                exc,
            )
            restored_workspace = {"error": "Workspace restore failed"}

    plans = build_version_restore_plan(
        version_record=ver,
        migration_files=(ver.get("data_plan") or {}).get("migration_files"),
        tested_recovery_migrations=payload.tested_recovery_migrations or None,
        external_effects=(ver.get("external_effects") or {}).get("effects"),
    )
    return {
        "project_id": safe_pid,
        "version_id": safe_vid,
        "preserves_current_pointer": True,
        "restored_workspace": restored_workspace,
        **plans,
    }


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
    return _build_operational_alerts(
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
    redis_ready, _ = await _main.ensure_runtime_ready(app)
    redis_client = getattr(app.state, "redis", None)
    if not redis_ready or redis_client is None:
        raise HTTPException(status_code=503, detail="redis is not available to persist alert state")

    await _save_alert_ack_state(redis_client, alert_id, payload.state)
    return {"alert_id": alert_id, "state": payload.state}


@router.post("/v1/maintenance/prune-audit")
async def prune_audit(
    request: Request,
    retention_days: int | None = Query(default=None, ge=1, le=3650),
    _: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Delete audit rows older than the retention window.

    Invokes the SECURITY DEFINER ``prune_audit_tables()`` SQL function so it keeps
    working after DELETE is revoked from the application role (immutable audit).
    ``retention_days`` overrides the configured AUDIT_RETENTION_DAYS for this run.
    """
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    effective_days = retention_days or app.state.settings.audit_retention_days
    results = await asyncio.to_thread(
        storage.prune_audit_tables,
        app.state.settings,
        effective_days,
    )
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "retention_days": effective_days,
        "total_rows_deleted": sum(int(item["rows_deleted"]) for item in results),
        "tables": results,
    }
