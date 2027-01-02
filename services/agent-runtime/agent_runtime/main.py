from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import re
import sys
import time
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import redis.asyncio as redis
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from redis.exceptions import ResponseError
from redis.exceptions import TimeoutError as RedisTimeoutError

from shared_runtime.http_errors import install_standard_error_handlers
from shared_runtime.logging_config import configure_logging
from shared_runtime.paths import resolve_protocol_path, resolve_schema_path
from shared_runtime.payload_summary import summarize_mapping, summarize_value
from shared_runtime.protocol import (
    ProtocolValidationError,
    load_event_schema,
    load_topics,
    parse_date_time,
    validate_envelope,
)
from shared_runtime.redis_stream_consumer import (
    compute_backoff_with_jitter,
    ensure_consumer_group,
    extract_stream_trace_carrier,
    get_entry_delivery_count,
    handle_stream_response_error,
    iter_stream_entries,
    read_stream_batch_once,
    reclaim_stale_entries,
)
from shared_runtime.structured_logging import (
    agent_log_context,
    configure_structured_logging,
    install_mission_log_context_middleware,
    mission_log_context,
)
from shared_runtime.tracing import inject_trace_headers, start_linked_span

from .resilience import CircuitBreaker as _CircuitBreaker
from .tracing import configure_tracing

try:
    from orchestrator.agent_base import make_agent
    from orchestrator.agent_registry import normalize_language
except ModuleNotFoundError:
    ORCHESTRATOR_SERVICE_ROOT = Path(__file__).resolve().parents[3] / "services" / "orchestrator"
    if ORCHESTRATOR_SERVICE_ROOT.exists():
        sys.path.insert(0, str(ORCHESTRATOR_SERVICE_ROOT))
    from orchestrator.agent_base import make_agent
    from orchestrator.agent_registry import normalize_language

configure_logging("agent-runtime")
if os.getenv("STRUCTURED_JSON_LOGS", "").strip().lower() in {"1", "true", "yes", "on"}:
    configure_structured_logging("agent-runtime")
LOGGER = logging.getLogger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
STATE_STREAM = os.getenv("STATE_STREAM", "missions.state")
CONSUMER_GROUP = os.getenv("AGENT_RUNTIME_GROUP", "agent-runtime")
CONSUMER_NAME = os.getenv("AGENT_RUNTIME_NAME", f"agent-runtime-{uuid.uuid4()}")
ORCHESTRATOR_URL = os.getenv("ORCHESTRATOR_URL", "http://orchestrator:8001")
SERVICE_API_KEY = os.getenv("SERVICE_API_KEY", "")
if not SERVICE_API_KEY:
    raise RuntimeError(
        "SERVICE_API_KEY must be set — no default credential is allowed for "
        "agent-runtime's calls to the orchestrator's internal API."
    )
REQUEST_TIMEOUT_SECONDS = float(os.getenv("ORCHESTRATOR_TIMEOUT_SECONDS", "5.0"))
REQUEST_MAX_RETRIES = int(os.getenv("ORCHESTRATOR_MAX_RETRIES", "3"))
MAX_STREAM_LEN = int(os.getenv("MAX_STREAM_LEN", "20000"))
AGENT_RUNTIME_DLQ_STREAM = os.getenv("AGENT_RUNTIME_DLQ_STREAM", "factory:dlq:agent-runtime")
AGENT_RUNTIME_MAX_DELIVERIES = max(1, int(os.getenv("AGENT_RUNTIME_MAX_DELIVERIES", "5")))
WORKER_AGENT_ID = os.getenv("WORKER_AGENT_ID", "").strip().upper()
HEARTBEAT_INTERVAL_SECONDS = max(
    5.0,
    float(os.getenv("AGENT_HEARTBEAT_INTERVAL_SECONDS", "15.0")),
)
PAYLOAD_REF_PATTERN = re.compile(r"^registry://")
_REAL_ASYNC_CLIENT = httpx.AsyncClient

EVENT_SCHEMA_PATH = resolve_schema_path("event.envelope.schema.json", anchor_file=Path(__file__))
TOPICS_PATH = resolve_protocol_path("topics.yaml", anchor_file=Path(__file__))

TASKS_PROCESSED = Counter(
    "agent_runtime_tasks_processed_total",
    "Total mission events processed by dedicated agent runtime",
    ("agent_id",),
)
TASKS_FAILED = Counter(
    "agent_runtime_tasks_failed_total",
    "Total mission events failed by dedicated agent runtime",
    ("agent_id",),
)
TASK_LATENCY_SECONDS = Histogram(
    "agent_runtime_task_latency_seconds",
    "Mission event processing latency for dedicated agent runtime",
    ("agent_id",),
)
AGENT_EXECUTION_LATENCY = Histogram(
    "agent_runtime_execution_latency_seconds",
    "Agent execution latency for dedicated agent runtime",
    ("agent_id", "category"),
)
AGENT_HEARTBEAT_ATTEMPTS = Counter(
    "agent_runtime_heartbeat_attempts_total",
    "Total heartbeat attempts emitted by dedicated agent runtime",
    ("agent_id", "status"),
)
AGENT_CIRCUIT_OPEN = Counter(
    "agent_runtime_circuit_open_total",
    "Total circuit breaker trips for dedicated agent runtime",
    ("agent_id",),
)


_CIRCUIT: _CircuitBreaker = _CircuitBreaker(
    worker_agent_id_fn=lambda: WORKER_AGENT_ID,
    circuit_counter=AGENT_CIRCUIT_OPEN,
)


def _worker_agent():
    if not WORKER_AGENT_ID:
        raise RuntimeError("WORKER_AGENT_ID is required for agent-runtime")
    return make_agent(WORKER_AGENT_ID)


def _parse_date_time(value: str) -> datetime:
    return parse_date_time(value)


def _load_event_schema() -> dict[str, Any]:
    return load_event_schema(EVENT_SCHEMA_PATH)


def _load_topics() -> set[str]:
    return load_topics(TOPICS_PATH)


def _validate_envelope(envelope: dict[str, Any]) -> None:
    validate_envelope(
        envelope,
        schema=_load_event_schema(),
        topics=_load_topics(),
        payload_ref_pattern=PAYLOAD_REF_PATTERN,
    )


async def _emit_audit_event(
    *,
    mission_id: str | None,
    event_type: str,
    status: str = "SUCCESS",
    object_type: str | None = None,
    object_id: str | None = None,
    tool_name: str | None = None,
    started_at: str | None = None,
    ended_at: str | None = None,
    payload_summary: dict[str, Any] | None = None,
) -> None:
    if not mission_id:
        return
    try:
        response = await _request(
            "POST",
            "/internal/audit-events",
            json_body={
                "mission_id": mission_id,
                "agent_id": WORKER_AGENT_ID or "AGENT-RUNTIME",
                "service_name": "agent-runtime",
                "event_type": event_type,
                "status": status,
                "object_type": object_type,
                "object_id": object_id,
                "tool_name": tool_name,
                "started_at": started_at or datetime.now(UTC).isoformat(),
                "ended_at": ended_at or datetime.now(UTC).isoformat(),
                "payload_summary": _summarize_mapping(payload_summary),
            },
            emit_audit=False,
        )
        if response.status_code >= 400:
            LOGGER.warning(
                "agent-runtime failed to persist audit event %s for mission %s: %s",
                event_type,
                mission_id,
                response.status_code,
            )
    except Exception as exc:
        LOGGER.warning(
            "agent-runtime failed to emit audit event %s for mission %s: %s",
            event_type,
            mission_id,
            exc,
        )


@asynccontextmanager
async def _acquire_http_client():
    pooled = getattr(getattr(app, "state", None), "http_client", None)
    if (
        httpx.AsyncClient is _REAL_ASYNC_CLIENT
        and pooled is not None
        and not getattr(pooled, "is_closed", False)
    ):
        yield pooled
        return
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
        yield client


async def _send_with_retries(
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None,
    params: dict[str, Any] | None,
    headers: dict[str, str],
) -> tuple[httpx.Response | None, Exception | None]:
    last_response: httpx.Response | None = None
    last_error: Exception | None = None
    probe_resolved = False
    try:
        async with _acquire_http_client() as client:
            for attempt in range(1, REQUEST_MAX_RETRIES + 1):
                try:
                    response = await client.request(
                        method,
                        f"{ORCHESTRATOR_URL}{path}",
                        json=json_body,
                        params=params,
                        headers=headers,
                    )
                    last_response = response
                    if response.status_code < 500 and response.status_code != 429:
                        _CIRCUIT.record_success()
                        probe_resolved = True
                        break
                    _CIRCUIT.record_failure()
                    probe_resolved = True
                except httpx.HTTPError as exc:
                    last_error = exc
                    _CIRCUIT.record_failure()
                    probe_resolved = True
                if attempt < REQUEST_MAX_RETRIES:
                    await asyncio.sleep(compute_backoff_with_jitter(attempt, base=0.5, cap=30.0))
    finally:
        if not probe_resolved:
            _CIRCUIT.release_half_open_probe()
    return last_response, last_error


async def _request(
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    emit_audit: bool = True,
) -> httpx.Response:
    """Make an HTTP request to the orchestrator, honouring the circuit breaker."""
    if not path.startswith("/"):
        raise ValueError("request path must start with '/'")
    if _CIRCUIT.is_open():
        raise RuntimeError(
            f"circuit breaker OPEN — orchestrator unreachable; retry after "
            f"{_CircuitBreaker.RECOVERY_SECONDS}s"
        )
    started_at = datetime.now(UTC).isoformat()
    request_id = f"agent-runtime-{uuid.uuid4()}"
    headers = inject_trace_headers(
        {
            "x-api-key": SERVICE_API_KEY,
            "x-request-id": request_id,
            "x-agent-id": WORKER_AGENT_ID,
        }
    )
    last_response, last_error = await _send_with_retries(
        method, path, json_body=json_body, params=params, headers=headers
    )
    if last_response is not None:
        if emit_audit and path != "/internal/audit-events":
            await _emit_audit_event(
                mission_id=_mission_id_for_request(path, json_body=json_body, params=params),
                event_type="TOOL_HTTP_REQUEST",
                status="SUCCESS" if last_response.status_code < 400 else "ERROR",
                object_type="http_request",
                object_id=path,
                tool_name="orchestrator_api",
                started_at=started_at,
                ended_at=datetime.now(UTC).isoformat(),
                payload_summary={
                    "method": method,
                    "path": path,
                    "status_code": last_response.status_code,
                },
            )
        return last_response
    if last_error is not None:
        raise last_error
    raise RuntimeError("request failed without response")


async def _fetch_mission_snapshot(mission_id: str) -> dict[str, Any] | None:
    response = await _request("GET", f"/missions/{mission_id}")
    if response.status_code >= 400:
        return None
    payload = response.json()
    return payload if isinstance(payload, dict) else None


async def _fetch_pod_assignment(mission_id: str) -> dict[str, Any] | None:
    response = await _request("GET", f"/internal/missions/{mission_id}/pod-assignment")
    if response.status_code >= 400:
        return None
    payload = response.json()
    return payload if isinstance(payload, dict) else None


async def _fetch_logicnodes(mission_id: str) -> list[dict[str, Any]]:
    response = await _request(
        "GET",
        "/internal/operations/logicnodes",
        params={"mission_id": mission_id, "limit": 400},
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"failed to fetch logicnodes for mission {mission_id}: HTTP {response.status_code}"
        )
    payload = response.json()
    if not isinstance(payload, list):
        raise RuntimeError(f"unexpected logicnodes payload for mission {mission_id}")
    return [item for item in payload if isinstance(item, dict)]


def _safe_to_dict(candidate: Any) -> dict[str, Any]:
    if hasattr(candidate, "to_dict") and callable(candidate.to_dict):
        payload = candidate.to_dict()
        if isinstance(payload, dict):
            return payload
    return {}


_summarize_value = summarize_value
_summarize_mapping = summarize_mapping


def _mission_id_for_request(
    path: str,
    *,
    json_body: dict[str, Any] | None,
    params: dict[str, Any] | None,
) -> str | None:
    if isinstance(json_body, dict):
        mission_id = str(json_body.get("mission_id", "")).strip()
        if mission_id:
            return mission_id
    if isinstance(params, dict):
        mission_id = str(params.get("mission_id", "")).strip()
        if mission_id:
            return mission_id
    match = re.search(r"/missions/([^/]+)", path)
    if match:
        return str(match.group(1)).strip()
    return None


def _event_types_for_agent(agent: Any) -> set[str]:
    if agent.category == "interface":
        return {"MISSION_QUEUED"}
    if agent.category == "executive":
        return {"MISSION_PM_INTAKE"}
    if agent.category == "pod_audit":
        return {"MISSION_VERIFIED", "MISSION_FAILED"}
    short_code = agent.definition.short_code
    if short_code == "TESTER":
        return {"MISSION_VERIFIED", "MISSION_FAILED"}
    if short_code == "DEPLOY":
        return {"MISSION_COMPLETE"}
    return {"MISSION_RUNNING"}


def _agent_supports_language(agent: Any, target_language: str) -> bool:
    if agent.definition.short_code != "HW":
        return True
    return normalize_language(target_language) in {"c", "cpp", "rust", "zig"}


def _pod_name_matches(agent: Any, pod_assignment: dict[str, Any] | None) -> bool:
    if agent.category != "pod_audit":
        return True
    if not isinstance(pod_assignment, dict):
        return False
    pod_name = str(pod_assignment.get("pod_name", "")).strip().lower()
    expected = str(agent.pod).strip().lower().replace(" ", "")
    return pod_name == expected


def _run_agent_pipeline(agent: Any, *, mission_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    result = agent.execute(mission_id, payload)
    validation = agent.validate(mission_id, getattr(result, "artifacts", []))
    report = agent.report(mission_id, result, validation)
    AGENT_EXECUTION_LATENCY.labels(agent_id=agent.agent_id, category=agent.category).observe(
        time.perf_counter() - started
    )
    return {
        "result": result,
        "validation": validation,
        "report": report,
    }


async def _post_agent_heartbeat(
    *,
    state: str,
    mission_id: str | None,
    metadata: dict[str, Any],
) -> bool:
    response = await _request(
        "POST",
        "/internal/agents/heartbeat",
        json_body={
            "agent_id": WORKER_AGENT_ID,
            "state": state,
            "queue_depth": 1 if mission_id else 0,
            "workload_pct": 44 if mission_id else 8,
            "active_mission_ids": [mission_id] if mission_id else [],
            "metadata": {
                "producer": f"agent-runtime-{WORKER_AGENT_ID}",
                **metadata,
            },
        },
    )
    status = "success" if response.status_code < 400 else "error"
    AGENT_HEARTBEAT_ATTEMPTS.labels(agent_id=WORKER_AGENT_ID, status=status).inc()
    return response.status_code < 400


async def _persist_pipeline_output(
    *,
    agent: Any,
    mission_id: str,
    pipeline: dict[str, Any],
) -> None:
    report = _safe_to_dict(pipeline["report"])
    validation = _safe_to_dict(pipeline["validation"])
    result = _safe_to_dict(pipeline["result"])
    if agent.category == "pod_audit" or agent.definition.short_code == "TESTER":
        await _request(
            "POST",
            "/internal/audit-reports",
            json_body={
                "mission_id": mission_id,
                "audit_id": f"{agent.agent_id}.{mission_id}",
                "status": report.get("verdict", "PASS"),
                "report": {
                    "summary": report.get("summary", f"{agent.agent_id} completed audit."),
                    "agent_id": agent.agent_id,
                    "validation": validation,
                    "result": result,
                    "report": report,
                },
            },
        )
        await _emit_audit_event(
            mission_id=mission_id,
            event_type="AGENT_REPORT_PERSISTED",
            object_type="audit_report",
            object_id=f"{agent.agent_id}.{mission_id}",
            payload_summary={"agent_id": agent.agent_id, "category": agent.category},
        )
        return

    await _request(
        "POST",
        "/internal/knowledge",
        json_body={
            "mission_id": mission_id,
            "knowledge_id": f"{agent.agent_id}.{mission_id}",
            "content": {
                "summary": report.get("summary", f"{agent.agent_id} processed mission."),
                "metadata": {
                    "agent_id": agent.agent_id,
                    "agent_category": agent.category,
                    "validation": validation,
                    "result": result,
                    "report": report,
                },
            },
        },
    )
    await _emit_audit_event(
        mission_id=mission_id,
        event_type="AGENT_REPORT_PERSISTED",
        object_type="knowledge",
        object_id=f"{agent.agent_id}.{mission_id}",
        payload_summary={"agent_id": agent.agent_id, "category": agent.category},
    )


async def _process_event(payload: dict[str, Any]) -> bool:
    mission_id = str(payload.get("mission_id", "")).strip()
    if not mission_id:
        return False

    agent = _worker_agent()
    event_type = str(payload.get("event_type", "")).strip().upper()
    if event_type not in _event_types_for_agent(agent):
        return False

    mission = await _fetch_mission_snapshot(mission_id)
    if mission is None:
        return False
    target_language = str(mission.get("requested_target_language") or "").strip().lower()
    if not _agent_supports_language(agent, target_language):
        return False

    pod_assignment = await _fetch_pod_assignment(mission_id)
    if not _pod_name_matches(agent, pod_assignment):
        return False

    logicnodes = await _fetch_logicnodes(mission_id) if agent.category == "pod_audit" else []
    await _post_agent_heartbeat(
        state="RUNNING",
        mission_id=mission_id,
        metadata={"event_type": event_type, "category": agent.category},
    )
    execution_started_at = datetime.now(UTC).isoformat()
    await _emit_audit_event(
        mission_id=mission_id,
        event_type="AGENT_EXECUTION_STARTED",
        status="STARTED",
        object_type="agent_execution",
        object_id=agent.agent_id,
        payload_summary={"agent_id": agent.agent_id, "event_type": event_type},
    )
    try:
        pipeline = _run_agent_pipeline(
            agent,
            mission_id=mission_id,
            payload={
                "event_type": event_type,
                "mission": mission,
                "requested_target_language": target_language,
                "logicnodes": logicnodes,
                "pod_assignment": pod_assignment,
                "rationale": payload.get("event_type", ""),
            },
        )
    except Exception as exc:
        await _emit_audit_event(
            mission_id=mission_id,
            event_type="AGENT_EXECUTION_COMPLETED",
            status="ERROR",
            object_type="agent_execution",
            object_id=agent.agent_id,
            started_at=execution_started_at,
            ended_at=datetime.now(UTC).isoformat(),
            payload_summary={"agent_id": agent.agent_id, "error": str(exc)},
        )
        raise
    await _emit_audit_event(
        mission_id=mission_id,
        event_type="AGENT_EXECUTION_COMPLETED",
        object_type="agent_execution",
        object_id=agent.agent_id,
        started_at=execution_started_at,
        ended_at=datetime.now(UTC).isoformat(),
        payload_summary={
            "agent_id": agent.agent_id,
            "category": agent.category,
            "artifact_count": len(_safe_to_dict(pipeline["result"]).get("artifacts", []) or []),
            "validation": _summarize_mapping(_safe_to_dict(pipeline["validation"])),
        },
    )
    await _persist_pipeline_output(agent=agent, mission_id=mission_id, pipeline=pipeline)
    await _post_agent_heartbeat(
        state="ACTIVE",
        mission_id=mission_id,
        metadata={"event_type": event_type, "category": agent.category, "status": "complete"},
    )
    return True


async def _ensure_group(redis_client: redis.Redis) -> None:
    await ensure_consumer_group(
        redis_client,
        stream=STATE_STREAM,
        group=CONSUMER_GROUP,
        response_error_types=(ResponseError,),
    )


async def _write_dlq(
    redis_client: Any,
    entry_id: str,
    fields: dict[str, Any],
    error: str,
) -> bool:
    xadd_fn = getattr(redis_client, "xadd", None)
    if not callable(xadd_fn):
        LOGGER.warning("agent-runtime DLQ write skipped for %s (redis client lacks xadd)", entry_id)
        return True
    try:
        await xadd_fn(
            AGENT_RUNTIME_DLQ_STREAM,
            {
                "error": error,
                "entry_id": entry_id,
                "agent_id": WORKER_AGENT_ID or "UNKNOWN",
                "envelope": fields.get("envelope", ""),
                "payload": fields.get("payload", ""),
                "ts": datetime.now(UTC).isoformat(),
            },
            maxlen=MAX_STREAM_LEN,
            approximate=True,
        )
        return True
    except Exception as dlq_exc:
        LOGGER.exception(
            "agent-runtime failed to write entry %s to DLQ: %s", entry_id, dlq_exc
        )
        return False


async def _process_state_entry(
    redis_client: Any,
    app: FastAPI,
    entry_id: str,
    fields: dict[str, Any],
) -> bool:
    acknowledge = False
    started = time.perf_counter()
    trace_carrier = extract_stream_trace_carrier(fields)
    try:
        envelope_raw = fields.get("envelope")
        payload_raw = fields.get("payload")
        if not envelope_raw or not payload_raw:
            raise ProtocolValidationError("missing envelope or payload")
        envelope = json.loads(envelope_raw)
        _validate_envelope(envelope)
        payload = json.loads(payload_raw)
        mission_id = payload.get("mission_id") if isinstance(payload, dict) else None
        if not trace_carrier and isinstance(envelope, dict):
            trace_carrier = extract_stream_trace_carrier(envelope)
        with (
            start_linked_span(
                "agent_runtime.process_state_entry",
                carrier=trace_carrier,
                attributes={
                    "thefactory.agent_id": WORKER_AGENT_ID,
                    "thefactory.mission_id": str(mission_id or ""),
                },
            ),
            mission_log_context(str(mission_id) if mission_id else None),
            agent_log_context(WORKER_AGENT_ID or None),
        ):
            processed = await _process_event(payload)
        if processed:
            app.state.processed += 1
            TASKS_PROCESSED.labels(agent_id=WORKER_AGENT_ID).inc()
        acknowledge = True
    except (ProtocolValidationError, json.JSONDecodeError, KeyError, TypeError) as exc:
        app.state.errors += 1
        TASKS_FAILED.labels(agent_id=WORKER_AGENT_ID).inc()
        LOGGER.warning("discarding invalid state event %s: %s", entry_id, exc)
        acknowledge = await _write_dlq(redis_client, entry_id, fields, str(exc))
    except Exception as exc:
        app.state.errors += 1
        TASKS_FAILED.labels(agent_id=WORKER_AGENT_ID).inc()
        delivery_count = await get_entry_delivery_count(
            redis_client,
            stream=STATE_STREAM,
            group=CONSUMER_GROUP,
            entry_id=entry_id,
            logger=LOGGER,
            label="agent-runtime",
        )
        if delivery_count >= AGENT_RUNTIME_MAX_DELIVERIES:
            LOGGER.warning(
                "dead-lettering agent-runtime event %s after %d deliveries: %s",
                entry_id,
                delivery_count,
                exc,
                exc_info=True,
            )
            acknowledge = await _write_dlq(redis_client, entry_id, fields, str(exc))
        else:
            LOGGER.warning("failed to process state event %s: %s", entry_id, exc, exc_info=True)
    finally:
        TASK_LATENCY_SECONDS.labels(agent_id=WORKER_AGENT_ID).observe(
            time.perf_counter() - started
        )
        if acknowledge:
            try:
                await redis_client.xack(STATE_STREAM, CONSUMER_GROUP, entry_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                LOGGER.exception(
                    "agent-runtime xack failed for stream=%s entry=%s",
                    STATE_STREAM,
                    entry_id,
                )
    return acknowledge


async def _reclaim_pending_entries(redis_client: Any, app: FastAPI) -> None:
    cursor_state = getattr(app.state, "reclaim_cursor", None)
    if not isinstance(cursor_state, list):
        cursor_state = ["0-0"]
        app.state.reclaim_cursor = cursor_state
    entries = await reclaim_stale_entries(
        redis_client,
        stream=STATE_STREAM,
        group=CONSUMER_GROUP,
        consumer=CONSUMER_NAME,
        min_idle_ms=int(os.getenv("AGENT_RUNTIME_PEL_IDLE_MS", "300000")),
        count=10,
        cursor_state=cursor_state,
        logger=LOGGER,
        label="agent-runtime",
    )
    for entry_id, raw_fields in entries:
        await _process_state_entry(redis_client, app, entry_id, raw_fields)


async def _read_stream_batch(
    redis_client: redis.Redis,
    *,
    pending_drained: bool,
) -> tuple[Any, bool, bool, bool]:
    """Read pending or new stream entries.

    Returns ``(records, pending_drained, drained_pass, should_continue)``.
    """
    return await read_stream_batch_once(
        redis_client,
        stream=STATE_STREAM,
        group=CONSUMER_GROUP,
        consumer=CONSUMER_NAME,
        pending_drained=pending_drained,
        count=20,
        block_ms=5000,
        timeout_error_types=(RedisTimeoutError,),
        response_error_types=(ResponseError,),
        ensure_group_fn=_ensure_group,
        logger=LOGGER,
        label="agent-runtime",
    )


async def _handle_stream_response_error(
    redis_client: redis.Redis,
    exc: ResponseError,
) -> None:
    await handle_stream_response_error(
        redis_client,
        exc,
        stream=STATE_STREAM,
        group=CONSUMER_GROUP,
        ensure_group_fn=_ensure_group,
        logger=LOGGER,
        label="agent-runtime",
    )


def _iter_stream_entries(records: Any):
    return iter_stream_entries(records)


async def _process_stream_records(
    redis_client: redis.Redis,
    app: FastAPI,
    records: Any,
    *,
    drained_pass: bool,
) -> bool:
    had_pending_failure = False
    for entry_id, fields in _iter_stream_entries(records):
        processed_ok = await _process_state_entry(redis_client, app, entry_id, fields)
        if drained_pass and processed_ok is False:
            had_pending_failure = True
    return had_pending_failure


async def _consumer_loop(app: FastAPI) -> None:
    redis_client: redis.Redis = app.state.redis
    pending_drained = False
    last_reclaim_at = 0.0
    while True:
        now = time.monotonic()
        if (now - last_reclaim_at) >= 30.0:
            last_reclaim_at = now
            await _reclaim_pending_entries(redis_client, app)
        records, pending_drained, drained_pass, should_continue = await _read_stream_batch(
            redis_client,
            pending_drained=pending_drained,
        )
        if should_continue or not isinstance(records, (list, tuple)):
            continue
        had_pending_failure = await _process_stream_records(
            redis_client,
            app,
            records,
            drained_pass=drained_pass,
        )
        if drained_pass and had_pending_failure:
            await asyncio.sleep(1.0)


async def _heartbeat_loop(app: FastAPI) -> None:
    while True:
        try:
            agent = _worker_agent()
            await _post_agent_heartbeat(
                state="IDLE",
                mission_id=None,
                metadata={"category": agent.category, "pod": agent.pod},
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            LOGGER.warning("failed to emit agent-runtime heartbeat: %s", exc)
        await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS)


def _log_consumer_task_exit(task: asyncio.Task[Any]) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        LOGGER.error("agent-runtime consumer task crashed", exc_info=exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _worker_agent()
    app.state.redis = redis.from_url(
        REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=5.0,
        socket_timeout=15.0,
    )
    app.state.consumer_task = None
    app.state.consumer_started = False
    app.state.heartbeat_task = None
    app.state.http_client = httpx.AsyncClient(
        timeout=REQUEST_TIMEOUT_SECONDS,
        limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
    )
    app.state.processed = 0
    app.state.errors = 0
    await app.state.redis.ping()
    await _ensure_group(app.state.redis)
    consumer_task = asyncio.create_task(_consumer_loop(app))
    if hasattr(consumer_task, "add_done_callback"):
        consumer_task.add_done_callback(_log_consumer_task_exit)
    app.state.consumer_task = consumer_task
    app.state.consumer_started = True
    app.state.heartbeat_task = asyncio.create_task(_heartbeat_loop(app))
    yield

    for task_name in ("consumer_task", "heartbeat_task"):
        task = getattr(app.state, task_name, None)
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    http_client = getattr(app.state, "http_client", None)
    if http_client is not None:
        with suppress(Exception):
            await http_client.aclose()
    aclose = getattr(app.state.redis, "aclose", None)
    if callable(aclose):
        await aclose()
    else:
        close = getattr(app.state.redis, "close", None)
        if callable(close):
            result = close()
            if inspect.isawaitable(result):
                await result


app = FastAPI(title="HolyGrail Dedicated Agent Runtime", version="0.1.0", lifespan=lifespan)
configure_tracing(app, service_name="agent-runtime")
install_standard_error_handlers(app, component="agent-runtime", logger=LOGGER)
install_mission_log_context_middleware(app)


@app.get("/livez")
async def livez() -> dict[str, Any]:
    return {"alive": True, "service": "agent-runtime", "worker_agent_id": WORKER_AGENT_ID}


@app.get("/health")
async def health() -> dict[str, Any]:
    ready = False
    redis_client = getattr(app.state, "redis", None)
    if redis_client is not None:
        try:
            ready = bool(await redis_client.ping())
        except Exception:
            ready = False
    consumer_task = getattr(app.state, "consumer_task", None)
    consumer_started = bool(getattr(app.state, "consumer_started", False))
    consumer_running = consumer_task is not None and not consumer_task.done()
    agent = _worker_agent()
    return {
        "ok": ready and (consumer_running or not consumer_started),
        "service": "agent-runtime",
        "consumer_running": consumer_running,
        "worker_agent_id": WORKER_AGENT_ID,
        "category": agent.category,
        "pod": agent.pod,
        "event_types": sorted(_event_types_for_agent(agent)),
        "state_stream": STATE_STREAM,
        "group": CONSUMER_GROUP,
        "consumer": CONSUMER_NAME,
        "processed": app.state.processed,
        "errors": app.state.errors,
    }


@app.get("/readyz")
async def readyz() -> dict[str, Any]:
    redis_client = getattr(app.state, "redis", None)
    if redis_client is None:
        raise HTTPException(status_code=503, detail="redis unavailable")
    try:
        ready = bool(await redis_client.ping())
    except Exception as exc:
        LOGGER.warning("agent-runtime readyz redis ping failed: %s", exc)
        raise HTTPException(status_code=503, detail="redis unavailable") from exc
    if not ready:
        raise HTTPException(status_code=503, detail="redis unavailable")
    consumer_task = getattr(app.state, "consumer_task", None)
    consumer_started = bool(getattr(app.state, "consumer_started", False))
    consumer_running = consumer_task is not None and not consumer_task.done()
    if consumer_started and not consumer_running:
        raise HTTPException(status_code=503, detail="consumer not running")
    _worker_agent()
    return {"ready": True, "service": "agent-runtime", "worker_agent_id": WORKER_AGENT_ID}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
