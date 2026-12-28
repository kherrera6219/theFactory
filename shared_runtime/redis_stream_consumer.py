"""Shared Redis Streams consumer-group helpers and jittered backoff utilities.

Centralizes the resilient stream-consumption pattern used across workers:
- full-jitter exponential backoff (:func:`compute_backoff_with_jitter`)
- idempotent consumer-group creation (:func:`ensure_consumer_group`)
- stale PEL reclamation via ``XAUTOCLAIM`` (:func:`reclaim_stale_entries`)
- single-pass ``"0"`` PEL drain followed by blocking ``">"`` reads
  (:func:`read_stream_batch_once`)
- ``NOGROUP`` recovery and error backoff (:func:`handle_stream_response_error`)
- validated stream-record iteration (:func:`iter_stream_entries`)
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable, Iterator, Mapping
from typing import Any

from shared_runtime.tracing import extract_trace_headers, inject_trace_headers

LOGGER = logging.getLogger(__name__)
_TRACE_HEADER_NAMES: frozenset[str] = frozenset({"traceparent", "tracestate"})


def _decode_stream_text(value: Any) -> str | None:
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", errors="replace")
    if isinstance(value, str):
        return value
    return None


def inject_stream_trace_fields(
    fields: dict[str, str],
    *,
    fallback_traceparent: str | None = None,
) -> dict[str, str]:
    """Return a copy of stream ``fields`` enriched with W3C Trace Context headers."""
    return inject_trace_headers(dict(fields), fallback_traceparent=fallback_traceparent)


def extract_stream_trace_carrier(fields: Mapping[Any, Any] | None) -> dict[str, str]:
    """Decode Redis Stream ``bytes``/``str`` fields and extract W3C trace headers."""
    if not isinstance(fields, Mapping):
        return {}
    normalized: dict[str, str] = {}
    for raw_key, raw_value in fields.items():
        key = _decode_stream_text(raw_key)
        if key is None or key.lower() not in _TRACE_HEADER_NAMES:
            continue
        value = _decode_stream_text(raw_value)
        if value is not None:
            normalized[key] = value
    return extract_trace_headers(normalized)


def compute_backoff_with_jitter(
    attempt: int,
    base: float = 0.5,
    cap: float = 30.0,
) -> float:
    """Return a full-jitter exponential backoff delay in ``[0, min(cap, base * 2**attempt)]``.

    Negative ``attempt`` values are clamped to ``0``, negative ``base``/``cap``
    values are clamped to ``0.0``.
    """
    safe_cap = max(0.0, float(cap))
    safe_base = max(0.0, float(base))
    safe_attempt = max(0, int(attempt))
    upper = min(safe_cap, safe_base * (2**safe_attempt))
    if upper <= 0.0:
        return 0.0
    return random.uniform(0.0, upper)


async def ensure_consumer_group(
    redis_client: Any,
    *,
    stream: str,
    group: str,
    start_id: str = "0",
    mkstream: bool = True,
    response_error_types: tuple[type[BaseException], ...] = (),
) -> None:
    """Create a Redis Streams consumer group if it does not already exist.

    Suppresses ``BUSYGROUP`` errors while propagating any other error.
    """
    catch_types: tuple[type[BaseException], ...] = response_error_types
    if not catch_types:
        try:
            from redis.exceptions import ResponseError

            catch_types = (ResponseError,)
        except ModuleNotFoundError:  # pragma: no cover
            catch_types = (Exception,)
    try:
        await redis_client.xgroup_create(
            name=stream,
            groupname=group,
            id=start_id,
            mkstream=mkstream,
        )
    except catch_types as exc:
        if "BUSYGROUP" not in str(exc):
            raise


def iter_stream_entries(records: Any) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield ``(entry_id, fields)`` pairs from validated ``XREADGROUP`` responses."""
    if not isinstance(records, (list, tuple)):
        return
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


def _extract_next_cursor(reclaimed: Any) -> str:
    if isinstance(reclaimed, (list, tuple)) and len(reclaimed) >= 1:
        raw_cursor = _decode_stream_text(reclaimed[0])
        if raw_cursor:
            return raw_cursor
    return "0-0"


def _extract_claimed_entries(reclaimed: Any) -> list[tuple[str, dict[str, Any]]]:
    raw_entries = (
        reclaimed[1]
        if isinstance(reclaimed, (list, tuple)) and len(reclaimed) >= 2
        else []
    )
    valid: list[tuple[str, dict[str, Any]]] = []
    for entry in raw_entries or []:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        raw_entry_id, raw_fields = entry
        if isinstance(raw_fields, dict):
            valid.append((str(raw_entry_id), raw_fields))
    return valid


async def reclaim_stale_entries_with_cursor(
    redis_client: Any,
    *,
    stream: str,
    group: str,
    consumer: str,
    min_idle_ms: int,
    count: int = 10,
    start_id: str = "0-0",
    logger: logging.Logger | None = None,
    label: str = "worker",
) -> tuple[list[tuple[str, dict[str, Any]]], str]:
    """Reclaim idle pending entries via ``XAUTOCLAIM`` and return ``(entries, next_cursor)``."""
    if not callable(getattr(redis_client, "xautoclaim", None)):
        return [], "0-0"
    log = logger or LOGGER
    try:
        reclaimed = await redis_client.xautoclaim(
            name=stream,
            groupname=group,
            consumername=consumer,
            min_idle_time=max(1000, int(min_idle_ms)),
            start_id=start_id or "0-0",
            count=count,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        log.debug("%s xautoclaim skipped: %s", label, exc)
        return [], "0-0"
    return _extract_claimed_entries(reclaimed), _extract_next_cursor(reclaimed)


async def reclaim_stale_entries(
    redis_client: Any,
    *,
    stream: str,
    group: str,
    consumer: str,
    min_idle_ms: int,
    count: int = 10,
    start_id: str = "0-0",
    cursor_state: list[str] | None = None,
    logger: logging.Logger | None = None,
    label: str = "worker",
) -> list[tuple[str, dict[str, Any]]]:
    """Reclaim idle pending entries via ``XAUTOCLAIM`` and return valid pairs.

    When ``cursor_state`` (a 1-element mutable list like ``["0-0"]``) is supplied,
    reads ``start_id`` from ``cursor_state[0]`` and advances ``cursor_state[0]`` to
    the returned ``XAUTOCLAIM`` cursor so poison entries at the head of the PEL do
    not starve later entries.
    """
    effective_start = (
        cursor_state[0]
        if isinstance(cursor_state, list) and cursor_state and cursor_state[0]
        else start_id
    )
    entries, next_cursor = await reclaim_stale_entries_with_cursor(
        redis_client,
        stream=stream,
        group=group,
        consumer=consumer,
        min_idle_ms=min_idle_ms,
        count=count,
        start_id=effective_start,
        logger=logger,
        label=label,
    )
    if isinstance(cursor_state, list):
        if cursor_state:
            cursor_state[0] = next_cursor
        else:
            cursor_state.append(next_cursor)
    return entries


def _parse_xpending_delivery_count(pending_rows: Any) -> int:
    if not isinstance(pending_rows, (list, tuple)) or not pending_rows:
        return 1
    first = pending_rows[0]
    if isinstance(first, Mapping):
        raw = first.get("times_delivered", first.get("delivery_count", 1))
        try:
            return max(1, int(raw))
        except (TypeError, ValueError):
            return 1
    if isinstance(first, (list, tuple)) and len(first) >= 4:
        try:
            return max(1, int(first[3]))
        except (TypeError, ValueError):
            return 1
    return 1


async def get_entry_delivery_count(
    redis_client: Any,
    *,
    stream: str,
    group: str,
    entry_id: str,
    logger: logging.Logger | None = None,
    label: str = "worker",
) -> int:
    """Inspect ``XPENDING`` for ``entry_id`` and return its delivery count (default ``1``)."""
    xpending_range = getattr(redis_client, "xpending_range", None)
    if not callable(xpending_range):
        return 1
    log = logger or LOGGER
    try:
        rows = await xpending_range(
            name=stream,
            groupname=group,
            min=entry_id,
            max=entry_id,
            count=1,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        log.debug("%s xpending_range skipped for %s: %s", label, entry_id, exc)
        return 1
    return _parse_xpending_delivery_count(rows)


async def handle_stream_response_error(
    redis_client: Any,
    exc: BaseException,
    *,
    stream: str,
    group: str,
    ensure_group_fn: Callable[[Any], Awaitable[None]] | None = None,
    logger: logging.Logger | None = None,
    label: str = "worker",
    backoff_seconds: float = 1.0,
) -> None:
    """Recreate missing consumer groups on ``NOGROUP`` or log and back off."""
    log = logger or LOGGER
    if "NOGROUP" in str(exc):
        log.warning(
            "state stream group %s missing for %s; recreating",
            group,
            stream,
        )
        try:
            if ensure_group_fn is not None:
                await ensure_group_fn(redis_client)
            else:
                await ensure_consumer_group(redis_client, stream=stream, group=group)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("%s failed to recreate consumer group", label)
            await asyncio.sleep(backoff_seconds)
        return
    log.exception("%s xreadgroup response error; backing off", label)
    await asyncio.sleep(backoff_seconds)


def _count_record_entries(records: Any) -> int:
    total = 0
    for item in records or ():
        if isinstance(item, (list, tuple)) and len(item) == 2 and isinstance(item[1], (list, tuple)):
            total += len(item[1])
    return total


def _records_have_entries(records: Any) -> bool:
    return _count_record_entries(records) > 0


def _resolve_error_types(
    timeout_error_types: tuple[type[BaseException], ...],
    response_error_types: tuple[type[BaseException], ...],
) -> tuple[tuple[type[BaseException], ...], tuple[type[BaseException], ...]]:
    timeouts = timeout_error_types
    responses = response_error_types
    if not timeouts or not responses:
        try:
            from redis.exceptions import ResponseError
            from redis.exceptions import TimeoutError as RedisTimeoutError

            if not timeouts:
                timeouts = (RedisTimeoutError,)
            if not responses:
                responses = (ResponseError,)
        except ModuleNotFoundError:  # pragma: no cover
            pass
    return timeouts, responses


async def _read_pel_batch(
    redis_client: Any,
    *,
    stream: str,
    group: str,
    consumer: str,
    count: int,
    max_pel_batches: int,
    pel_batch_state: list[int] | None,
) -> tuple[Any, bool, bool]:
    records = await redis_client.xreadgroup(
        groupname=group,
        consumername=consumer,
        streams={stream: "0"},
        count=count,
    )
    entry_count = _count_record_entries(records)
    batches_done = (pel_batch_state[0] if pel_batch_state else 0) + 1
    if pel_batch_state is not None:
        if pel_batch_state:
            pel_batch_state[0] = batches_done
        else:
            pel_batch_state.append(batches_done)
    if entry_count > 0:
        drained = entry_count < count or batches_done >= max(1, int(max_pel_batches))
        return records, drained, True
    return None, True, False


async def read_stream_batch_once(
    redis_client: Any,
    *,
    stream: str,
    group: str,
    consumer: str,
    pending_drained: bool,
    count: int = 20,
    block_ms: int = 5000,
    max_pel_batches: int = 10,
    pel_batch_state: list[int] | None = None,
    timeout_error_types: tuple[type[BaseException], ...] = (),
    response_error_types: tuple[type[BaseException], ...] = (),
    ensure_group_fn: Callable[[Any], Awaitable[None]] | None = None,
    logger: logging.Logger | None = None,
    label: str = "worker",
    backoff_seconds: float = 1.0,
) -> tuple[Any, bool, bool, bool]:
    """Read pending (bounded multi-batch ``"0"``) or new (``">"``) entries from a Redis stream.

    Returns ``(records, pending_drained, drained_pass, should_continue)``.
    When a ``"0"`` PEL read returns fewer than ``count`` entries (or reaches
    ``max_pel_batches``), ``pending_drained`` flips to ``True`` so the next pass
    advances to ``">"``.
    """
    log = logger or LOGGER
    timeouts, responses = _resolve_error_types(timeout_error_types, response_error_types)
    drained_pass = False
    try:
        records = None
        if not pending_drained:
            records, pending_drained, drained_pass = await _read_pel_batch(
                redis_client,
                stream=stream,
                group=group,
                consumer=consumer,
                count=count,
                max_pel_batches=max_pel_batches,
                pel_batch_state=pel_batch_state,
            )
        if records is None:
            records = await redis_client.xreadgroup(
                groupname=group,
                consumername=consumer,
                streams={stream: ">"},
                count=count,
                block=block_ms,
            )
        return records, pending_drained, drained_pass, False
    except asyncio.CancelledError:
        raise
    except timeouts:
        return None, pending_drained, False, True
    except responses as exc:
        if pel_batch_state:
            pel_batch_state[0] = 0
        await handle_stream_response_error(
            redis_client,
            exc,
            stream=stream,
            group=group,
            ensure_group_fn=ensure_group_fn,
            logger=log,
            label=label,
            backoff_seconds=backoff_seconds,
        )
        return None, False, False, True
    except Exception:
        if pel_batch_state:
            pel_batch_state[0] = 0
        log.exception("%s xreadgroup failed; backing off", label)
        await asyncio.sleep(backoff_seconds)
        return None, False, False, True
