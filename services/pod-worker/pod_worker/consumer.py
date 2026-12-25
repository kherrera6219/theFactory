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
from shared_runtime.structured_logging import mission_log_context

try:
    from redis.exceptions import ResponseError as RedisResponseError
    from redis.exceptions import TimeoutError as RedisTimeoutError
except ModuleNotFoundError:  # pragma: no cover

    class RedisTimeoutError(Exception):  # type: ignore[no-redef]
        pass

    class RedisResponseError(Exception):  # type: ignore[no-redef]
        pass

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
) -> bool:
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
        mission_id = payload.get("mission_id") if isinstance(payload, dict) else None
        event_type = str(payload.get("event_type", ""))
        with mission_log_context(str(mission_id) if mission_id else None):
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
            try:
                await redis_client.xack(wm.STATE_STREAM, wm.CONSUMER_GROUP, entry_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                LOGGER.exception(
                    "pod-worker xack failed for stream=%s entry=%s",
                    wm.STATE_STREAM,
                    entry_id,
                )
    return acknowledge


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


async def _handle_stream_response_error(
    wm: Any,
    redis_client: redis.Redis,
    exc: Exception,
) -> None:
    if "NOGROUP" in str(exc):
        LOGGER.warning(
            "state stream group %s missing for %s; recreating",
            wm.CONSUMER_GROUP,
            wm.STATE_STREAM,
        )
        try:
            await wm._ensure_group(redis_client)
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception("pod-worker failed to recreate consumer group")
            await asyncio.sleep(1.0)
        return
    LOGGER.exception("pod-worker xreadgroup response error; backing off")
    await asyncio.sleep(1.0)


async def _read_stream_batch(
    wm: Any,
    redis_client: redis.Redis,
    *,
    pending_drained: bool,
) -> tuple[Any, bool, bool, bool]:
    drained_pass = False
    try:
        records = None
        if not pending_drained:
            records = await redis_client.xreadgroup(
                groupname=wm.CONSUMER_GROUP,
                consumername=wm.CONSUMER_NAME,
                streams={wm.STATE_STREAM: "0"},
                count=20,
            )
            pending_drained = True
            if any(
                item[1]
                for item in (records or ())
                if isinstance(item, (list, tuple)) and len(item) == 2
            ):
                drained_pass = True
            else:
                records = None
        if records is None:
            records = await redis_client.xreadgroup(
                groupname=wm.CONSUMER_GROUP,
                consumername=wm.CONSUMER_NAME,
                streams={wm.STATE_STREAM: ">"},
                count=20,
                block=5000,
            )
        return records, pending_drained, drained_pass, False
    except asyncio.CancelledError:
        raise
    except RedisTimeoutError:
        return None, pending_drained, False, True
    except (wm.ResponseError, RedisResponseError) as exc:
        await _handle_stream_response_error(wm, redis_client, exc)
        return None, False, False, True
    except (ConnectionError, TimeoutError, OSError, Exception):
        LOGGER.exception("pod-worker xreadgroup failed; backing off")
        await asyncio.sleep(1.0)
        return None, False, False, True


def _iter_stream_entries(records: Any):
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
            if isinstance(raw_fields, dict):
                yield str(raw_entry_id), raw_fields


async def _process_stream_records(
    wm: Any,
    redis_client: redis.Redis,
    app: FastAPI,
    records: Any,
    *,
    drained_pass: bool,
) -> bool:
    had_pending_failure = False
    for entry_id, fields in _iter_stream_entries(records):
        processed_ok = await wm._process_state_entry(redis_client, app, entry_id, fields)
        if drained_pass and processed_ok is False:
            had_pending_failure = True
    return had_pending_failure


async def consumer_loop(app: FastAPI) -> None:
    """Continuously read and process mission state-stream events for this pod worker."""
    wm = _worker_main()
    redis_client: redis.Redis = app.state.redis
    pending_drained = False
    last_reclaim_at = 0.0
    while True:
        now = time.monotonic()
        if (now - last_reclaim_at) >= 30.0:
            last_reclaim_at = now
            await wm._reclaim_pending_entries(redis_client, app)
        records, pending_drained, drained_pass, should_continue = await _read_stream_batch(
            wm,
            redis_client,
            pending_drained=pending_drained,
        )
        if should_continue or not isinstance(records, (list, tuple)):
            continue
        had_pending_failure = await _process_stream_records(
            wm,
            redis_client,
            app,
            records,
            drained_pass=drained_pass,
        )
        if drained_pass and had_pending_failure:
            await asyncio.sleep(1.0)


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
