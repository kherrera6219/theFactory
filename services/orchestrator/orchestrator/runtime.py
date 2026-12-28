from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI
from pydantic import ValidationError

from shared_runtime.redis_stream_consumer import (
    extract_stream_trace_carrier,
    inject_stream_trace_fields,
)
from shared_runtime.structured_logging import mission_log_context
from shared_runtime.tracing import start_linked_span

from . import build_artifacts as build_artifact_support
from . import storage
from .lifecycle_interface import get_lifecycle_engine
from .lifecycle_ownership import (
    cleanup_terminal_mission_runtime,
    delete_mission_vault,
    publish_terminal_mission_marker,
    resolve_mission_data_classification,
    run_owned_lifecycle,
)
from .mission_flow import (
    CEO_AGENT_ID,
    PM_AGENT_ID,
    append_chain_event,
    completion_policy_exempt,
    resolve_pod_manager_agent_id,
    resolve_specialist_agent_id,
    with_chain_defaults,
)
from .mission_vault import load_vault, scrub_intake_payload_raw, split_vault, store_vault
from .models import MissionRecord, MissionState
from .protocol import EnvelopeValidator, ProtocolValidationError
from .settings import Settings

redis: Any
ResponseError: type[Exception]
RedisTimeoutError: type[Exception]
try:
    import redis.asyncio as _redis_async

    redis = _redis_async
except ModuleNotFoundError:
    redis = None

try:
    from redis.exceptions import ResponseError as _ImpResponseError
    from redis.exceptions import TimeoutError as _ImpRedisTimeoutError

    ResponseError = _ImpResponseError
    RedisTimeoutError = _ImpRedisTimeoutError
except ModuleNotFoundError:
    class _FallbackResponseError(Exception):
        pass

    class _FallbackRedisTimeoutError(Exception):
        pass

    ResponseError = _FallbackResponseError
    RedisTimeoutError = _FallbackRedisTimeoutError


LOGGER = logging.getLogger(__name__)
RUNNING_PHASE_CHECKPOINT_EVENTS: tuple[str, ...] = (
    "MISSION_GATING",
    "MISSION_FUSION",
)


def _normalize_metadata(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _state_event_agent_routing(mission: MissionRecord, event_type: str) -> dict[str, Any]:
    metadata = _normalize_metadata(mission.metadata)
    pod_manager_agent_id = str(
        metadata.get("assigned_pod_manager_agent_id")
        or metadata.get("expected_pod_manager_agent_id")
        or resolve_pod_manager_agent_id(mission.requested_target_language)
    ).strip()
    specialist_agent_id = str(
        metadata.get("assigned_specialist_agent_id")
        or metadata.get("expected_specialist_agent_id")
        or resolve_specialist_agent_id(mission.requested_target_language)
    ).strip()

    routed_agent_id = ""
    if event_type == "MISSION_PM_INTAKE":
        routed_agent_id = PM_AGENT_ID
    elif event_type in {"MISSION_CEO_DELEGATED", "MISSION_COMPLETION_BLOCKED"}:
        routed_agent_id = CEO_AGENT_ID
    elif event_type == "MISSION_POD_MANAGER_ASSIGNED":
        routed_agent_id = pod_manager_agent_id
    elif event_type in {
        "MISSION_SPECIALIST_ASSIGNED",
        "MISSION_SPECIALIST_PLANNED",
        "MISSION_RUNNING",
        "MISSION_GATING",
        "MISSION_FUSION",
        "MISSION_VERIFIED",
        "MISSION_COMPLETE",
        "MISSION_FAILED",
    }:
        routed_agent_id = specialist_agent_id

    if not routed_agent_id:
        return {}

    return {
        "agent_id": routed_agent_id,
        "selected_agent_id": routed_agent_id,
        "target_agent_id": routed_agent_id,
        "assigned_pod_manager_agent_id": pod_manager_agent_id,
        "assigned_specialist_agent_id": specialist_agent_id,
    }


async def _prepare_mission_chain_for_running(
    *,
    app: FastAPI,
    settings: Settings,
    validator: EnvelopeValidator,
    mission_id: str,
) -> bool:
    mission = await asyncio.to_thread(storage.fetch_mission, settings, mission_id)
    if mission is None:
        return False

    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    pod_manager_agent_id = resolve_pod_manager_agent_id(mission.requested_target_language)
    specialist_agent_id = resolve_specialist_agent_id(mission.requested_target_language)
    metadata["assigned_pod_manager_agent_id"] = pod_manager_agent_id
    metadata["assigned_specialist_agent_id"] = specialist_agent_id
    metadata["agent_id"] = pod_manager_agent_id
    metadata["selected_agent_id"] = pod_manager_agent_id

    existing_event_types = {
        str(entry.get("event_type", ""))
        for entry in metadata.get("chain_trace", [])
        if isinstance(entry, dict)
    }
    added_event_types: list[str] = []

    if "MISSION_PM_INTAKE" not in existing_event_types:
        append_chain_event(
            metadata,
            event_type="MISSION_PM_INTAKE",
            agent_id=PM_AGENT_ID,
            details={"source": "orchestrator-normalization"},
        )
        added_event_types.append("MISSION_PM_INTAKE")

    if "MISSION_CEO_DELEGATED" not in existing_event_types:
        append_chain_event(
            metadata,
            event_type="MISSION_CEO_DELEGATED",
            agent_id=CEO_AGENT_ID,
            details={"target_agent_id": pod_manager_agent_id},
        )
        added_event_types.append("MISSION_CEO_DELEGATED")

    if "MISSION_POD_MANAGER_ASSIGNED" not in existing_event_types:
        append_chain_event(
            metadata,
            event_type="MISSION_POD_MANAGER_ASSIGNED",
            agent_id=pod_manager_agent_id,
            details={"specialist_agent_id": specialist_agent_id},
        )
        added_event_types.append("MISSION_POD_MANAGER_ASSIGNED")

    if "MISSION_SPECIALIST_ASSIGNED" not in existing_event_types:
        append_chain_event(
            metadata,
            event_type="MISSION_SPECIALIST_ASSIGNED",
            agent_id=specialist_agent_id,
            details={"pod_manager_agent_id": pod_manager_agent_id},
        )
        added_event_types.append("MISSION_SPECIALIST_ASSIGNED")

    record = await asyncio.to_thread(
        storage.update_mission_metadata,
        settings,
        mission_id,
        metadata,
    )
    if record is None:
        return False

    for event_type in added_event_types:
        await asyncio.to_thread(
            storage.insert_mission_event,
            settings,
            mission_id,
            MissionState.queued,
            MissionState.queued,
            event_type,
        )

        redis_ready = bool(getattr(app.state, "redis_ready", False))
        redis_client = getattr(app.state, "redis", None)
        if not redis_ready or redis_client is None:
            continue
        try:
            await emit_state_event(
                settings=settings,
                validator=validator,
                redis_client=redis_client,
                mission=record,
                event_type=event_type,
            )
        except Exception as exc:
            LOGGER.warning(
                "failed to emit chain event %s for mission %s: %s",
                event_type,
                mission_id,
                exc,
                exc_info=True,
            )
    return True


async def _completion_artifacts_ready(
    *,
    settings: Settings,
    mission: MissionRecord,
) -> tuple[bool, dict[str, Any]]:
    if completion_policy_exempt(mission.metadata):
        return True, {"policy_exempt": True}

    assignment = await asyncio.to_thread(storage.get_pod_assignment, settings, mission.mission_id)
    logicnodes = await asyncio.to_thread(storage.list_logicnodes, settings, mission.mission_id, 1)
    has_assignment = bool(assignment)
    has_logicnodes = bool(logicnodes)

    # Fallback: single-orchestrator deployments write logicnodes/assignments
    # into the metadata JSON rather than the normalised tables.  Accept either.
    if not has_assignment or not has_logicnodes:
        _meta = mission.metadata if isinstance(mission.metadata, dict) else {}
        def _has_chain_event(meta: dict, evt: str) -> bool:
            return any(
                e.get("event_type") == evt
                for e in meta.get("chain_trace", [])
                if isinstance(e, dict)
            )

        if not has_assignment:
            has_assignment = bool(
                _meta.get("assigned_pod_manager_agent_id")
                or _meta.get("assigned_specialist_agent_id")
                or _has_chain_event(_meta, "MISSION_SPECIALIST_ASSIGNED")
            )
        if not has_logicnodes:
            has_logicnodes = bool(
                _meta.get("pod_group_standards")
                or _meta.get("master_logic_stream")
                or _has_chain_event(_meta, "MISSION_LOGIC_FOLDED")
            )
    build_artifact_required = build_artifact_support.mission_requires_build_artifact(
        mission.metadata
    )
    if build_artifact_required:
        records = await asyncio.to_thread(
            storage.list_build_artifacts,
            settings,
            mission.mission_id,
            10,
        )
        has_successful_build = build_artifact_support.has_successful_build_artifact(records)
        return has_successful_build and (has_assignment or has_logicnodes), {
            "policy_exempt": False,
            "build_artifact_required": True,
            "build_artifact_count": len(records),
            "build_artifact_status": build_artifact_support.latest_build_artifact_status(records),
            "has_successful_build_artifact": has_successful_build,
            "has_pod_assignment": has_assignment,
            "logicnode_count": len(logicnodes),
        }

    return has_assignment or has_logicnodes, {
        "policy_exempt": False,
        "build_artifact_required": False,
        "has_pod_assignment": has_assignment,
        "logicnode_count": len(logicnodes),
    }


async def _ensure_verified_build_artifact(
    *,
    settings: Settings,
    mission: MissionRecord,
) -> MissionRecord:
    if not build_artifact_support.mission_requires_build_artifact(mission.metadata):
        return mission

    artifact_record = build_artifact_support.build_source_bundle_artifact(
        mission_id=mission.mission_id,
        requested_target_language=mission.requested_target_language,
        metadata=mission.metadata if isinstance(mission.metadata, dict) else {},
    )
    await asyncio.to_thread(
        storage.upsert_build_artifact,
        settings,
        mission.mission_id,
        artifact_record["artifact_id"],
        artifact_record["artifact_type"],
        artifact_record["stage"],
        artifact_record["status"],
        artifact_record["storage_backend"],
        artifact_record["storage_ref"],
        artifact_record["digest_sha256"],
        artifact_record["size_bytes"],
        artifact_record["manifest"],
        artifact_record["verification"],
        artifact_record["build_log"],
        artifact_record["artifact_text"],
        artifact_record["created_at"],
    )

    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    selected_agent_id = str(
        metadata.get("selected_agent_id")
        or metadata.get("assigned_specialist_agent_id")
        or CEO_AGENT_ID
    ).strip()
    build_artifact_support.record_build_artifact_metadata(
        metadata,
        agent_id=selected_agent_id or CEO_AGENT_ID,
        artifact_record=artifact_record,
    )
    updated = await asyncio.to_thread(
        storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission


async def emit_state_event(
    settings: Settings,
    validator: EnvelopeValidator,
    redis_client: Any,
    mission: MissionRecord,
    event_type: str,
) -> None:
    envelope = validator.build_state_envelope(mission, event_type)
    payload = {
        "mission_id": mission.mission_id,
        "state": mission.state.value,
        "event_type": event_type,
        "requested_target_language": mission.requested_target_language,
        "created_at": (
            mission.created_at.isoformat()
            if isinstance(mission.created_at, datetime)
            else str(mission.created_at)
        ),
    }
    payload.update(_state_event_agent_routing(mission, event_type))
    fields = inject_stream_trace_fields(
        {
            "envelope": json.dumps(envelope),
            "payload": json.dumps(payload),
            # Legacy compatibility fields.
            "event_type": event_type,
            "mission_id": mission.mission_id,
            "state": mission.state.value,
            "created_at": (
                mission.created_at.isoformat()
                if isinstance(mission.created_at, datetime)
                else str(mission.created_at)
            ),
        }
    )
    await redis_client.xadd(
        settings.state_stream,
        fields,
        maxlen=settings.max_stream_len,
        approximate=True,
    )


async def _emit_running_phase_checkpoints(
    *,
    app: FastAPI,
    settings: Settings,
    validator: EnvelopeValidator,
    mission: MissionRecord,
) -> None:
    for event_type in RUNNING_PHASE_CHECKPOINT_EVENTS:
        try:
            await asyncio.to_thread(
                storage.insert_mission_event,
                settings,
                mission.mission_id,
                MissionState.running,
                MissionState.running,
                event_type,
            )
        except Exception as exc:
            LOGGER.warning(
                "failed to persist running checkpoint %s for mission %s: %s",
                event_type,
                mission.mission_id,
                exc,
                exc_info=True,
            )
            continue

        redis_ready = bool(getattr(app.state, "redis_ready", False))
        redis_client = getattr(app.state, "redis", None)
        if not redis_ready or redis_client is None:
            continue

        try:
            await emit_state_event(
                settings=settings,
                validator=validator,
                redis_client=redis_client,
                mission=mission,
                event_type=event_type,
            )
        except Exception as exc:
            LOGGER.warning(
                "failed to emit running checkpoint %s for mission %s: %s",
                event_type,
                mission.mission_id,
                exc,
                exc_info=True,
            )


async def ensure_consumer_group(settings: Settings, redis_client: Any) -> None:
    try:
        await redis_client.xgroup_create(
            settings.intake_stream,
            settings.consumer_group,
            id="0",
            mkstream=True,
        )
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


def _owned_consumer_groups(settings: Settings) -> tuple[tuple[str, str], ...]:
    """Stream/consumer-group pairs the orchestrator owns and is responsible for reaping.

    DLQ streams (``factory:dlq:*``) are intentionally excluded — they are
    unidirectional and have no consumer groups to reap.
    """
    return ((settings.intake_stream, settings.consumer_group),)


def _consumer_field(consumer: Any, key: str, default: Any) -> Any:
    if isinstance(consumer, dict):
        if key in consumer:
            return consumer[key]
        return consumer.get(key.encode(), default)
    return default


async def _reap_group(
    settings: Settings,
    redis_client: Any,
    stream: str,
    group: str,
) -> None:
    try:
        consumers = await redis_client.xinfo_consumers(stream, group)
    except ResponseError as exc:
        # Group/stream may not exist yet (e.g. before first intake); nothing to reap.
        if "NOGROUP" in str(exc) or "no such key" in str(exc).lower():
            return
        raise

    current_consumer = settings.consumer_name
    for consumer in consumers or []:
        name = _consumer_field(consumer, "name", "")
        if isinstance(name, bytes):
            name = name.decode()
        name = str(name)
        idle = int(_consumer_field(consumer, "idle", 0) or 0)
        pending = int(_consumer_field(consumer, "pending", 0) or 0)

        if idle <= settings.stale_consumer_idle_ms:
            continue
        if name == current_consumer:
            # Never reap the consumer this process is actively using.
            continue

        if pending > 0:
            # Reassign the dead consumer's pending entries to the live consumer so
            # they get reprocessed, then drop the stale consumer.
            try:
                await redis_client.xautoclaim(
                    stream,
                    group,
                    current_consumer,
                    min_idle_time=settings.stale_consumer_idle_ms,
                    start_id="0-0",
                )
            except ResponseError as exc:
                LOGGER.warning(
                    "xautoclaim failed for stale consumer %s on %s/%s: %s",
                    name,
                    stream,
                    group,
                    exc,
                )
                continue

        try:
            await redis_client.xgroup_delconsumer(stream, group, name)
        except ResponseError as exc:
            LOGGER.warning(
                "failed to delete stale consumer %s on %s/%s: %s",
                name,
                stream,
                group,
                exc,
            )
            continue

        LOGGER.info(
            "reaped stale consumer %s on %s/%s (idle=%dms, pending=%d)",
            name,
            stream,
            group,
            idle,
            pending,
        )


async def reap_stale_consumers(settings: Settings, redis_client: Any) -> None:
    """Remove dead consumers that accumulate across container restarts.

    Each restart with a hostname-derived consumer name leaves a stale consumer
    in the PEL. This sweeps groups the orchestrator owns, reassigning any
    pending entries via XAUTOCLAIM before deleting the stale consumer.
    """
    for stream, group in _owned_consumer_groups(settings):
        try:
            await _reap_group(settings, redis_client, stream, group)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            LOGGER.warning(
                "stale-consumer reap failed for %s/%s: %s",
                stream,
                group,
                exc,
                exc_info=True,
            )


async def stale_consumer_reap_loop(app: FastAPI) -> None:
    settings: Settings = app.state.settings
    while True:
        redis_ready = bool(getattr(app.state, "redis_ready", False))
        redis_client = getattr(app.state, "redis", None)
        if redis_ready and redis_client is not None:
            try:
                await reap_stale_consumers(settings, redis_client)
            except asyncio.CancelledError:
                raise
            except Exception:
                LOGGER.exception("stale consumer reap iteration failed")
        await asyncio.sleep(settings.stale_consumer_reap_interval_seconds)


async def _write_intake_dlq(
    settings: Settings,
    redis_client: Any,
    entry_id: str,
    fields: dict[str, Any],
    error: str,
) -> None:
    await redis_client.xadd(
        settings.intake_dlq_stream,
        {
            "error": error,
            "entry_id": entry_id,
            "envelope": fields.get("envelope", ""),
            "payload": scrub_intake_payload_raw(str(fields.get("payload", ""))),
            "ts": datetime.now(UTC).isoformat(),
        },
        maxlen=settings.intake_dlq_max_len,
        approximate=True,
    )


async def _handle_intake_entry(
    app: FastAPI,
    settings: Settings,
    validator: EnvelopeValidator,
    redis_client: Any,
    entry_id: str,
    fields: dict[str, Any],
) -> None:
    acknowledge = False
    with start_linked_span(
        "orchestrator.intake_entry",
        carrier=extract_stream_trace_carrier(fields),
        attributes={"stream.entry_id": str(entry_id)},
    ):
        try:
            payload_json = json.loads(fields.get("payload", "{}"))
            validator.parse_intake_envelope(fields, payload_json)
            intake_metadata, intake_vault = split_vault(_normalize_metadata(payload_json.get("metadata")))
            await store_vault(redis_client, payload_json["mission_id"], intake_vault)
            existing = await asyncio.to_thread(storage.fetch_mission, settings, payload_json["mission_id"])
            if existing is not None:
                if existing.state == MissionState.queued:
                    start_lifecycle_task(app, existing.mission_id)
                acknowledge = True
            else:
                raw_created = payload_json.get("created_at")
                created_dt = (
                    raw_created if isinstance(raw_created, datetime)
                    else datetime.fromisoformat(str(raw_created).replace("Z", "+00:00"))
                    if raw_created else datetime.now(UTC)
                )
                mission = MissionRecord(
                    mission_id=payload_json["mission_id"],
                    prompt=payload_json["prompt"],
                    requested_target_language=payload_json.get("requested_target_language"),
                    metadata=intake_metadata,
                    state=MissionState.queued,
                    created_at=created_dt,
                )
                if await asyncio.to_thread(storage.persist_intake_mission, settings, mission, entry_id):
                    try:
                        await emit_state_event(
                            settings=settings, validator=validator, redis_client=redis_client,
                            mission=mission, event_type="MISSION_QUEUED",
                        )
                    except Exception as exc:
                        LOGGER.warning("failed to emit queued event for mission %s: %s", mission.mission_id, exc, exc_info=True)
                start_lifecycle_task(app, mission.mission_id)
                acknowledge = True
        except (json.JSONDecodeError, ValidationError, ProtocolValidationError, KeyError, ValueError) as exc:
            LOGGER.warning("discarding invalid intake event %s: %s", entry_id, exc)
            await _write_intake_dlq(settings, redis_client, entry_id, fields, str(exc))
            acknowledge = True
    if acknowledge:
        await redis_client.xack(settings.intake_stream, settings.consumer_group, entry_id)


async def _intake_delivery_count(redis_client: Any, settings: Settings, entry_id: str) -> int:
    xpending_range = getattr(redis_client, "xpending_range", None)
    if not callable(xpending_range):
        return 1
    try:
        items = await xpending_range(
            name=settings.intake_stream, groupname=settings.consumer_group,
            min=entry_id, max=entry_id, count=1,
        )
    except asyncio.CancelledError:
        raise
    except Exception:
        return 1
    if not items or not isinstance(items[0], dict):
        return 1
    raw = items[0].get("times_delivered") or items[0].get(b"times_delivered") or 1
    try:
        return max(1, int(raw))
    except (TypeError, ValueError):
        return 1


async def _reclaim_intake_pel(
    app: FastAPI, settings: Settings, validator: EnvelopeValidator, redis_client: Any, start_id: str,
) -> str:
    if not callable(getattr(redis_client, "xautoclaim", None)):
        return "0-0"
    max_deliveries = max(1, int(os.getenv("INTAKE_MAX_DELIVERIES", "5")))
    try:
        reclaimed = await redis_client.xautoclaim(
            name=settings.intake_stream, groupname=settings.consumer_group,
            consumername=settings.consumer_name,
            min_idle_time=max(1000, int(settings.stale_consumer_idle_ms)),
            start_id=start_id or "0-0", count=20,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        LOGGER.debug("intake xautoclaim skipped: %s", exc)
        return "0-0"
    raw_cursor = reclaimed[0] if isinstance(reclaimed, (list, tuple)) and reclaimed else "0-0"
    next_cursor = raw_cursor.decode("utf-8", errors="replace") if isinstance(raw_cursor, bytes) else str(raw_cursor or "0-0")
    entries = reclaimed[1] if isinstance(reclaimed, (list, tuple)) and len(reclaimed) >= 2 else []
    for entry in entries or []:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2 or not isinstance(entry[1], dict):
            continue
        entry_id, fields = str(entry[0]), entry[1]
        deliveries = await _intake_delivery_count(redis_client, settings, entry_id)
        if deliveries >= max_deliveries:
            LOGGER.warning("dead-lettering poison intake entry %s after %d deliveries", entry_id, deliveries)
            await _write_intake_dlq(settings, redis_client, entry_id, fields, f"max_deliveries_exceeded:{deliveries}")
            await redis_client.xack(settings.intake_stream, settings.consumer_group, entry_id)
            continue
        await _handle_intake_entry(app, settings, validator, redis_client, entry_id, fields)
    return next_cursor or "0-0"


async def _read_intake_batch(
    redis_client: Any, settings: Settings, *, pending_drained: bool = False,
) -> tuple[list[Any], bool]:
    """Single-pass PEL ``"0"`` drain followed by blocking ``">"`` reads."""
    if not pending_drained:
        streams = await redis_client.xreadgroup(
            groupname=settings.consumer_group, consumername=settings.consumer_name,
            streams={settings.intake_stream: "0"}, count=20,
        )
        pending_drained = True
        if any(entries for _, entries in streams or []):
            return list(streams), pending_drained
    streams = await redis_client.xreadgroup(
        groupname=settings.consumer_group, consumername=settings.consumer_name,
        streams={settings.intake_stream: ">"}, count=20, block=5000,
    )
    return (list(streams) if any(entries for _, entries in streams or []) else []), pending_drained


async def consume_intake_stream(app: FastAPI) -> None:
    settings: Settings = app.state.settings
    validator: EnvelopeValidator = app.state.envelope_validator
    redis_client = app.state.redis
    pending_drained = False
    reclaim_cursor = "0-0"
    last_reclaim_at = time.monotonic()
    while True:
        try:
            now = time.monotonic()
            if (now - last_reclaim_at) >= 30.0:
                last_reclaim_at = now
                reclaim_cursor = await _reclaim_intake_pel(
                    app, settings, validator, redis_client, reclaim_cursor
                )
            streams, pending_drained = await _read_intake_batch(
                redis_client, settings, pending_drained=pending_drained
            )
            for _, entries in streams:
                for entry_id, fields in entries:
                    await _handle_intake_entry(app, settings, validator, redis_client, entry_id, fields)
        except asyncio.CancelledError:
            raise
        except ResponseError as exc:
            if "NOGROUP" in str(exc):
                LOGGER.warning("intake stream group %s missing for %s; recreating", settings.consumer_group, settings.intake_stream)
                await ensure_consumer_group(settings, redis_client)
                app.state.redis_ready = True
            else:
                LOGGER.warning("intake stream ResponseError; backing off: %s", exc)
                await asyncio.sleep(1.0)
            pending_drained = False
        except RedisTimeoutError as exc:
            LOGGER.debug("intake stream read timed out while idle: %s", exc)
            app.state.redis_ready = True
        except Exception:
            app.state.redis_ready = False
            pending_drained = False
            LOGGER.exception("intake consumer loop failed; retrying")
            await asyncio.sleep(1.0)


def start_lifecycle_task(app: FastAPI, mission_id: str) -> None:
    settings: Settings = app.state.settings
    if not settings.auto_transition_enabled:
        return

    lifecycle_tasks = app.state.lifecycle_tasks
    task = lifecycle_tasks.get(mission_id)
    if task is not None and not task.done():
        return

    new_task = asyncio.create_task(run_owned_lifecycle(app, mission_id, advance_mission_lifecycle))
    lifecycle_tasks[mission_id] = new_task

    def _cleanup(done_task: asyncio.Task[Any]) -> None:
        if lifecycle_tasks.get(mission_id) is done_task:
            lifecycle_tasks.pop(mission_id, None)
        is_done = getattr(done_task, "done", None)
        is_cancelled = getattr(done_task, "cancelled", None)
        get_exception = getattr(done_task, "exception", None)
        if (
            (not callable(is_done) or is_done())
            and callable(is_cancelled)
            and not is_cancelled()
            and callable(get_exception)
        ):
            exc = get_exception()
            if exc is not None:
                LOGGER.error(
                    "lifecycle task crashed for mission %s",
                    mission_id,
                    exc_info=exc,
                )

    new_task.add_done_callback(_cleanup)


async def advance_mission_lifecycle(app: FastAPI, mission_id: str) -> None:
    from . import storage
    from .llm_delegation import config as llm_config
    from .llm_delegation import current_mission_id, current_settings
    from .llm_delegation.config import current_vault_secrets

    settings: Settings = app.state.settings
    with mission_log_context(mission_id):
        token_mid = current_mission_id.set(mission_id)
        token_set = current_settings.set(settings)
        mission: MissionRecord | None = None
        try:
            mission = await asyncio.to_thread(storage.fetch_mission, settings, mission_id)
        except Exception as exc:
            LOGGER.debug("preflight fetch_mission failed for %s: %s", mission_id, exc)

        vault_secrets: dict[str, Any] = {}
        try:
            vault_secrets = await load_vault(getattr(app.state, "redis", None), mission_id)
            if not vault_secrets and mission and isinstance(mission.metadata, dict):
                if isinstance(mission.metadata.get("vault"), dict):
                    vault_secrets = mission.metadata["vault"]
        except Exception as exc:
            LOGGER.warning(
                "Failed to fetch mission vault secrets for %s: %s",
                mission_id,
                exc,
                exc_info=True,
            )

        token_vault = current_vault_secrets.set(vault_secrets)
        cls_var = getattr(llm_config, "current_data_classification", None)
        token_cls = (
            cls_var.set(resolve_mission_data_classification(mission))
            if cls_var is not None
            else None
        )
        try:
            engine = get_lifecycle_engine(settings)
            await engine.advance(app, mission_id)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            LOGGER.exception(
                "Unhandled lifecycle failure for mission %s: %s",
                mission_id,
                exc,
            )
            await publish_terminal_mission_marker(getattr(app.state, "redis", None), mission_id)
            await delete_mission_vault(getattr(app.state, "redis", None), mission_id)
            try:
                current = await asyncio.to_thread(storage.fetch_mission, settings, mission_id)
                if current is not None and current.state not in {
                    MissionState.complete,
                    MissionState.failed,
                }:
                    fail_meta = (
                        dict(current.metadata) if isinstance(current.metadata, dict) else {}
                    )
                    fail_meta["failure_reason"] = f"Lifecycle crashed: {type(exc).__name__}: {exc}"
                    await asyncio.to_thread(
                        storage.update_mission_metadata,
                        settings,
                        mission_id,
                        fail_meta,
                    )
                    await asyncio.to_thread(
                        storage.transition_mission_state,
                        settings,
                        mission_id,
                        current.state,
                        MissionState.failed,
                        "MISSION_FAILED",
                    )
            except Exception as persist_exc:  # noqa: BLE001
                LOGGER.warning(
                    "Could not transition crashed mission %s to FAILED: %s",
                    mission_id,
                    persist_exc,
                    exc_info=True,
                )
        finally:
            await cleanup_terminal_mission_runtime(app, settings, mission_id)
            if cls_var is not None and token_cls is not None:
                cls_var.reset(token_cls)
            current_mission_id.reset(token_mid)
            current_settings.reset(token_set)
            current_vault_secrets.reset(token_vault)


async def migrate_legacy_vaults(settings: Settings, redis_client: Any) -> int:
    """Move provider keys out of Postgres into the Redis vault store, then scrub the rows.

    A row is scrubbed only after its keys are safely in Redis, so an in-flight mission
    never loses its credentials.
    """
    legacy = await asyncio.to_thread(storage.list_legacy_vaults, settings)
    moved: list[str] = []
    for mission_id, vault in legacy:
        _, secrets = split_vault({"vault": vault})
        if not secrets or await store_vault(redis_client, mission_id, secrets):
            moved.append(mission_id)
    scrubbed = await asyncio.to_thread(storage.scrub_mission_vaults, settings, moved)
    if scrubbed:
        LOGGER.info("scrubbed provider keys from %d mission row(s)", scrubbed)
    return scrubbed


async def _start_intake_consumer_if_ready(app: FastAPI, settings: Settings, redis_client: Any) -> None:
    try:
        await ensure_consumer_group(settings, redis_client)
        try:
            await reap_stale_consumers(settings, redis_client)
        except Exception:
            LOGGER.exception("startup stale-consumer reap failed")
        try:
            await migrate_legacy_vaults(settings, redis_client)
        except Exception:
            LOGGER.exception("legacy mission vault migration failed")
        app.state.consumer_task = asyncio.create_task(consume_intake_stream(app))
    except Exception:
        LOGGER.exception("ensure_runtime_ready failed to start intake consumer")
        app.state.consumer_task = None


async def ensure_runtime_ready(app: FastAPI) -> tuple[bool, bool]:
    settings: Settings = app.state.settings
    protocol_ready = bool(getattr(app.state, "protocol_ready", False))
    lock = getattr(app.state, "startup_lock", None) or asyncio.Lock()
    app.state.startup_lock = lock
    for attr, default in (("lifecycle_tasks", {}), ("redis_ready", False), ("db_ready", False)):
        if getattr(app.state, attr, None) is None:
            setattr(app.state, attr, default)

    async with lock:
        redis_client = getattr(app.state, "redis", None)
        redis_ready = bool(getattr(app.state, "redis_ready", False))
        db_ready = bool(getattr(app.state, "db_ready", False))
        if redis is not None and redis_client is None:
            redis_client = redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=5.0, socket_timeout=15.0)
            app.state.redis = redis_client
        if redis_client is not None and not redis_ready:
            try:
                redis_ready = bool(await redis_client.ping())
            except Exception as exc:
                LOGGER.warning(
                    "ensure_runtime_ready redis ping failed: %s", exc, exc_info=True
                )
                redis_ready = False
            app.state.redis_ready = redis_ready
        if not db_ready:
            try:
                await asyncio.to_thread(storage.ensure_db_schema, settings)
                db_ready = True
            except Exception as exc:
                LOGGER.warning(
                    "ensure_runtime_ready db schema check failed: %s",
                    exc,
                    exc_info=True,
                )
                db_ready = False
            app.state.db_ready = db_ready
        consumer_task = getattr(app.state, "consumer_task", None)
        consumer_running = consumer_task is not None and not consumer_task.done()
        if protocol_ready and redis_ready and db_ready and not consumer_running and redis_client is not None:
            await _start_intake_consumer_if_ready(app, settings, redis_client)
        return redis_ready, db_ready


async def runtime_self_heal_loop(app: FastAPI) -> None:
    while True:
        try:
            await ensure_runtime_ready(app)
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception("runtime self-heal iteration failed")
        await asyncio.sleep(2.0)
