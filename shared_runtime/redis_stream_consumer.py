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


async def reclaim_stale_entries(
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
) -> list[tuple[str, dict[str, Any]]]:
    """Reclaim idle pending entries via ``XAUTOCLAIM`` and return valid pairs."""
    if not callable(getattr(redis_client, "xautoclaim", None)):
        return []
    log = logger or LOGGER
    try:
        reclaimed = await redis_client.xautoclaim(
            name=stream,
            groupname=group,
            consumername=consumer,
            min_idle_time=max(1000, int(min_idle_ms)),
            start_id=start_id,
            count=count,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        log.debug("%s xautoclaim skipped: %s", label, exc)
        return []
    return _extract_claimed_entries(reclaimed)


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


def _records_have_entries(records: Any) -> bool:
    return any(
        item[1]
        for item in (records or ())
        if isinstance(item, (list, tuple)) and len(item) == 2
    )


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


async def read_stream_batch_once(
    redis_client: Any,
    *,
    stream: str,
    group: str,
    consumer: str,
    pending_drained: bool,
    count: int = 20,
    block_ms: int = 5000,
    timeout_error_types: tuple[type[BaseException], ...] = (),
    response_error_types: tuple[type[BaseException], ...] = (),
    ensure_group_fn: Callable[[Any], Awaitable[None]] | None = None,
    logger: logging.Logger | None = None,
    label: str = "worker",
    backoff_seconds: float = 1.0,
) -> tuple[Any, bool, bool, bool]:
    """Read pending (single-pass ``"0"``) or new (``">"``) entries from a Redis stream.

    Returns ``(records, pending_drained, drained_pass, should_continue)``.
    """
    log = logger or LOGGER
    timeouts, responses = _resolve_error_types(timeout_error_types, response_error_types)
    drained_pass = False
    try:
        records = None
        if not pending_drained:
            records = await redis_client.xreadgroup(
                groupname=group,
                consumername=consumer,
                streams={stream: "0"},
                count=count,
            )
            pending_drained = True
            if _records_have_entries(records):
                drained_pass = True
            else:
                records = None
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
        log.exception("%s xreadgroup failed; backing off", label)
        await asyncio.sleep(backoff_seconds)
        return None, False, False, True
