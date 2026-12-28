"""Orchestrator HTTP client, stream publishers, heartbeats, and audit helpers."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, cast

import httpx
import redis.asyncio as redis

from shared_runtime.redis_stream_consumer import (
    compute_backoff_with_jitter,
    ensure_consumer_group,
    inject_stream_trace_fields,
)
from shared_runtime.tracing import inject_trace_headers

LOGGER = logging.getLogger("pod_worker.main")
_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _worker_main() -> Any:
    module = sys.modules.get("pod_worker.main")
    if module is not None:
        return module
    from pod_worker import main as worker_main

    return worker_main


def build_envelope(
    topic: str, correlation_id: str, payload_ref: str, schema_name: str
) -> dict[str, Any]:
    """Construct and validate a state-stream event envelope for this pod."""
    wm = _worker_main()
    envelope: dict[str, Any] = {
        "event_id": f"evt-{uuid.uuid4()}",
        "topic": topic,
        "timestamp": datetime.now(UTC).isoformat(),
        "producer": f"pod-worker-{wm.POD_NAME}",
        "correlation_id": correlation_id,
        "payload_ref": payload_ref,
        "schema": schema_name,
        "priority": "NORMAL",
    }
    wm._validate_envelope(envelope)
    return envelope


async def publish_event(
    redis_client: redis.Redis, topic: str, mission_id: str, payload: dict[str, Any]
) -> None:
    """Publish a validated event envelope and JSON payload onto the state stream."""
    wm = _worker_main()
    envelope = wm._build_envelope(
        topic=topic,
        correlation_id=mission_id,
        payload_ref=f"registry://missions/{mission_id}/pod/{wm.POD_NAME}/{topic}",
        schema_name="pod.assignment.v1",
    )
    fields: dict[Any, Any] = cast(
        dict[Any, Any],
        inject_stream_trace_fields(
            {"envelope": json.dumps(envelope), "payload": json.dumps(payload)}
        ),
    )
    await redis_client.xadd(
        wm.STATE_STREAM,
        fields,
        maxlen=wm.MAX_STREAM_LEN,
        approximate=True,
    )


async def ensure_group(redis_client: redis.Redis) -> None:
    """Create the Redis stream consumer group if it does not already exist."""
    wm = _worker_main()
    await ensure_consumer_group(
        redis_client,
        stream=wm.STATE_STREAM,
        group=wm.CONSUMER_GROUP,
        response_error_types=(wm.ResponseError,),
    )


async def write_dlq(
    redis_client: redis.Redis,
    entry_id: str,
    fields: dict[str, Any],
    error: str,
) -> bool:
    """Write a failed stream entry to the pod-worker DLQ stream."""
    wm = _worker_main()
    try:
        await redis_client.xadd(
            wm.POD_DLQ_STREAM,
            {
                "error": error,
                "entry_id": entry_id,
                "pod_name": wm.POD_NAME,
                "envelope": fields.get("envelope", ""),
                "payload": fields.get("payload", ""),
                "ts": datetime.now(UTC).isoformat(),
            },
            maxlen=wm.MAX_STREAM_LEN,
            approximate=True,
        )
        return True
    except Exception as dlq_exc:
        # Callers must not acknowledge (XACK) the original entry when this
        # returns False -- doing so previously removed the message from the
        # consumer group's pending-entries list while it was never actually
        # written to the DLQ, silently losing it forever with only this log
        # line as a trace. Leaving it unacknowledged keeps it visible via
        # XPENDING even though nothing currently reclaims it automatically.
        LOGGER.exception("pod-worker failed to write entry %s to DLQ: %s", entry_id, dlq_exc)
        return False


async def emit_audit_event(
    *,
    mission_id: str | None,
    agent_id: str | None,
    event_type: str,
    status: str = "SUCCESS",
    object_type: str | None = None,
    object_id: str | None = None,
    tool_name: str | None = None,
    started_at: str | None = None,
    ended_at: str | None = None,
    payload_summary: dict[str, Any] | None = None,
) -> None:
    """Persist a bounded audit event to the orchestrator's internal endpoint."""
    if not mission_id:
        return
    wm = _worker_main()
    effective_agent_id = wm._effective_worker_agent_id(agent_id) or agent_id or "POD-WORKER"
    try:
        response = await wm._request(
            "POST",
            "/internal/audit-events",
            json_body={
                "mission_id": mission_id,
                "agent_id": effective_agent_id,
                "service_name": f"pod-worker-{wm.POD_NAME}",
                "event_type": event_type,
                "status": status,
                "object_type": object_type,
                "object_id": object_id,
                "tool_name": tool_name,
                "started_at": started_at or datetime.now(UTC).isoformat(),
                "ended_at": ended_at or datetime.now(UTC).isoformat(),
                "payload_summary": wm._summarize_mapping(payload_summary),
            },
            agent_id=effective_agent_id,
            emit_audit=False,
        )
        if response.status_code >= 400:
            LOGGER.warning(
                "pod-worker failed to persist audit event %s for mission %s: %s",
                event_type,
                mission_id,
                response.status_code,
            )
    except Exception as exc:
        LOGGER.warning(
            "pod-worker failed to emit audit event %s for mission %s: %s",
            event_type,
            mission_id,
            exc,
        )


@asynccontextmanager
async def _acquire_http_client(wm: Any):
    app_obj = getattr(wm, "app", None)
    pooled = getattr(getattr(app_obj, "state", None), "http_client", None)
    if (
        getattr(wm.httpx, "AsyncClient", None) is _REAL_ASYNC_CLIENT
        and pooled is not None
        and not getattr(pooled, "is_closed", False)
    ):
        yield pooled
        return
    async with wm.httpx.AsyncClient(timeout=wm.REQUEST_TIMEOUT_SECONDS) as client:
        yield client


async def _send_with_retries(
    wm: Any,
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None,
    params: dict[str, Any] | None,
    headers: dict[str, str],
) -> tuple[httpx.Response | None, Exception | None]:
    last_response: httpx.Response | None = None
    last_error: Exception | None = None
    req_headers = inject_trace_headers(dict(headers))
    async with _acquire_http_client(wm) as client:
        for attempt in range(1, wm.REQUEST_MAX_RETRIES + 1):
            try:
                response = await client.request(
                    method,
                    f"{wm.ORCHESTRATOR_URL}{path}",
                    json=json_body,
                    params=params,
                    headers=req_headers,
                )
                last_response = response
                if response.status_code in {401, 403}:
                    wm.INTERNAL_AUTH_FAILURES += 1
                    wm.LAST_INTERNAL_AUTH_STATUS = response.status_code
                    wm.INTERNAL_AUTH_REJECTIONS.labels(pod_name=wm.POD_NAME).inc()
                if response.status_code < 500 and response.status_code != 429:
                    break
            except wm.httpx.HTTPError as exc:
                last_error = exc
            if attempt < wm.REQUEST_MAX_RETRIES:
                await asyncio.sleep(compute_backoff_with_jitter(attempt, base=0.5, cap=30.0))
    return last_response, last_error


async def request(
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    agent_id: str | None = None,
    emit_audit: bool = True,
) -> httpx.Response:
    """Execute a retried HTTP request to the orchestrator with per-agent auth headers."""
    if not path.startswith("/"):
        raise ValueError("request path must start with '/'")
    wm = _worker_main()
    started_at = datetime.now(UTC).isoformat()
    request_id = f"pod-{wm.POD_NAME}-{uuid.uuid4()}"
    headers = {"x-api-key": wm._service_api_key_for_agent(agent_id), "x-request-id": request_id}
    normalized_agent_id = wm._normalize_agent_id(agent_id)
    if normalized_agent_id:
        headers["x-agent-id"] = normalized_agent_id

    last_response, last_error = await _send_with_retries(
        wm, method, path, json_body=json_body, params=params, headers=headers
    )
    if last_response is not None:
        if (
            emit_audit
            and path != "/internal/audit-events"
            and last_response.status_code not in {401, 403}
        ):
            await wm._emit_audit_event(
                mission_id=wm._mission_id_for_request(
                    path, json_body=json_body, params=params
                ),
                agent_id=agent_id,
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


async def post_agent_heartbeat(
    *,
    agent_id: str | None,
    mission_id: str | None,
    state: str,
    queue_depth: int,
    workload_pct: int,
    metadata: dict[str, Any] | None = None,
) -> bool:
    """Emit an agent heartbeat to the orchestrator and record attempt metrics."""
    wm = _worker_main()
    effective_agent_id = wm._effective_worker_agent_id(agent_id)
    if effective_agent_id is None:
        return False
    response = await wm._request(
        "POST",
        "/internal/agents/heartbeat",
        json_body={
            "agent_id": effective_agent_id,
            "state": state,
            "queue_depth": max(0, queue_depth),
            "workload_pct": max(0, min(100, workload_pct)),
            "active_mission_ids": [mission_id] if mission_id else [],
            "metadata": {
                "producer": f"pod-worker-{wm.POD_NAME}",
                "pod_name": wm.POD_NAME,
                **(metadata or {}),
            },
        },
        agent_id=effective_agent_id,
    )
    status = "success" if response.status_code < 400 else "error"
    wm.AGENT_HEARTBEAT_ATTEMPTS.labels(
        pod_name=wm.POD_NAME,
        agent_id=effective_agent_id,
        status=status,
    ).inc()
    return bool(response.status_code < 400)


async def has_assignment(mission_id: str) -> bool:
    """Return True when a non-provisional pod assignment exists for *mission_id*."""
    wm = _worker_main()
    response = await wm._request("GET", f"/internal/missions/{mission_id}/pod-assignment")
    if response.status_code == 404:
        return False
    if response.status_code >= 400:
        return False
    assignment = response.json()
    if wm._is_provisional_assignment(assignment):
        return False
    return bool(assignment.get("pod_name"))


async def fetch_mission_snapshot(mission_id: str) -> dict[str, Any] | None:
    """Fetch the mission snapshot dict from the orchestrator, or None on error."""
    wm = _worker_main()
    response = await wm._request("GET", f"/missions/{mission_id}")
    if response.status_code >= 400:
        return None
    mission = response.json()
    return mission if isinstance(mission, dict) else None


async def fetch_mission_agent_id(mission_id: str) -> str | None:
    """Resolve the assigned agent ID from the mission snapshot."""
    wm = _worker_main()
    mission = await wm._fetch_mission_snapshot(mission_id)
    if mission is None:
        return None

    for key in ("agent_id", "target_agent_id", "selected_agent_id", "assigned_agent_id"):
        normalized = wm._normalize_agent_id(mission.get(key))
        if normalized:
            return str(normalized)
    result = wm._agent_id_from_metadata(mission.get("metadata"))
    return str(result) if isinstance(result, str) else None


async def mission_matches_agent_binding(mission_id: str, payload: dict[str, Any]) -> bool:
    """Verify whether *mission_id* matches this worker's configured AGENT_BINDING_SET."""
    wm = _worker_main()
    if not wm.AGENT_BINDING_SET:
        return True

    mission_agent_id = wm._agent_id_from_payload(payload)
    if mission_agent_id is None:
        mission_agent_id = await wm._fetch_mission_agent_id(mission_id)
    if mission_agent_id is None:
        wm.BINDING_SKIPS.labels(pod_name=wm.POD_NAME, reason="agent-unresolved").inc()
        return False
    if mission_agent_id not in wm.AGENT_BINDING_SET:
        wm.BINDING_SKIPS.labels(pod_name=wm.POD_NAME, reason="agent-mismatch").inc()
        return False
    return True


def _collect_doc_context_parts(
    records: list[Any],
    language_key: str,
    max_chunks: int,
) -> list[str]:
    context_parts: list[str] = []
    repo_chunk_count = 0
    for record in records:
        content = record.get("content") if isinstance(record, dict) else None
        if not isinstance(content, dict):
            continue
        combined_text = str(content.get("combined_text") or "").strip()
        if not combined_text:
            continue
        kind = content.get("kind")
        if kind == "bootstrap_documentation":
            record_language = str(content.get("language") or "").strip().lower()
            if not (language_key and record_language and record_language != language_key):
                context_parts.append(combined_text)
        elif kind == "repo_summary":
            # Not language-filtered: describes the whole imported repo.
            context_parts.append(combined_text)
        elif kind == "repo_source_chunk" and repo_chunk_count < max_chunks:
            context_parts.append(combined_text)
            repo_chunk_count += 1
    return context_parts


async def fetch_doc_context(mission_id: str, language: str) -> str | None:
    """Retrieve bounded documentation and repository context for a specialist mission."""
    wm = _worker_main()
    try:
        response = await wm._request(
            "GET",
            f"/internal/missions/{mission_id}/knowledge",
            params={"limit": 100},
        )
    except Exception as exc:
        LOGGER.warning(
            "pod-worker fetch_doc_context request failed for mission=%s: %s",
            mission_id,
            exc,
        )
        return None
    if response.status_code >= 400:
        return None

    try:
        records = response.json()
    except Exception as exc:
        LOGGER.warning(
            "pod-worker fetch_doc_context invalid JSON for mission=%s: %s",
            mission_id,
            exc,
        )
        return None
    if not isinstance(records, list):
        return None

    parts = _collect_doc_context_parts(
        records,
        str(language or "").strip().lower(),
        int(wm._MAX_REPO_CHUNK_CONTEXT_RECORDS),
    )
    return "\n\n".join(parts) or None


async def handoff_refined_ir(mission_id: str, module: Any) -> None:
    """Send the Refined-IR projection to the orchestrator.

    Without this the module exists only in this process — and, when
    ``REFINED_IR_STORE_PATH`` is configured, on this container's filesystem,
    which the orchestrator cannot read. Behavioural equivalence therefore always
    reported ``skipped: no Refined-IR module in mission metadata``: Phase 4
    produced the equivalence vectors and Phase 5 had no way to reach them
    (observed live 2026-08-04).

    Non-fatal by design. Extraction has already succeeded by this point, so an
    unreachable downstream gate must not fail the mission — the gate degrades to
    a recorded ``skipped`` instead, which is the honest outcome.
    """
    wm = _worker_main()
    try:
        payload = module.model_dump(by_alias=True)
        await wm._request(
            "POST",
            f"/internal/missions/{mission_id}/refined-ir",
            json_body={
                "projection_method": payload.get("projection_method"),
                "module": payload.get("module"),
                "fns": payload.get("fns", []),
            },
        )
    except Exception as exc:  # noqa: BLE001 - handoff must never fail extraction
        LOGGER.warning(
            "refined_ir handoff failed for mission %s: %s",
            mission_id,
            type(exc).__name__,
            exc_info=True,
        )


def run_agent_pipeline(
    *,
    mission_id: str,
    resolved_agent_id: str,
    payload: dict[str, Any],
    extracted_logicnodes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute the specialist/manager agent pipeline and record execution latency."""
    wm = _worker_main()
    started = time.perf_counter()
    agent = wm.make_agent(resolved_agent_id)
    agent_payload = dict(payload)
    if extracted_logicnodes is not None:
        agent_payload["logicnodes"] = extracted_logicnodes
    result = agent.execute(mission_id, agent_payload)
    validation = agent.validate(mission_id, getattr(result, "artifacts", []))
    report = agent.report(mission_id, result, validation)
    wm.AGENT_EXECUTION_LATENCY.labels(
        pod_name=wm.POD_NAME,
        agent_id=resolved_agent_id,
        category=agent.category,
    ).observe(time.perf_counter() - started)
    return {
        "agent": agent,
        "result": result,
        "validation": validation,
        "report": report,
        "logicnodes": wm._extract_logicnodes_from_agent_result(result),
    }
