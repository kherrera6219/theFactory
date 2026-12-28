from __future__ import annotations

import hmac
import inspect
import json
import logging
import os
import re
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from shared_runtime import protocol as protocol_guard
from shared_runtime.agent_auth import agent_hmac_secret as _agent_hmac_secret
from shared_runtime.agent_auth import verify_agent_message
from shared_runtime.http_errors import install_standard_error_handlers, sanitize_validation_errors
from shared_runtime.logging_config import configure_logging
from shared_runtime.structured_logging import (
    configure_structured_logging,
    install_mission_log_context_middleware,
    mission_log_context,
)

from .tracing import configure_tracing


def _configure_service_logging() -> None:
    configure_logging("protocol-bus-mcp")
    if os.getenv("STRUCTURED_JSON_LOGS", "").strip().lower() in {"1", "true", "yes", "on"}:
        configure_structured_logging("protocol-bus-mcp")


_configure_service_logging()

redis: Any
try:
    import redis.asyncio as _redis_asyncio

    redis = _redis_asyncio
except ModuleNotFoundError:
    redis = None

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
MCP_PORT = int(os.getenv("MCP_PORT", "8090"))
MAX_STREAM_LEN = int(os.getenv("MAX_STREAM_LEN", "20000"))
MAX_MESSAGE_BYTES = int(os.getenv("MAX_MESSAGE_BYTES", "1048576"))
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()
_MCP_API_KEY_RAW = os.getenv("MCP_API_KEY", "").strip()
if not _MCP_API_KEY_RAW:
    if ENVIRONMENT == "production":
        raise RuntimeError(
            "MCP_API_KEY must be explicitly set in production. "
            "Generate a stable value with: openssl rand -hex 32. "
            "Auto-generation is not permitted in production because the key "
            "changes on every container restart, silently breaking all clients."
        )
    # Development: auto-generate but log loudly so operators notice.
    _DEV_SESSION_NOTICE = (
        "MCP_API_KEY is not set. A random session key has been generated. "
        "This key will change on every restart. Set MCP_API_KEY explicitly "
        "in .env (see .env.example) to avoid breaking clients on restart."
    )
MCP_API_KEY = _MCP_API_KEY_RAW if _MCP_API_KEY_RAW else secrets.token_hex(32)
MAX_RECIPIENTS = int(os.getenv("MAX_RECIPIENTS", "32"))

# Per-agent HMAC message signing (opt-in, backward compatible). When enabled, the
# X-Agent-Signature header is verified against a per-agent secret resolved from
# AGENT_HMAC_SECRET_{SHORT_CODE} env vars (SHORT_CODE = agent id minus the AGENT-
# prefix, dashes → underscores; e.g. AGENT-31-PYTHON → AGENT_HMAC_SECRET_31_PYTHON).
AGENT_HMAC_SIGNING_ENABLED = (
    os.getenv("AGENT_HMAC_SIGNING_ENABLED", "false").strip().lower()
    in ("1", "true", "yes", "on")
)
AGENT_HMAC_STRICT_ENVELOPE = (
    os.getenv("AGENT_HMAC_STRICT_ENVELOPE", "false").strip().lower()
    in ("1", "true", "yes", "on")
)
AGENT_HMAC_MAX_AGE_SECONDS = int(os.getenv("AGENT_HMAC_MAX_AGE_SECONDS", "60"))
SUPPORTED_SCHEMA_VERSIONS: frozenset[str] = frozenset({"v1", "1.0"})
SchemaVersionLiteral = Literal["v1", "1.0"]


def _validate_production_security() -> None:
    if ENVIRONMENT in {"production", "prod"} and not AGENT_HMAC_SIGNING_ENABLED:
        raise RuntimeError(
            "AGENT_HMAC_SIGNING_ENABLED must be true in production to authenticate "
            "Protocol Bus agent identities."
        )

LOGGER = logging.getLogger(__name__)
AGENT_ID_PATTERN = re.compile(r"^AGENT-\d{2}-[A-Z0-9-]+$")

ALLOWED_PROTOCOLS = ("alpha", "beta", "delta", "sigma", "omega", "rho")
PRIORITY_LEVELS = ("low", "normal", "high", "critical")

REQUEST_COUNTER = Counter(
    "protocol_bus_mcp_http_requests_total",
    "Total HTTP requests served by protocol-bus MCP",
    ("method", "path", "status_code"),
)
REQUEST_LATENCY = Histogram(
    "protocol_bus_mcp_http_request_duration_seconds",
    "HTTP request latency in seconds for protocol-bus MCP",
    ("method", "path"),
)
MESSAGES_QUEUED = Counter(
    "protocol_bus_mcp_messages_queued_total",
    "Total protocol messages queued by MCP",
    ("protocol",),
)
DLQ_WRITES = Counter(
    "protocol_bus_mcp_dlq_writes_total",
    "Total dead-letter writes by MCP",
    ("protocol",),
)
MESSAGES_DEDUPLICATED = Counter(
    "protocol_bus_mcp_messages_deduplicated_total",
    "Total duplicate messages rejected by MCP",
    ("protocol",),
)
MESSAGES_REPLAYED = Counter(
    "protocol_bus_mcp_messages_replayed_total",
    "Total replayed messages rejected by MCP",
    ("protocol",),
)
# 2026 best practice: backpressure threshold — 503 when queue exceeds limit
BACKPRESSURE_QUEUE_LIMIT = int(os.getenv("MCP_BACKPRESSURE_LIMIT", "10000"))
def _message_dedup_ttl_seconds() -> int:
    raw = (
        os.getenv("MCP_DEDUP_TTL_SECONDS")
        or os.getenv("MESSAGE_DEDUP_TTL_SECONDS")
        or "300"
    )
    return int(raw)


# Message deduplication TTL — correlation_id seen within this window = duplicate.
# MCP_DEDUP_TTL_SECONDS is the canonical name; MESSAGE_DEDUP_TTL_SECONDS remains
# accepted for older compose overlays.
MESSAGE_DEDUP_TTL_SECONDS = _message_dedup_ttl_seconds()
# Replay window is bounded separately (default 300s, capped at dedup TTL) so
# short-window replay rejection (409) and longer-window idempotent dedup (200)
# are both reachable when MESSAGE_DEDUP_TTL_SECONDS > MCP_REPLAY_TTL_SECONDS.
REPLAY_TTL_SECONDS = min(
    MESSAGE_DEDUP_TTL_SECONDS,
    max(1, int(os.getenv("MCP_REPLAY_TTL_SECONDS", "300"))),
)
# Message TTL — streams older than this age (seconds) are pruned (via XTRIM approximate)
MESSAGE_TTL_SECONDS = int(os.getenv("MCP_MESSAGE_TTL_SECONDS", "3600"))


def _require_mcp_api_key(x_api_key: str | None) -> None:
    """Validate X-API-Key against MCP_API_KEY, returning 401 when absent and 403 when wrong."""
    if not MCP_API_KEY:
        return
    provided = (x_api_key or "").strip()
    if not provided:
        LOGGER.warning("protocol-bus-mcp rejected request due to missing api key")
        raise HTTPException(status_code=401, detail="missing mcp api key")
    if not hmac.compare_digest(provided.encode("utf-8"), MCP_API_KEY.encode("utf-8")):
        LOGGER.warning("protocol-bus-mcp rejected request due to invalid api key")
        raise HTTPException(status_code=403, detail="invalid mcp api key")


def _parse_datetime(value: str) -> datetime:
    if value.endswith("Z"):
        value = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return parsed


def _is_valid_agent_id(value: str) -> bool:
    return bool(AGENT_ID_PATTERN.fullmatch(value.strip()))


class AlphaPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: SchemaVersionLiteral
    priority: Literal["low", "normal", "high", "critical"]
    target_pod: str = Field(min_length=1, max_length=64)
    directive_type: str = Field(min_length=1, max_length=120)
    directive: dict[str, Any] = Field(default_factory=dict)
    global_style_directives: list[str] = Field(default_factory=list)
    risk_assessment: dict[str, Any] | None = None


class BetaPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: SchemaVersionLiteral
    logicnode_id: str = Field(min_length=1, max_length=120)
    confidence_score: float = Field(ge=0.0, le=1.0)
    source_language: str = Field(min_length=1, max_length=64)
    payload: dict[str, Any] = Field(default_factory=dict)


class DeltaPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: SchemaVersionLiteral
    audit_result: Literal["pass", "fail", "warning"]
    verification_method: str = Field(min_length=1, max_length=120)
    tolerance_score: float = Field(ge=0.0, le=1.0)
    findings: dict[str, Any] = Field(default_factory=dict)


class SigmaPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: SchemaVersionLiteral
    knowledge_type: str = Field(min_length=1, max_length=120)
    # reserved for future semantic routing — not computed, stored, or matched today
    embedding_ref: str = Field(min_length=1, max_length=255)
    relevance_scope: str = Field(min_length=1, max_length=120)
    content: dict[str, Any] = Field(default_factory=dict)


class OmegaPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: SchemaVersionLiteral
    feature_contract: dict[str, Any] = Field(default_factory=dict)
    visual_blueprint: dict[str, Any] = Field(default_factory=dict)
    user_intent: str = Field(min_length=1, max_length=2000)
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    global_style_directives: list[str] = Field(default_factory=list)


class RhoPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: SchemaVersionLiteral
    token_budget: int = Field(ge=0)
    rate_limit_action: str = Field(min_length=1, max_length=120)
    agent_target: str = Field(min_length=1, max_length=120)
    metadata: dict[str, Any] = Field(default_factory=dict)


class EventEnvelope(BaseModel):
    """Canonical event envelope — the single source of truth for the published
    envelope shape, mirroring ``schemas/event.envelope.schema.json``.

    The orchestrator and api-gateway validate dict payloads against that JSON
    Schema via ``jsonschema``; this Pydantic model is the typed counterpart so
    the MCP layer shares the same contract. The ``tests/services/
    test_envelope_schema_contract.py`` contract test asserts the two
    representations stay in sync across all six protocol types.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    event_id: str = Field(min_length=1)
    topic: str = Field(min_length=1)
    timestamp: str
    producer: str
    correlation_id: str
    payload_ref: str = Field(pattern=r"^registry://")
    schema_: str = Field(alias="schema")
    # Kept in sync with schemas/event.envelope.schema.json. NORMAL/HIGH are the
    # canonical values this transport writes; the lowercase bus vocabulary is
    # accepted additively so a bus-priority envelope is not rejected (UPG-22).
    priority: Literal["NORMAL", "HIGH", "low", "normal", "high", "critical"]
    traceparent: str | None = None
    tracestate: str | None = None

    @model_validator(mode="after")
    def _validate_timestamp(self) -> "EventEnvelope":
        _parse_datetime(self.timestamp)
        return self


class MessageEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    message_id: str
    schema_version: SchemaVersionLiteral
    protocol: Literal["alpha", "beta", "delta", "sigma", "omega", "rho"]
    sender: str = Field(min_length=1, max_length=120)
    recipient: str | list[str]
    correlation_id: str
    priority: Literal["low", "normal", "high", "critical"]
    timestamp: str
    payload: dict[str, Any]
    traceparent: str | None = None
    tracestate: str | None = None

    @model_validator(mode="after")
    def _validate_timestamp(self) -> "MessageEnvelope":
        _parse_datetime(self.timestamp)
        return self


class SendMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: SchemaVersionLiteral = "v1"
    protocol: Literal["alpha", "beta", "delta", "sigma", "omega", "rho"]
    sender: str = Field(min_length=1, max_length=120)
    recipient: str | list[str]
    correlation_id: str | None = Field(default=None, max_length=120)
    priority: Literal["low", "normal", "high", "critical"] = "normal"
    payload: dict[str, Any] = Field(default_factory=dict)
    traceparent: str | None = None
    tracestate: str | None = None


def _validate_protocol_payload(protocol: str, payload: dict[str, Any]) -> dict[str, Any]:
    validator_map: dict[str, type[BaseModel]] = {
        "alpha": AlphaPayload,
        "beta": BetaPayload,
        "delta": DeltaPayload,
        "sigma": SigmaPayload,
        "omega": OmegaPayload,
        "rho": RhoPayload,
    }
    validator = validator_map.get(protocol)
    if validator is None:
        raise ValueError(f"unsupported protocol: {protocol}")
    validated = validator.model_validate(payload)
    return validated.model_dump(mode="json")


def _normalized_recipients(value: str | list[str]) -> list[str]:
    if isinstance(value, str):
        recipient = value.strip()
        if not recipient:
            raise HTTPException(status_code=422, detail="recipient must not be empty")
        if recipient.lower() != "broadcast" and not _is_valid_agent_id(recipient):
            raise HTTPException(status_code=422, detail=f"invalid recipient id: {recipient}")
        return [recipient]

    recipients = [item.strip() for item in value if isinstance(item, str) and item.strip()]
    if not recipients:
        raise HTTPException(status_code=422, detail="recipient list must not be empty")
    if len(recipients) > MAX_RECIPIENTS:
        raise HTTPException(
            status_code=422,
            detail=f"recipient list exceeds maximum allowed recipients ({MAX_RECIPIENTS})",
        )
    invalid = [
        recipient
        for recipient in recipients
        if recipient.lower() != "broadcast" and not _is_valid_agent_id(recipient)
    ]
    if invalid:
        raise HTTPException(status_code=422, detail=f"invalid recipient id: {invalid[0]}")
    return sorted(set(recipients))


def _resolve_channels(protocol: str, recipients: list[str]) -> list[str]:
    channels: list[str] = []
    for recipient in recipients:
        if recipient.lower() == "broadcast":
            channels.append(f"protocol:{protocol}:broadcast")
        else:
            channels.append(f"protocol:{protocol}:{recipient}")
    return sorted(set(channels))


async def _write_dlq(redis_client: Any, protocol: str, payload: dict[str, Any], error: str) -> None:
    if redis_client is None:
        return
    dlq_key = f"dlq:{protocol}"
    await redis_client.xadd(
        dlq_key,
        {
            "error": error,
            "payload": json.dumps(payload),
            "ts": datetime.now(UTC).isoformat(),
        },
        maxlen=MAX_STREAM_LEN,
        approximate=True,
    )
    DLQ_WRITES.labels(protocol=protocol).inc()


async def _close_redis_client(redis_client: Any) -> None:
    aclose = getattr(redis_client, "aclose", None)
    if callable(aclose):
        await aclose()
        return
    close = getattr(redis_client, "close", None)
    if callable(close):
        result = close()
        if inspect.isawaitable(result):
            await result


async def _get_or_reconnect_redis(app: FastAPI) -> Any:
    """Return the active Redis client, probing or lazily reconnecting when unhealthy."""
    redis_client = getattr(app.state, "redis", None)
    if redis_client is not None:
        if bool(getattr(app.state, "redis_ready", False)):
            return redis_client
        try:
            if bool(await redis_client.ping()):
                app.state.redis_ready = True
                return redis_client
        except Exception as exc:
            LOGGER.warning("protocol-bus-mcp redis recovery ping failed: %s", exc)
        try:
            await _close_redis_client(redis_client)
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("protocol-bus-mcp close stale redis client skipped: %s", exc)
        app.state.redis = None
        app.state.redis_ready = False

    if redis is None:
        return None
    try:
        candidate = redis.from_url(
            REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=5.0,
            socket_timeout=5.0,
        )
        ready = bool(await candidate.ping())
        if ready:
            app.state.redis = candidate
            app.state.redis_ready = True
            return candidate
        await _close_redis_client(candidate)
    except Exception as exc:
        LOGGER.warning("protocol-bus-mcp lazy redis reconnect failed: %s", exc)
    app.state.redis = None
    app.state.redis_ready = False
    return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    _validate_production_security()
    if not _MCP_API_KEY_RAW:
        LOGGER.error(_DEV_SESSION_NOTICE)
    LOGGER.info(
        "protocol-bus-mcp starting (environment=%s, mcp_api_key_set=%s)",
        ENVIRONMENT,
        bool(_MCP_API_KEY_RAW),
    )
    app.state.redis = None
    app.state.redis_ready = False
    if redis is not None:
        try:
            app.state.redis = redis.from_url(
                REDIS_URL,
                decode_responses=True,
                socket_connect_timeout=5.0,
                socket_timeout=5.0,
            )
            app.state.redis_ready = bool(await app.state.redis.ping())
        except Exception as exc:
            LOGGER.warning("protocol-bus-mcp failed to initialize redis client: %s", exc)
            app.state.redis = None
            app.state.redis_ready = False
    yield
    redis_client = getattr(app.state, "redis", None)
    if redis_client is not None:
        aclose = getattr(redis_client, "aclose", None)
        if callable(aclose):
            await aclose()
        else:
            close = getattr(redis_client, "close", None)
            if callable(close):
                result = close()
                if inspect.isawaitable(result):
                    await result


app = FastAPI(title="HolyGrail Protocol Bus MCP", version="0.1.0", lifespan=lifespan)
configure_tracing(app, service_name="protocol-bus-mcp")
install_standard_error_handlers(app, component="protocol-bus-mcp")


@app.middleware("http")
async def _request_metrics(request: Request, call_next):
    started = time.perf_counter()
    method = request.method
    status_code = "500"
    try:
        response = await call_next(request)
        status_code = str(response.status_code)
        return response
    finally:
        route = request.scope.get("route")
        path = route.path if route is not None else request.url.path
        REQUEST_COUNTER.labels(method=method, path=path, status_code=status_code).inc()
        REQUEST_LATENCY.labels(method=method, path=path).observe(time.perf_counter() - started)


install_mission_log_context_middleware(app)


@app.get("/livez")
async def livez() -> dict[str, Any]:
    return {"alive": True, "service": "protocol-bus-mcp"}


@app.get("/health")
async def health() -> dict[str, Any]:
    redis_client = await _get_or_reconnect_redis(app)
    redis_ready = False
    if redis_client is not None:
        try:
            redis_ready = bool(await redis_client.ping())
            app.state.redis_ready = redis_ready
        except Exception as exc:
            LOGGER.warning("protocol-bus-mcp redis ping failed during health check: %s", exc)
            redis_ready = False
            app.state.redis_ready = False
    return {
        "ok": redis_ready,
        "service": "protocol-bus-mcp",
        "redis_ready": redis_ready,
        "allowed_protocols": list(ALLOWED_PROTOCOLS),
        "max_message_bytes": MAX_MESSAGE_BYTES,
    }


@app.get("/readyz")
async def readyz() -> dict[str, Any]:
    redis_client = await _get_or_reconnect_redis(app)
    if redis_client is None:
        app.state.redis_ready = False
        raise HTTPException(status_code=503, detail="redis unavailable")
    try:
        redis_ready = bool(await redis_client.ping())
        app.state.redis_ready = redis_ready
    except Exception as exc:
        app.state.redis_ready = False
        LOGGER.warning("protocol-bus-mcp redis ping failed during readiness check")
        raise HTTPException(status_code=503, detail="redis unavailable") from exc
    if not redis_ready:
        raise HTTPException(status_code=503, detail="redis unavailable")
    return {"ready": True, "service": "protocol-bus-mcp", "redis_ready": redis_ready}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


def _counter_value_by_protocol(counter: Counter) -> dict[str, float]:
    """Read a labeled Counter's current per-protocol values via the public
    ``collect()`` API (no private ``_value`` attribute access)."""
    values: dict[str, float] = {}
    for metric_family in counter.collect():
        for sample in metric_family.samples:
            if not sample.name.endswith("_total"):
                continue
            protocol = sample.labels.get("protocol")
            if protocol:
                values[protocol] = sample.value
    return values


@app.get("/lane-stats")
async def lane_stats(x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
    """Read-only per-lane activity snapshot for PBLA-05 observability.

    No new producers — reads the same Prometheus counters and DLQ streams
    every ``/send``/``/dlq`` call already maintains.
    """
    _require_mcp_api_key(x_api_key)
    redis_client = getattr(app.state, "redis", None)
    redis_ready = bool(getattr(app.state, "redis_ready", False))
    queued = _counter_value_by_protocol(MESSAGES_QUEUED)
    dlq_writes = _counter_value_by_protocol(DLQ_WRITES)
    deduplicated = _counter_value_by_protocol(MESSAGES_DEDUPLICATED)
    replayed = _counter_value_by_protocol(MESSAGES_REPLAYED)

    lanes: dict[str, Any] = {}
    for protocol in ALLOWED_PROTOCOLS:
        dlq_depth: int | None = None
        if redis_client is not None and redis_ready:
            try:
                dlq_depth = await redis_client.xlen(f"dlq:{protocol}")
            except Exception as exc:
                LOGGER.warning(
                    "protocol-bus-mcp lane-stats: dlq xlen failed for %s: %s",
                    protocol,
                    exc,
                )
        lanes[protocol] = {
            "messages_queued_total": queued.get(protocol, 0.0),
            "dlq_writes_total": dlq_writes.get(protocol, 0.0),
            "messages_deduplicated_total": deduplicated.get(protocol, 0.0),
            "messages_replayed_total": replayed.get(protocol, 0.0),
            "dlq_depth": dlq_depth,
        }

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "redis_ready": redis_ready,
        "lanes": lanes,
    }


@app.get("/dlq")
async def list_dlq(
    protocol: str,
    limit: int = 50,
    offset: int = 0,
    x_api_key: str | None = Header(default=None),
) -> dict[str, Any]:
    _require_mcp_api_key(x_api_key)
    if protocol not in ALLOWED_PROTOCOLS:
        raise HTTPException(status_code=422, detail=f"unsupported protocol: {protocol}")

    redis_client = getattr(app.state, "redis", None)
    if redis_client is None or not bool(getattr(app.state, "redis_ready", False)):
        raise HTTPException(status_code=503, detail="redis unavailable")

    stream = f"dlq:{protocol}"
    entries = await redis_client.xrevrange(stream, count=min(max(limit, 1), 200))
    sliced = entries[offset : offset + limit]
    return {
        "protocol": protocol,
        "stream": stream,
        "count": len(sliced),
        "offset": offset,
        "items": [
            {
                "entry_id": entry_id,
                "error": values.get("error", ""),
                "payload": values.get("payload", ""),
                "ts": values.get("ts", ""),
            }
            for entry_id, values in sliced
        ],
    }


def _extract_mission_id_for_log(payload: dict[str, Any], correlation_id: str) -> str:
    """Resolve ``mission_id`` from protocol payload/metadata, falling back to correlation_id."""
    top_level = payload.get("mission_id")
    if isinstance(top_level, str) and top_level.strip():
        return top_level.strip()[:128]
    for container_key in (
        "metadata",
        "directive",
        "payload",
        "findings",
        "content",
        "feature_contract",
    ):
        container = payload.get(container_key)
        if isinstance(container, dict):
            candidate = container.get("mission_id")
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()[:128]
    return correlation_id


async def _read_bounded_body(request: Request, max_bytes: int) -> bytes:
    """Enforce Content-Length and incremental streaming size cap before buffering body."""
    raw_content_length = request.headers.get("content-length")
    if raw_content_length is not None:
        try:
            declared = int(raw_content_length.strip())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid Content-Length header") from exc
        if declared > max_bytes:
            raise HTTPException(status_code=413, detail="payload exceeds 1MB limit")
    stream_fn = getattr(request, "stream", None)
    if callable(stream_fn):
        chunks: list[bytes] = []
        total = 0
        async for chunk in stream_fn():
            if not chunk:
                continue
            total += len(chunk)
            if total > max_bytes:
                raise HTTPException(status_code=413, detail="payload exceeds 1MB limit")
            chunks.append(chunk)
        return b"".join(chunks)
    raw = await request.body()
    if len(raw) > max_bytes:
        raise HTTPException(status_code=413, detail="payload exceeds 1MB limit")
    return raw


def _parse_send_request(raw_body: bytes) -> tuple[dict[str, Any], SendMessageRequest]:
    if len(raw_body) > MAX_MESSAGE_BYTES:
        raise HTTPException(status_code=413, detail="payload exceeds 1MB limit")
    try:
        body = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=f"invalid JSON payload: {exc}") from exc
    try:
        payload = SendMessageRequest.model_validate(body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=sanitize_validation_errors(exc.errors())) from exc
    if not _is_valid_agent_id(payload.sender):
        raise HTTPException(status_code=422, detail=f"invalid sender id: {payload.sender}")
    return body, payload


def _canonical_recipient_for_hmac(recipient: str | list[str] | None) -> str | None:
    if recipient is None:
        return None
    if isinstance(recipient, list):
        return ",".join(sorted(item.strip() for item in recipient if item.strip()))
    return recipient.strip()


def _verify_agent_signature(
    sender: str,
    payload: dict[str, Any],
    x_agent_signature: str | None,
    *,
    recipient: str | list[str] | None = None,
    protocol: str | None = None,
    correlation_id: str | None = None,
    schema_version: str | None = None,
    priority: str | None = None,
) -> None:
    if not AGENT_HMAC_SIGNING_ENABLED:
        return
    if not x_agent_signature:
        LOGGER.warning("protocol-bus-mcp rejected sender=%s: missing X-Agent-Signature", sender)
        raise HTTPException(status_code=401, detail="missing agent signature")
    secret = _agent_hmac_secret(sender)
    if not secret:
        LOGGER.warning("protocol-bus-mcp rejected sender=%s: no HMAC secret configured", sender)
        raise HTTPException(status_code=401, detail="agent signing secret not configured")
    require_envelope = ENVIRONMENT in {"production", "prod"} or AGENT_HMAC_STRICT_ENVELOPE
    if not verify_agent_message(
        sender,
        secret,
        payload,
        x_agent_signature,
        max_age_seconds=AGENT_HMAC_MAX_AGE_SECONDS,
        recipient=_canonical_recipient_for_hmac(recipient),
        protocol=protocol,
        correlation_id=correlation_id,
        schema_version=schema_version,
        priority=priority,
        require_envelope=require_envelope,
    ):
        LOGGER.warning("protocol-bus-mcp rejected sender=%s: invalid agent signature", sender)
        raise HTTPException(status_code=401, detail="invalid agent signature")


async def _cleanup_replay_and_dedup(redis_client: Any, correlation_id: str) -> None:
    delete_fn = getattr(redis_client, "delete", None)
    if not callable(delete_fn):
        return
    replay_prefix = getattr(protocol_guard, "REPLAY_KEY_PREFIX", "replay:")
    for key in (f"{replay_prefix}{correlation_id}", f"mcp:dedup:{correlation_id}"):
        try:
            await delete_fn(key)
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("protocol-bus-mcp cleanup of %s skipped: %s", key, exc)


async def _check_replay_and_dedup(
    redis_client: Any,
    envelope: MessageEnvelope,
    payload: SendMessageRequest,
    channels: list[str],
) -> JSONResponse | None:
    try:
        await protocol_guard.check_replay(
            envelope.correlation_id, redis_client, ttl_seconds=REPLAY_TTL_SECONDS
        )
    except protocol_guard.ReplayDetectedError as exc:
        MESSAGES_REPLAYED.labels(protocol=payload.protocol).inc()
        LOGGER.warning("protocol-bus-mcp: replay rejected correlation_id=%s", envelope.correlation_id)
        raise HTTPException(
            status_code=409,
            detail=f"replay detected for correlation_id: {envelope.correlation_id}",
        ) from exc
    except Exception as exc:
        LOGGER.exception("protocol-bus-mcp: replay check failed: %s", exc)
        raise HTTPException(status_code=503, detail="Replay detection service unavailable") from exc

    dedup_key = f"mcp:dedup:{envelope.correlation_id}"
    try:
        already_seen = not await redis_client.set(
            dedup_key, "1", nx=True, ex=MESSAGE_DEDUP_TTL_SECONDS
        )
    except Exception as exc:
        LOGGER.exception("protocol-bus-mcp: dedup check failed: %s", exc)
        raise HTTPException(status_code=503, detail="Dedup service unavailable") from exc
    if already_seen:
        MESSAGES_DEDUPLICATED.labels(protocol=payload.protocol).inc()
        LOGGER.info("protocol-bus-mcp: duplicate message rejected correlation_id=%s", envelope.correlation_id)
        return JSONResponse(
            status_code=200,
            content={
                "message_id": envelope.message_id,
                "schema_version": payload.schema_version,
                "protocol": payload.protocol,
                "channels": channels,
                "queued_at": envelope.timestamp,
                "deduplicated": True,
            },
        )
    return None


async def _enforce_backpressure(redis_client: Any, channels: list[str], *, use_pipeline: bool) -> None:
    try:
        if use_pipeline:
            async with redis_client.pipeline(transaction=False) as pipe:
                for channel in channels:
                    pipe.xlen(channel)
                depths = await pipe.execute()
            queue_depths = dict(zip(channels, depths, strict=True))
        else:
            queue_depths = {channel: await redis_client.xlen(channel) for channel in channels}
    except Exception as exc:
        LOGGER.exception("protocol-bus-mcp: backpressure check failed: %s", exc)
        raise HTTPException(status_code=503, detail="Backpressure service unavailable") from exc
    for channel, queue_depth in queue_depths.items():
        if queue_depth > BACKPRESSURE_QUEUE_LIMIT:
            LOGGER.warning(
                "protocol-bus-mcp: backpressure triggered channel=%s queue_depth=%d limit=%d",
                channel, queue_depth, BACKPRESSURE_QUEUE_LIMIT,
            )
            raise HTTPException(
                status_code=503,
                detail="queue backpressure limit exceeded; retry later",
                headers={"Retry-After": "5"},
            )


async def _publish_message(
    redis_client: Any,
    channels: list[str],
    envelope_json: str,
    payload: SendMessageRequest,
    protocol_payload: dict[str, Any],
    body: dict[str, Any],
    *,
    use_pipeline: bool,
    correlation_id: str | None = None,
) -> None:
    fields = {"envelope": envelope_json, "payload": json.dumps(protocol_payload), "sender": payload.sender}
    try:
        if use_pipeline:
            async with redis_client.pipeline(transaction=False) as pipe:
                for channel in channels:
                    pipe.xadd(channel, fields, maxlen=MAX_STREAM_LEN, approximate=True)
                await pipe.execute()
        else:
            for channel in channels:
                await redis_client.xadd(channel, fields, maxlen=MAX_STREAM_LEN, approximate=True)
        MESSAGES_QUEUED.labels(protocol=payload.protocol).inc()
    except Exception as exc:
        if correlation_id:
            await _cleanup_replay_and_dedup(redis_client, correlation_id)
        try:
            await _write_dlq(redis_client, payload.protocol, body, str(exc))
        except Exception as dlq_exc:  # noqa: BLE001
            LOGGER.warning("protocol-bus-mcp dlq write failed after publish error: %s", dlq_exc)
        app.state.redis_ready = False
        LOGGER.exception("protocol-bus-mcp failed to publish protocol message")
        raise HTTPException(status_code=503, detail="failed to publish message") from exc


@app.post("/send")
async def send_message(
    request: Request,
    x_agent_id: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
    x_agent_signature: str | None = Header(default=None),
) -> JSONResponse:
    _require_mcp_api_key(x_api_key)
    raw_body = await _read_bounded_body(request, MAX_MESSAGE_BYTES)
    body, payload = _parse_send_request(raw_body)
    if (x_agent_id or "").strip() != payload.sender:
        LOGGER.warning(
            "protocol-bus-mcp rejected sender mismatch header=%s sender=%s",
            (x_agent_id or "").strip(), payload.sender,
        )
        raise HTTPException(status_code=403, detail="sender identity mismatch")
    _verify_agent_signature(
        payload.sender,
        payload.payload,
        x_agent_signature,
        recipient=payload.recipient,
        protocol=payload.protocol,
        correlation_id=payload.correlation_id,
        schema_version=payload.schema_version,
        priority=payload.priority,
    )

    recipients = _normalized_recipients(payload.recipient)
    channels = _resolve_channels(payload.protocol, recipients)
    try:
        protocol_payload = _validate_protocol_payload(payload.protocol, payload.payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=sanitize_validation_errors(exc.errors())) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    envelope = MessageEnvelope(
        message_id=f"msg-{uuid.uuid4()}",
        schema_version=payload.schema_version,
        protocol=payload.protocol,
        sender=payload.sender,
        recipient=recipients if len(recipients) > 1 else recipients[0],
        correlation_id=payload.correlation_id or f"corr-{uuid.uuid4()}",
        priority=payload.priority,
        timestamp=datetime.now(UTC).isoformat(),
        payload=protocol_payload,
        traceparent=payload.traceparent or request.headers.get("traceparent"),
        tracestate=payload.tracestate or request.headers.get("tracestate"),
    )
    envelope_json = json.dumps(envelope.model_dump(mode="json"))

    with mission_log_context(_extract_mission_id_for_log(protocol_payload, envelope.correlation_id)):
        redis_client = await _get_or_reconnect_redis(app)
        if redis_client is None or not bool(getattr(app.state, "redis_ready", False)):
            raise HTTPException(status_code=503, detail="redis unavailable")
        use_pipeline = len(channels) > 1 and callable(getattr(redis_client, "pipeline", None))
        await _enforce_backpressure(redis_client, channels, use_pipeline=use_pipeline)
        dedup_response = await _check_replay_and_dedup(redis_client, envelope, payload, channels)
        if dedup_response is not None:
            return dedup_response
        await _publish_message(
            redis_client,
            channels,
            envelope_json,
            payload,
            protocol_payload,
            body,
            use_pipeline=use_pipeline,
            correlation_id=envelope.correlation_id,
        )
        return JSONResponse(
            status_code=200,
            content={
                "message_id": envelope.message_id,
                "schema_version": payload.schema_version,
                "protocol": payload.protocol,
                "channels": channels,
                "queued_at": envelope.timestamp,
            },
        )
