"""Protocol Bus consumer — reads messages from the Redis streams that the
protocol-bus-mcp server publishes.

The MCP ``/send`` endpoint resolves each message to one or more Redis stream
channels named ``protocol:{protocol}:{recipient}`` (or
``protocol:{protocol}:broadcast``) and appends the envelope with ``XADD``. By
default this consumer tails those streams with ``XREAD`` from a tracked last-id
to preserve the pre-EDCP runtime behavior. EDCP command lanes can opt into
durable Redis consumer groups, where this class creates the groups, reads with
``XREADGROUP``, and acknowledges handled entries with ``XACK``.

Every message handed to a handler is a ``dict`` with the keys the bus writes
into each stream entry:

    {
        "envelope":   <decoded MessageEnvelope dict>,
        "payload":    <decoded protocol payload dict>,
        "sender":     <sender agent id str>,
        "channel":    <the redis channel it arrived on>,
        "entry_id":   <the redis stream id>,
    }

Handlers must be ``async`` and accept that single dict. A handler raising is
logged and swallowed — one bad message must never tear down the lane loop.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections.abc import Mapping
from typing import Any, Awaitable, Callable

from shared_runtime.redis_stream_consumer import extract_stream_trace_carrier
from shared_runtime.tracing import extract_trace_headers, start_linked_span

LOGGER = logging.getLogger(__name__)

try:
    from redis.exceptions import ResponseError as _RedisResponseError
    from redis.exceptions import TimeoutError as _RedisTimeoutError

    RedisResponseError: type[Exception] = _RedisResponseError
    RedisTimeoutError: type[Exception] = _RedisTimeoutError
except ModuleNotFoundError:

    class _FallbackRedisTimeoutError(Exception):
        pass

    class _FallbackRedisResponseError(Exception):
        pass

    RedisTimeoutError = _FallbackRedisTimeoutError
    RedisResponseError = _FallbackRedisResponseError

# Handler signature: async def handler(message: dict[str, Any]) -> None
Handler = Callable[[dict[str, Any]], Awaitable[None]]


class ProtocolBusConsumer:
    """Consumes messages from any subset of the six protocol lanes.

    For each protocol with a registered handler the consumer tails two channels:
    the agent-directed channel (``protocol:{proto}:{agent_id}``) and the
    broadcast channel (``protocol:{proto}:broadcast``). The default read model
    is legacy ``XREAD`` from ``$``. EDCP callers can enable consumer-group mode
    to read pending entries for the stable consumer first, then new entries.
    """

    PROTOCOLS: tuple[str, ...] = ("alpha", "beta", "delta", "sigma", "omega", "rho")

    def __init__(
        self,
        redis_client: Any,
        agent_id: str,
        handlers: dict[str, Handler],
        *,
        block_ms: int = 5000,
        count: int = 20,
        use_consumer_group: bool = False,
        consumer_group: str = "protocol-bus-orchestrator",
        consumer_name: str | None = None,
    ) -> None:
        """handlers: {protocol_name: async callable(message) -> None}."""
        self.redis = redis_client
        self.agent_id = agent_id
        self.handlers = {
            proto: handler
            for proto, handler in handlers.items()
            if proto in self.PROTOCOLS
        }
        self.block_ms = block_ms
        self.count = count
        self.use_consumer_group = use_consumer_group
        self.consumer_group = consumer_group
        self.consumer_name = consumer_name or agent_id
        self._running = False
        self._reclaim_cursors: dict[str, str] = {}

    @property
    def running(self) -> bool:
        return self._running

    def stop(self) -> None:
        self._running = False

    async def start(self) -> None:
        if self.redis is None or not self.handlers:
            LOGGER.info(
                "ProtocolBusConsumer not started (redis=%s handlers=%d)",
                self.redis is not None,
                len(self.handlers),
            )
            return
        self._running = True
        LOGGER.info(
            "ProtocolBusConsumer starting for agent=%s lanes=%s group_mode=%s",
            self.agent_id,
            sorted(self.handlers),
            self.use_consumer_group,
        )
        try:
            outcomes = await asyncio.gather(
                *(self._consume_lane(proto) for proto in self.handlers),
                return_exceptions=True,
            )
            for proto, outcome in zip(self.handlers, outcomes, strict=False):
                if isinstance(outcome, asyncio.CancelledError):
                    raise outcome
                if isinstance(outcome, BaseException):
                    LOGGER.error(
                        "ProtocolBusConsumer lane %s terminated unexpectedly: %s",
                        proto,
                        outcome,
                        exc_info=outcome,
                    )
        finally:
            self._running = False

    async def _consume_lane(self, protocol: str) -> None:
        agent_channel = f"protocol:{protocol}:{self.agent_id}"
        broadcast_channel = f"protocol:{protocol}:broadcast"
        if self.use_consumer_group:
            await self._consume_lane_grouped(protocol, [agent_channel, broadcast_channel])
            return

        # "$" means "only entries added after we begin reading". We then advance
        # the per-channel cursor to the last id we saw on each iteration.
        cursors: dict[str, str] = {agent_channel: "$", broadcast_channel: "$"}
        handler = self.handlers[protocol]

        while self._running:
            try:
                streams = await self.redis.xread(
                    cursors,
                    count=self.count,
                    block=self.block_ms,
                )
            except asyncio.CancelledError:
                raise
            except RedisTimeoutError as exc:
                LOGGER.debug(
                    "ProtocolBusConsumer xread timed out while idle on lane %s: %s",
                    protocol,
                    exc,
                )
                continue
            except Exception as exc:
                LOGGER.warning(
                    "ProtocolBusConsumer xread failed on lane %s: %s",
                    protocol,
                    exc,
                    exc_info=True,
                )
                # Back off briefly so a persistent Redis error does not hot-loop.
                await asyncio.sleep(1.0)
                continue

            if not streams:
                continue

            for channel, entries in streams:
                for entry_id, fields in entries:
                    cursors[channel] = entry_id
                    await self._dispatch(protocol, handler, channel, entry_id, fields)

    async def _read_grouped_records(
        self,
        pending_streams: dict[str, str],
        new_streams: dict[str, str],
        *,
        pending_drained: bool,
    ) -> tuple[Any, bool, bool]:
        drained_pass = False
        records = None
        if not pending_drained:
            records = await self.redis.xreadgroup(
                groupname=self.consumer_group,
                consumername=self.consumer_name,
                streams=pending_streams,
                count=self.count,
            )
            pending_drained = True
            if any(entries for _, entries in (records or [])):
                drained_pass = True
            else:
                records = None
        if records is None:
            records = await self.redis.xreadgroup(
                groupname=self.consumer_group,
                consumername=self.consumer_name,
                streams=new_streams,
                count=self.count,
                block=self.block_ms,
            )
        return records, pending_drained, drained_pass

    async def _entry_delivery_count(self, channel: str, entry_id: str) -> int:
        xpending_range = getattr(self.redis, "xpending_range", None)
        if not callable(xpending_range):
            return 1
        try:
            items = await xpending_range(
                name=channel,
                groupname=self.consumer_group,
                min=entry_id,
                max=entry_id,
                count=1,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            return 1
        if not items or not isinstance(items[0], Mapping):
            return 1
        raw = items[0].get("times_delivered") or items[0].get(b"times_delivered") or 1
        try:
            return max(1, int(raw))
        except (TypeError, ValueError):
            return 1

    async def _dead_letter_entry(
        self,
        protocol: str,
        channel: str,
        entry_id: str,
        fields: dict[str, Any],
        deliveries: int,
    ) -> None:
        dlq_stream = os.getenv("PROTOCOL_BUS_DLQ_STREAM", "factory:dlq:protocol-bus").strip() or "factory:dlq:protocol-bus"
        dlq_max_len = max(100, int(os.getenv("PROTOCOL_BUS_DLQ_MAX_LEN", "1000")))
        try:
            await self.redis.xadd(
                dlq_stream,
                {
                    "protocol": protocol,
                    "channel": channel,
                    "entry_id": entry_id,
                    "deliveries": str(deliveries),
                    "envelope": str(fields.get("envelope") or ""),
                    "payload": str(fields.get("payload") or ""),
                },
                maxlen=dlq_max_len,
                approximate=True,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            LOGGER.warning(
                "ProtocolBusConsumer DLQ write failed for %s/%s: %s",
                channel,
                entry_id,
                exc,
            )
        await self._ack_entry(protocol, channel, entry_id)

    async def _process_reclaimed_entry(
        self,
        protocol: str,
        handler: Handler,
        channel: str,
        entry_id: str,
        fields: dict[str, Any],
        max_deliveries: int,
    ) -> bool:
        deliveries = await self._entry_delivery_count(channel, entry_id)
        if deliveries >= max_deliveries:
            LOGGER.warning(
                "ProtocolBusConsumer dead-lettering poison entry %s on %s after %d deliveries",
                entry_id,
                channel,
                deliveries,
            )
            await self._dead_letter_entry(protocol, channel, entry_id, fields, deliveries)
            return True
        handled = await self._dispatch(protocol, handler, channel, entry_id, fields)
        if handled:
            await self._ack_entry(protocol, channel, entry_id)
        return handled

    async def _reclaim_channel_entries(
        self,
        protocol: str,
        handler: Handler,
        channel: str,
        min_idle_ms: int,
        max_deliveries: int,
    ) -> bool:
        start_id = self._reclaim_cursors.get(channel, "0-0") or "0-0"
        try:
            reclaimed = await self.redis.xautoclaim(
                name=channel,
                groupname=self.consumer_group,
                consumername=self.consumer_name,
                min_idle_time=min_idle_ms,
                start_id=start_id,
                count=self.count,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            LOGGER.debug(
                "ProtocolBusConsumer xautoclaim skipped on lane %s channel=%s: %s",
                protocol,
                channel,
                exc,
            )
            return False
        next_cursor = (
            str(reclaimed[0].decode("utf-8", errors="replace") if isinstance(reclaimed[0], bytes) else reclaimed[0])
            if isinstance(reclaimed, (list, tuple)) and len(reclaimed) >= 1 and reclaimed[0]
            else "0-0"
        )
        self._reclaim_cursors[channel] = next_cursor or "0-0"
        entries = (
            reclaimed[1]
            if isinstance(reclaimed, (list, tuple)) and len(reclaimed) >= 2
            else []
        )
        had_failure = False
        for entry in entries or []:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                continue
            entry_id, fields = entry
            if not isinstance(fields, dict):
                continue
            if not await self._process_reclaimed_entry(
                protocol, handler, channel, str(entry_id), fields, max_deliveries
            ):
                had_failure = True
        return had_failure

    async def _reclaim_grouped_entries(
        self,
        protocol: str,
        channels: list[str],
    ) -> bool:
        if not callable(getattr(self.redis, "xautoclaim", None)):
            return False
        handler = self.handlers[protocol]
        min_idle_ms = max(1000, int(os.getenv("PROTOCOL_BUS_PEL_IDLE_MS", "300000")))
        max_deliveries = max(1, int(os.getenv("PROTOCOL_BUS_MAX_DELIVERIES", "5")))
        had_failure = False
        for channel in channels:
            if await self._reclaim_channel_entries(
                protocol, handler, channel, min_idle_ms, max_deliveries
            ):
                had_failure = True
        return had_failure

    async def _handle_grouped_response_error(
        self,
        protocol: str,
        channels: list[str],
        exc: Exception,
    ) -> None:
        if "NOGROUP" not in str(exc).upper():
            LOGGER.warning(
                "ProtocolBusConsumer xreadgroup response error on lane %s: %s",
                protocol,
                exc,
            )
            await asyncio.sleep(1.0)
            return
        LOGGER.warning(
            "ProtocolBusConsumer group %s missing on lane %s; recreating",
            self.consumer_group,
            protocol,
        )
        try:
            await self._ensure_consumer_groups(channels)
        except asyncio.CancelledError:
            raise
        except Exception as ensure_exc:
            LOGGER.warning(
                "ProtocolBusConsumer failed to recreate group on lane %s: %s",
                protocol,
                ensure_exc,
                exc_info=True,
            )
            await asyncio.sleep(1.0)

    async def _dispatch_grouped_records(
        self,
        protocol: str,
        handler: Handler,
        records: Any,
    ) -> bool:
        had_failure = False
        for channel, entries in records:
            for entry_id, fields in entries:
                handled = await self._dispatch(protocol, handler, channel, entry_id, fields)
                if handled:
                    await self._ack_entry(protocol, channel, entry_id)
                else:
                    had_failure = True
        return had_failure

    async def _ensure_consumer_groups_resilient(
        self,
        protocol: str,
        channels: list[str],
    ) -> bool:
        while self._running:
            try:
                await self._ensure_consumer_groups(channels)
                return True
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                LOGGER.warning(
                    "ProtocolBusConsumer startup group ensure failed on lane %s; retrying: %s",
                    protocol,
                    exc,
                )
                await asyncio.sleep(1.0)
        return False

    async def _maybe_reclaim_grouped(
        self,
        protocol: str,
        channels: list[str],
        last_reclaim_at: float,
    ) -> float:
        now = time.monotonic()
        if (now - last_reclaim_at) < 30.0:
            return last_reclaim_at
        if await self._reclaim_grouped_entries(protocol, channels):
            await asyncio.sleep(1.0)
        return now

    async def _consume_lane_grouped(self, protocol: str, channels: list[str]) -> None:
        handler = self.handlers[protocol]
        if not await self._ensure_consumer_groups_resilient(protocol, channels):
            return
        pending_streams = {channel: "0" for channel in channels}
        new_streams = {channel: ">" for channel in channels}
        pending_drained = False
        last_reclaim_at = time.monotonic()
        while self._running:
            last_reclaim_at = await self._maybe_reclaim_grouped(
                protocol, channels, last_reclaim_at
            )
            try:
                records, pending_drained, drained_pass = await self._read_grouped_records(
                    pending_streams,
                    new_streams,
                    pending_drained=pending_drained,
                )
            except asyncio.CancelledError:
                raise
            except RedisTimeoutError as exc:
                LOGGER.debug(
                    "ProtocolBusConsumer xreadgroup timed out while idle on lane %s: %s",
                    protocol,
                    exc,
                )
                continue
            except RedisResponseError as exc:
                await self._handle_grouped_response_error(protocol, channels, exc)
                pending_drained = False
                continue
            except Exception as exc:
                LOGGER.warning(
                    "ProtocolBusConsumer xreadgroup failed on lane %s: %s",
                    protocol,
                    exc,
                    exc_info=True,
                )
                pending_drained = False
                await asyncio.sleep(1.0)
                continue

            if not records:
                continue

            had_failure = await self._dispatch_grouped_records(protocol, handler, records)
            if drained_pass and had_failure:
                await asyncio.sleep(1.0)

    async def _ensure_consumer_groups(self, channels: list[str]) -> None:
        for channel in channels:
            try:
                await self.redis.xgroup_create(
                    name=channel,
                    groupname=self.consumer_group,
                    id="0-0",
                    mkstream=True,
                )
            except RedisResponseError as exc:
                if "BUSYGROUP" in str(exc).upper():
                    continue
                raise

    async def _ack_entry(self, protocol: str, channel: str, entry_id: str) -> None:
        try:
            await self.redis.xack(channel, self.consumer_group, entry_id)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            LOGGER.warning(
                "ProtocolBusConsumer xack failed on lane %s channel=%s entry=%s: %s",
                protocol,
                channel,
                entry_id,
                exc,
                exc_info=True,
            )

    async def _dispatch(
        self,
        protocol: str,
        handler: Handler,
        channel: str,
        entry_id: str,
        fields: dict[str, Any],
    ) -> bool:
        message = self._decode_entry(channel, entry_id, fields)
        if message is None:
            return True
        envelope_protocol = str(message.get("envelope", {}).get("protocol", ""))
        if envelope_protocol != protocol:
            LOGGER.warning(
                "ProtocolBusConsumer dropping entry %s from lane %s with envelope protocol %r",
                entry_id,
                protocol,
                envelope_protocol,
            )
            return True
        trace_carrier = self._extract_trace_carrier(
            fields,
            message.get("envelope"),
            message.get("payload"),
        )
        if trace_carrier.get("traceparent"):
            message["traceparent"] = trace_carrier["traceparent"]
        try:
            with start_linked_span(
                f"protocol_bus.{protocol}",
                carrier=trace_carrier,
                attributes={"protocol.lane": protocol, "agent.id": self.agent_id},
            ):
                await handler(message)
            return True
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception(
                "ProtocolBusConsumer handler for lane %s failed on entry %s",
                protocol,
                entry_id,
            )
            return False

    @staticmethod
    def _extract_trace_carrier(
        fields: Mapping[Any, Any] | None,
        envelope: Mapping[str, Any] | None,
        payload: Mapping[str, Any] | None,
    ) -> dict[str, str]:
        carrier = extract_stream_trace_carrier(fields)
        if carrier:
            return carrier
        for source in (envelope, payload):
            if not isinstance(source, Mapping):
                continue
            carrier = extract_trace_headers(source)
            if carrier:
                return carrier
            metadata = source.get("metadata")
            if isinstance(metadata, Mapping):
                carrier = extract_trace_headers(metadata)
                if carrier:
                    return carrier
        return {}

    @staticmethod
    def _decode_json_dict(raw: Any, *, entry_id: str | None = None) -> dict[str, Any] | None:
        if not isinstance(raw, str) or not raw:
            return {}
        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError as exc:
            if entry_id is not None:
                LOGGER.warning(
                    "ProtocolBusConsumer dropping entry %s with invalid envelope: %s",
                    entry_id,
                    exc,
                )
                return None
            return {}
        return decoded if isinstance(decoded, dict) else {}

    @staticmethod
    def _decode_entry(
        channel: str, entry_id: str, fields: dict[str, Any]
    ) -> dict[str, Any] | None:
        normalized: dict[str, Any] = {}
        for key, value in (fields or {}).items():
            text_key = key.decode("utf-8", errors="replace") if isinstance(key, bytes) else str(key)
            if isinstance(value, bytes):
                value = value.decode("utf-8", errors="replace")
            normalized[text_key] = value
        envelope = ProtocolBusConsumer._decode_json_dict(
            normalized.get("envelope"),
            entry_id=entry_id,
        )
        if envelope is None:
            return None
        payload = ProtocolBusConsumer._decode_json_dict(normalized.get("payload")) or {}
        message: dict[str, Any] = {
            "envelope": envelope,
            "payload": payload,
            "sender": normalized.get("sender", ""),
            "channel": channel,
            "entry_id": entry_id,
        }
        trace_carrier = ProtocolBusConsumer._extract_trace_carrier(normalized, envelope, payload)
        if trace_carrier.get("traceparent"):
            message["traceparent"] = trace_carrier["traceparent"]
        return message
