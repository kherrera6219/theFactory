from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import UTC, datetime
from typing import Any

from shared_runtime.payload_summary import summarize_mapping, summarize_value

from . import storage, storage_agents
from .models import AgentActionEventRecord, AgentActionEventUpsert, MissionRecord
from .project_identity import resolve_project_id
from .settings import Settings
from .tracing import current_span_id, current_trace_id

LOGGER = logging.getLogger(__name__)
_AUDIT_VERIFY_BATCH_SIZE = 2000
_CHAIN_PRUNE_ANCHOR_EVENT = "CHAIN_PRUNE_ANCHOR"


def _is_regulated_mission(mission: MissionRecord) -> bool:
    raw = getattr(mission, "data_classification", None)
    if raw is not None:
        val = getattr(raw, "value", raw)
        if str(val).strip().upper() == "TIER_3_REGULATED":
            return True
    meta = mission.metadata if isinstance(mission.metadata, dict) else {}
    for key in ("data_classification", "__data_classification__"):
        if str(meta.get(key) or "").strip().upper() == "TIER_3_REGULATED":
            return True
    return False


def _verify_anchor_event_row(
    event: dict[str, Any],
    expected_prev: str | None,
) -> dict[str, Any] | None:
    """Validate a ``CHAIN_PRUNE_ANCHOR`` checkpoint row."""
    anchor_digest = str(event.get("event_digest_sha256") or "").strip()
    if not anchor_digest:
        return {
            "event_id": event["event_id"],
            "project_id": event["project_id"],
            "reason": "invalid_prune_anchor",
            "expected_prev_digest": expected_prev,
            "stored_prev_digest": event.get("prev_event_digest_sha256"),
        }
    stored_prev = event.get("prev_event_digest_sha256")
    if expected_prev is not None and stored_prev is not None and stored_prev != expected_prev:
        return {
            "event_id": event["event_id"],
            "project_id": event["project_id"],
            "reason": "prev_digest_mismatch",
            "expected_prev_digest": expected_prev,
            "stored_prev_digest": stored_prev,
        }
    return None


def _verify_single_event_row(
    event: dict[str, Any],
    expected_prev: str | None,
) -> dict[str, Any] | None:
    """Validate one event's chain link and SHA-256 digest; return anomaly dict or None."""
    if str(event.get("event_type") or "") == _CHAIN_PRUNE_ANCHOR_EVENT:
        return _verify_anchor_event_row(event, expected_prev)

    stored_prev = event.get("prev_event_digest_sha256")
    if stored_prev != expected_prev:
        return {
            "event_id": event["event_id"],
            "project_id": event["project_id"],
            "reason": "prev_digest_mismatch",
            "expected_prev_digest": expected_prev,
            "stored_prev_digest": stored_prev,
        }
    record = AgentActionEventRecord(
        event_id=event["event_id"],
        project_id=event["project_id"],
        mission_id=event["mission_id"],
        agent_id=event["agent_id"],
        service_name=event["service_name"],
        event_type=event["event_type"],
        status=event["status"],
        object_type=event.get("object_type"),
        object_id=event.get("object_id"),
        tool_name=event.get("tool_name"),
        trace_id=event.get("trace_id"),
        span_id=event.get("span_id"),
        correlation_id=event.get("correlation_id"),
        parent_event_id=event.get("parent_event_id"),
        started_at=datetime.fromisoformat(str(event["started_at"]).replace("Z", "+00:00")),
        ended_at=(
            datetime.fromisoformat(str(event["ended_at"]).replace("Z", "+00:00"))
            if event.get("ended_at")
            else None
        ),
        duration_ms=event.get("duration_ms"),
        payload_summary=event.get("payload_summary") or {},
        content_sha256=event.get("content_sha256"),
        blob_ref=event.get("blob_ref"),
        prev_event_digest_sha256=stored_prev,
        event_digest_sha256=event["event_digest_sha256"],
        created_at=datetime.fromisoformat(str(event["created_at"]).replace("Z", "+00:00")),
    )
    computed = hashlib.sha256(
        storage_agents._event_digest_payload(
            prev_digest=stored_prev,
            record=record,
            content_sha256=event.get("content_sha256"),
        ).encode("utf-8")
    ).hexdigest()
    if computed != str(event["event_digest_sha256"]):
        return {
            "event_id": event["event_id"],
            "project_id": event["project_id"],
            "reason": "event_digest_mismatch",
            "expected_digest": computed,
            "stored_digest": event["event_digest_sha256"],
        }
    return None


def _iter_cursor_rows(cur: Any, *, batch_size: int = _AUDIT_VERIFY_BATCH_SIZE) -> Any:
    """Stream rows in bounded batches when cursor supports ``fetchmany``."""
    fetchmany = getattr(cur, "fetchmany", None)
    if callable(fetchmany):
        while True:
            batch = fetchmany(batch_size)
            if not batch:
                break
            yield from batch
        return
    rows = cur.fetchall() or []
    yield from rows


def verify_audit_chain(
    settings: Settings,
    project_id: str | None = None,
    *,
    batch_size: int = _AUDIT_VERIFY_BATCH_SIZE,
) -> dict[str, Any]:
    """Recompute SHA-256 hash chains across ``agent_action_events`` in bounded batches."""
    _ = settings
    columns = (
        "event_id, project_id, mission_id, agent_id, service_name, event_type, "
        "status, object_type, object_id, tool_name, trace_id, span_id, "
        "correlation_id, parent_event_id, started_at, ended_at, duration_ms, "
        "payload_summary_json, content_sha256, blob_ref, "
        "prev_event_digest_sha256, event_digest_sha256, created_at"
    )
    last_digest_by_project: dict[str, str | None] = {}
    broken_events: list[dict[str, Any]] = []
    checked_count = 0
    safe_batch = max(1, int(batch_size or _AUDIT_VERIFY_BATCH_SIZE))

    with storage.get_connection() as conn:
        with conn.cursor() as cur:
            if project_id:
                cur.execute(
                    f"SELECT {columns} FROM agent_action_events "  # noqa: S608  # nosec B608
                    "WHERE project_id = %s "
                    "ORDER BY project_id ASC, created_at ASC, event_id ASC",
                    (project_id,),
                )
            else:
                cur.execute(
                    f"SELECT {columns} FROM agent_action_events "  # noqa: S608  # nosec B608
                    "ORDER BY project_id ASC, created_at ASC, event_id ASC"
                )
            for row in _iter_cursor_rows(cur, batch_size=safe_batch):
                event = storage_agents._row_to_agent_action_event(row)
                pid = event["project_id"]
                expected_prev = last_digest_by_project.get(pid)
                issue = _verify_single_event_row(event, expected_prev)
                if issue is not None:
                    broken_events.append(issue)
                last_digest_by_project[pid] = str(event["event_digest_sha256"])
                checked_count += 1

    return {
        "valid": len(broken_events) == 0,
        "checked_count": checked_count,
        "broken_events": broken_events,
    }


def content_sha256(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        payload = value
    else:
        payload = str(summarize_value(value))
    if not payload:
        return None
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


async def record_audit_event(
    app: Any,
    *,
    mission_id: str,
    agent_id: str,
    service_name: str,
    event_type: str,
    status: str = "SUCCESS",
    object_type: str | None = None,
    object_id: str | None = None,
    tool_name: str | None = None,
    correlation_id: str | None = None,
    parent_event_id: str | None = None,
    started_at: str | None = None,
    ended_at: str | None = None,
    payload_summary: dict[str, Any] | None = None,
    content_hash_source: Any = None,
    content_sha256_value: str | None = None,
    blob_ref: str | None = None,
    mission: MissionRecord | None = None,
) -> dict[str, Any] | None:
    settings = app.state.settings
    mission_record = mission or await asyncio.to_thread(storage.fetch_mission, settings, mission_id)
    if mission_record is None:
        return None

    normalized_started_at = started_at or datetime.now(UTC).isoformat()
    normalized_ended_at = ended_at or normalized_started_at
    parsed_started_at = datetime.fromisoformat(normalized_started_at.replace("Z", "+00:00"))
    parsed_ended_at = datetime.fromisoformat(normalized_ended_at.replace("Z", "+00:00"))
    summary = summarize_mapping(payload_summary)
    project_id = str(
        mission_record.project_id
        or resolve_project_id(mission_record.metadata, mission_id=mission_record.mission_id)
    )
    payload = AgentActionEventUpsert(
        mission_id=mission_record.mission_id,
        project_id=project_id,
        agent_id=str(agent_id),
        service_name=str(service_name),
        event_type=str(event_type),
        status=str(status),
        object_type=object_type,
        object_id=object_id,
        tool_name=tool_name,
        trace_id=current_trace_id(),
        span_id=current_span_id(),
        correlation_id=correlation_id or mission_record.mission_id,
        parent_event_id=parent_event_id,
        started_at=parsed_started_at,
        ended_at=parsed_ended_at,
        payload_summary=summary,
        content_sha256=content_sha256_value
        or content_sha256(content_hash_source if content_hash_source is not None else summary),
        blob_ref=blob_ref,
    )
    try:
        return await asyncio.to_thread(
            storage.create_agent_action_event,
            settings,
            project_id=payload.project_id or project_id,
            mission_id=payload.mission_id,
            agent_id=payload.agent_id,
            service_name=payload.service_name,
            event_type=payload.event_type,
            status=payload.status,
            event_id=payload.event_id,
            object_type=payload.object_type,
            object_id=payload.object_id,
            tool_name=payload.tool_name,
            trace_id=payload.trace_id,
            span_id=payload.span_id,
            correlation_id=payload.correlation_id,
            parent_event_id=payload.parent_event_id,
            started_at=payload.started_at or normalized_started_at,
            ended_at=payload.ended_at or normalized_ended_at,
            payload_summary=payload.payload_summary,
            content_sha256=payload.content_sha256,
            blob_ref=payload.blob_ref,
        )
    except Exception as exc:
        if _is_regulated_mission(mission_record):
            LOGGER.error(
                "audit write failed closed for TIER_3_REGULATED mission %s (%s): %s",
                mission_record.mission_id,
                event_type,
                exc,
                exc_info=True,
            )
            raise
        LOGGER.warning(
            "failed to record audit event %s for mission %s: %s",
            event_type,
            mission_record.mission_id,
            exc,
        )
        return None


async def record_support_agent_action(
    app: Any,
    *,
    mission_id: str,
    agent_id: str,
    event_type: str,
    status: str = "SUCCESS",
    payload_summary: dict[str, Any] | None = None,
    mission: MissionRecord | None = None,
    object_type: str = "support_agent_step",
) -> dict[str, Any] | None:
    """Persist a Support Ring action into digest-chained ``agent_action_events``.

    Fails closed (re-raises) for ``TIER_3_REGULATED`` missions. For
    non-regulated missions, returns ``None`` cleanly when ``app`` / ``settings``
    is absent or PostgreSQL is unreachable so non-regulated builds continue.
    """
    state = getattr(app, "state", None)
    settings = getattr(state, "settings", None)
    if app is None or settings is None:
        return None
    resolved_mission = mission
    if resolved_mission is None:
        try:
            resolved_mission = await asyncio.to_thread(storage.fetch_mission, settings, mission_id)
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug(
                "support agent audit mission lookup skipped (%s/%s for %s): %s",
                agent_id,
                event_type,
                mission_id,
                type(exc).__name__,
            )
            return None
    if resolved_mission is None:
        return None
    try:
        return await record_audit_event(
            app,
            mission_id=mission_id,
            mission=resolved_mission,
            agent_id=agent_id,
            service_name="orchestrator",
            event_type=event_type,
            status=status,
            object_type=object_type,
            object_id=mission_id,
            payload_summary=payload_summary or {},
        )
    except Exception as exc:  # noqa: BLE001
        if _is_regulated_mission(resolved_mission):
            raise
        LOGGER.debug(
            "support agent audit event skipped (%s/%s for %s): %s",
            agent_id,
            event_type,
            mission_id,
            type(exc).__name__,
        )
        return None
