"""Helpers for orchestrator intake stream consumption, PEL reclamation, and DLQ handling.

Extracted from ``runtime.py`` to keep that module under the 1,000-line ceiling and
to ensure poison-pill delivery limits are enforced even during per-entry errors.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from shared_runtime.redis_stream_consumer import extract_stream_trace_carrier
from shared_runtime.tracing import start_linked_span

from .mission_vault import scrub_intake_payload_raw, split_vault, store_vault
from .models import MissionRecord, MissionState
from .protocol import EnvelopeValidator, ProtocolValidationError
from .settings import Settings

LOGGER = logging.getLogger(__name__)


def _max_intake_deliveries() -> int:
    return max(1, int(os.getenv("INTAKE_MAX_DELIVERIES", "5")))


async def write_intake_dlq(
    settings: Settings,
    redis_client: Any,
    entry_id: str,
    fields: dict[str, Any],
    error: str,
) -> None:
    """Append a rejected or poisoned intake entry to the intake DLQ stream."""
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


async def intake_delivery_count(
    redis_client: Any,
    settings: Settings,
    entry_id: str,
) -> int | None:
    """Return Redis ``times_delivered`` for *entry_id*, or ``None`` if Redis errored.

    Distinguishing a Redis error (``None``) from a healthy count of ``1`` prevents
    transient Redis failures from silently resetting poison-pill detection.
    """
    xpending_range = getattr(redis_client, "xpending_range", None)
    if not callable(xpending_range):
        return 1
    try:
        items = await xpending_range(
            name=settings.intake_stream,
            groupname=settings.consumer_group,
            min=entry_id,
            max=entry_id,
            count=1,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "intake xpending_range failed for %s on %s/%s: %s",
            entry_id,
            settings.intake_stream,
            settings.consumer_group,
            exc,
        )
        return None
    if not items or not isinstance(items[0], dict):
        return 1
    raw = items[0].get("times_delivered") or items[0].get(b"times_delivered") or 1
    try:
        return max(1, int(raw))
    except (TypeError, ValueError):
        LOGGER.warning("intake xpending_range returned non-numeric count %r for %s", raw, entry_id)
        return None


async def maybe_dead_letter_intake_entry(
    settings: Settings,
    redis_client: Any,
    entry_id: str,
    fields: dict[str, Any],
    *,
    write_dlq_fn: Callable[..., Awaitable[None]] = write_intake_dlq,
    delivery_count_fn: Callable[..., Awaitable[int | None]] = intake_delivery_count,
) -> bool:
    """Dead-letter and ACK *entry_id* if its delivery count hit ``INTAKE_MAX_DELIVERIES``."""
    max_deliveries = _max_intake_deliveries()
    deliveries = await delivery_count_fn(redis_client, settings, entry_id)
    if deliveries is None:
        return False
    if deliveries >= max_deliveries:
        LOGGER.warning(
            "dead-lettering poison intake entry %s after %d deliveries",
            entry_id,
            deliveries,
        )
        await write_dlq_fn(
            settings,
            redis_client,
            entry_id,
            fields,
            f"max_deliveries_exceeded:{deliveries}",
        )
        await redis_client.xack(settings.intake_stream, settings.consumer_group, entry_id)
        return True
    return False


async def _persist_and_start_mission(
    *,
    app: Any,
    settings: Settings,
    validator: EnvelopeValidator,
    redis_client: Any,
    storage_mod: Any,
    entry_id: str,
    payload_json: dict[str, Any],
    intake_metadata: dict[str, Any],
    emit_state_event_fn: Callable[..., Awaitable[None]],
    start_lifecycle_task_fn: Callable[[Any, str], None],
) -> None:
    existing = await asyncio.to_thread(storage_mod.fetch_mission, settings, payload_json["mission_id"])
    if existing is not None:
        if existing.state == MissionState.queued:
            start_lifecycle_task_fn(app, existing.mission_id)
        return
    raw_created = payload_json.get("created_at")
    created_dt = (
        raw_created
        if isinstance(raw_created, datetime)
        else datetime.fromisoformat(str(raw_created).replace("Z", "+00:00"))
        if raw_created
        else datetime.now(UTC)
    )
    mission = MissionRecord(
        mission_id=payload_json["mission_id"],
        prompt=payload_json["prompt"],
        requested_target_language=payload_json.get("requested_target_language"),
        metadata=intake_metadata,
        state=MissionState.queued,
        created_at=created_dt,
    )
    if await asyncio.to_thread(storage_mod.persist_intake_mission, settings, mission, entry_id):
        try:
            await emit_state_event_fn(
                settings=settings,
                validator=validator,
                redis_client=redis_client,
                mission=mission,
                event_type="MISSION_QUEUED",
            )
        except Exception as exc:
            LOGGER.warning(
                "failed to emit queued event for mission %s: %s",
                mission.mission_id,
                exc,
                exc_info=True,
            )
    start_lifecycle_task_fn(app, mission.mission_id)


async def handle_intake_entry(
    *,
    app: Any,
    settings: Settings,
    validator: EnvelopeValidator,
    redis_client: Any,
    entry_id: str,
    fields: dict[str, Any],
    storage_mod: Any,
    emit_state_event_fn: Callable[..., Awaitable[None]],
    start_lifecycle_task_fn: Callable[[Any, str], None],
    write_dlq_fn: Callable[..., Awaitable[None]] = write_intake_dlq,
    delivery_count_fn: Callable[..., Awaitable[int | None]] = intake_delivery_count,
    is_pending: bool = False,
) -> None:
    """Process one intake stream entry, enforcing max deliveries on pending entries."""
    if is_pending and await maybe_dead_letter_intake_entry(
        settings,
        redis_client,
        entry_id,
        fields,
        write_dlq_fn=write_dlq_fn,
        delivery_count_fn=delivery_count_fn,
    ):
        return

    acknowledge = False
    with start_linked_span(
        "orchestrator.intake_entry",
        carrier=extract_stream_trace_carrier(fields),
        attributes={"stream.entry_id": str(entry_id)},
    ):
        try:
            payload_json = json.loads(fields.get("payload", "{}"))
            validator.parse_intake_envelope(fields, payload_json)
            raw_meta = payload_json.get("metadata")
            normalized_meta = raw_meta if isinstance(raw_meta, dict) else {}
            intake_metadata, intake_vault = split_vault(normalized_meta)
            await store_vault(redis_client, payload_json["mission_id"], intake_vault)
            await _persist_and_start_mission(
                app=app,
                settings=settings,
                validator=validator,
                redis_client=redis_client,
                storage_mod=storage_mod,
                entry_id=entry_id,
                payload_json=payload_json,
                intake_metadata=intake_metadata,
                emit_state_event_fn=emit_state_event_fn,
                start_lifecycle_task_fn=start_lifecycle_task_fn,
            )
            acknowledge = True
        except (
            json.JSONDecodeError,
            ValidationError,
            ProtocolValidationError,
            KeyError,
            ValueError,
        ) as exc:
            LOGGER.warning("discarding invalid intake event %s: %s", entry_id, exc)
            await write_dlq_fn(settings, redis_client, entry_id, fields, str(exc))
            acknowledge = True
    if acknowledge:
        await redis_client.xack(settings.intake_stream, settings.consumer_group, entry_id)


async def reclaim_intake_pel(
    *,
    app: Any,
    settings: Settings,
    validator: EnvelopeValidator,
    redis_client: Any,
    start_id: str,
    handle_entry_fn: Callable[..., Awaitable[None]],
    write_dlq_fn: Callable[..., Awaitable[None]] = write_intake_dlq,
    delivery_count_fn: Callable[..., Awaitable[int | None]] = intake_delivery_count,
) -> str:
    """Reclaim idle PEL entries via ``XAUTOCLAIM`` without aborting on per-entry errors."""
    if not callable(getattr(redis_client, "xautoclaim", None)):
        return "0-0"
    try:
        reclaimed = await redis_client.xautoclaim(
            name=settings.intake_stream,
            groupname=settings.consumer_group,
            consumername=settings.consumer_name,
            min_idle_time=max(1000, int(settings.stale_consumer_idle_ms)),
            start_id=start_id or "0-0",
            count=20,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        LOGGER.debug("intake xautoclaim skipped: %s", exc)
        return "0-0"
    raw_cursor = reclaimed[0] if isinstance(reclaimed, (list, tuple)) and reclaimed else "0-0"
    next_cursor = (
        raw_cursor.decode("utf-8", errors="replace")
        if isinstance(raw_cursor, bytes)
        else str(raw_cursor or "0-0")
    )
    entries = reclaimed[1] if isinstance(reclaimed, (list, tuple)) and len(reclaimed) >= 2 else []
    for entry in entries or []:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2 or not isinstance(entry[1], dict):
            continue
        entry_id, fields = str(entry[0]), entry[1]
        try:
            if await maybe_dead_letter_intake_entry(
                settings,
                redis_client,
                entry_id,
                fields,
                write_dlq_fn=write_dlq_fn,
                delivery_count_fn=delivery_count_fn,
            ):
                continue
            await handle_entry_fn(app, settings, validator, redis_client, entry_id, fields)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning(
                "intake reclaimed entry %s failed; continuing batch: %s",
                entry_id,
                exc,
                exc_info=True,
            )
    return next_cursor or "0-0"
