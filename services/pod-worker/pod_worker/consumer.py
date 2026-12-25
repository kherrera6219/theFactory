"""Redis Streams consumer, PEL reclaim, and heartbeat background loops for Pod Workers."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from typing import Any

import redis.asyncio as redis
from fastapi import FastAPI

from shared_runtime.protocol import ProtocolValidationError

LOGGER = logging.getLogger("pod_worker.main")


def _worker_main() -> Any:
    module = sys.modules.get("pod_worker.main")
    if module is not None:
        return module
    from pod_worker import main as worker_main

    return worker_main


async def process_state_entry(
    redis_client: redis.Redis,
    app: FastAPI,
    entry_id: str,
    fields: dict[str, Any],
) -> None:
    """Validate, dispatch, and acknowledge or dead-letter a single state-stream entry."""
    wm = _worker_main()
    acknowledge = False
    started = time.perf_counter()
    agent_id = "UNKNOWN"
    try:
        envelope_raw = fields.get("envelope")
        payload_raw = fields.get("payload")
        if not envelope_raw or not payload_raw:
            raise ProtocolValidationError("missing envelope or payload")

        envelope = json.loads(envelope_raw)
        wm._validate_envelope(envelope)
        payload = json.loads(payload_raw)
        agent_id = wm._agent_id_from_payload(payload) or "UNKNOWN"
        event_type = str(payload.get("event_type", ""))
        if event_type == "MISSION_POD_MANAGER_ASSIGNED":
            await wm._handle_pod_manager_assignment(redis_client, payload)
            app.state.processed += 1
            wm.TASKS_PROCESSED.labels(pod_name=wm.POD_NAME, agent_id=agent_id).inc()
        elif event_type == "MISSION_RUNNING":
            await wm._handle_running_mission(redis_client, payload)
            app.state.processed += 1
            wm.TASKS_PROCESSED.labels(pod_name=wm.POD_NAME, agent_id=agent_id).inc()
        elif event_type == "MISSION_PARTITION_READY":
            await wm._handle_partition_ready(redis_client, payload)
            app.state.processed += 1
            wm.TASKS_PROCESSED.labels(pod_name=wm.POD_NAME, agent_id=agent_id).inc()
        acknowledge = True
    except (ProtocolValidationError, json.JSONDecodeError, KeyError, TypeError) as exc:
        app.state.errors += 1
        wm.TASKS_FAILED.labels(pod_name=wm.POD_NAME, agent_id="UNKNOWN").inc()
        LOGGER.warning("discarding invalid state event %s: %s", entry_id, exc)
        acknowledge = await wm._write_dlq(redis_client, entry_id, fields, str(exc))
    except Exception as exc:
        app.state.errors += 1
        wm.TASKS_FAILED.labels(pod_name=wm.POD_NAME, agent_id="UNKNOWN").inc()
        LOGGER.warning("failed to process state event %s: %s", entry_id, exc)
        acknowledge = await wm._write_dlq(redis_client, entry_id, fields, str(exc))
    finally:
        wm.TASK_LATENCY_SECONDS.labels(
            pod_name=wm.POD_NAME,
            agent_id=agent_id,
        ).observe(time.perf_counter() - started)
        if acknowledge:
            await redis_client.xack(wm.STATE_STREAM, wm.CONSUMER_GROUP, entry_id)


async def reclaim_pending_entries(redis_client: Any, app: FastAPI) -> None:
    """Reclaim stale PEL entries via XAUTOCLAIM so failed DLQ writes do not strand messages."""
    wm = _worker_main()
    if not callable(getattr(redis_client, "xautoclaim", None)):
        return
    try:
        reclaimed = await redis_client.xautoclaim(
            name=wm.STATE_STREAM,
            groupname=wm.CONSUMER_GROUP,
            consumername=wm.CONSUMER_NAME,
            min_idle_time=wm.POD_WORKER_PEL_IDLE_MS,
            start_id="0-0",
            count=10,
        )
    except Exception as exc:
        LOGGER.debug("pod-worker xautoclaim skipped: %s", exc)
        return
    entries = reclaimed[1] if isinstance(reclaimed, (list, tuple)) and len(reclaimed) >= 2 else []
    for entry in entries or []:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        raw_entry_id, raw_fields = entry
        if not isinstance(raw_fields, dict):
            continue
        await wm._process_state_entry(redis_client, app, str(raw_entry_id), raw_fields)


async def consumer_loop(app: FastAPI) -> None:
    """Continuously read and process mission state-stream events for this pod worker."""
    wm = _worker_main()
    redis_client: redis.Redis = app.state.redis
    last_reclaim_at = 0.0
    while True:
        now = time.monotonic()
        if (now - last_reclaim_at) >= 30.0:
            last_reclaim_at = now
            await wm._reclaim_pending_entries(redis_client, app)
        try:
            records = await redis_client.xreadgroup(
                groupname=wm.CONSUMER_GROUP,
                consumername=wm.CONSUMER_NAME,
                streams={wm.STATE_STREAM: ">"},
                count=20,
                block=5000,
            )
        except asyncio.CancelledError:
            raise
        except wm.ResponseError as exc:
            if "NOGROUP" in str(exc):
                LOGGER.warning(
                    "state stream group %s missing for %s; recreating",
                    wm.CONSUMER_GROUP,
                    wm.STATE_STREAM,
                )
                await wm._ensure_group(redis_client)
                continue
            raise
        if not isinstance(records, (list, tuple)):
            continue

        for stream_record in records:
            if not isinstance(stream_record, (list, tuple)) or len(stream_record) != 2:
                continue
            _, entries = stream_record
            if not isinstance(entries, (list, tuple)):
                continue
            for entry in entries:
                if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                    continue
                raw_entry_id, raw_fields = entry
                if not isinstance(raw_fields, dict):
                    continue
                await wm._process_state_entry(redis_client, app, str(raw_entry_id), raw_fields)


async def agent_heartbeat_loop(app: FastAPI) -> None:
    """Periodically publish IDLE heartbeats for all agents owned by this pod worker."""
    _ = app
    wm = _worker_main()
    while True:
        try:
            effective_agent_id = wm._effective_worker_agent_id()
            target_agent_ids = (
                [effective_agent_id]
                if effective_agent_id
                else wm._condensed_pod_agent_ids(wm.POD_NAME)
            )
            for aid in target_agent_ids:
                await wm._post_agent_heartbeat(
                    agent_id=aid,
                    mission_id=None,
                    state="IDLE",
                    queue_depth=0,
                    workload_pct=8,
                    metadata={
                        "binding": list(wm.AGENT_BINDINGS),
                        "supported_languages": sorted(wm.SUPPORTED_LANGUAGES),
                        "pod_mode": "dedicated" if effective_agent_id else "condensed",
                    },
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            LOGGER.warning("failed to emit pod worker heartbeat: %s", exc)
        await asyncio.sleep(wm.HEARTBEAT_INTERVAL_SECONDS)
