"""Mission metadata, protocol envelope, idempotency, and intake telemetry helpers."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import uuid
from datetime import UTC, datetime
from typing import Any, cast

from fastapi import HTTPException

from shared_runtime.agent_keys import normalize_agent_id
from shared_runtime.mission_types import (
    UnknownMissionTypeError,
    normalize_data_classification,
    normalize_depth_mode,
    normalize_mission_type,
    normalize_output_mode,
)
from shared_runtime.mission_vault import strip_vault
from shared_runtime.project_identity import (
    normalize_project_id as _shared_normalize_project_id,
)
from shared_runtime.project_identity import (
    resolve_project_id as _shared_resolve_project_id,
)
from shared_runtime.protocol import (
    ProtocolValidationError,
    load_event_schema,
    load_topics,
    parse_date_time,
    validate_envelope,
)
from shared_runtime.redis_stream_consumer import inject_stream_trace_fields

from .schemas import MissionCreate, MissionRecord
from .security_scans import _PROMPT_RISK_PRIORITY


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


def env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def active_lifecycle_engine_name() -> str:
    gw = _gw()
    if env_bool("MISSION_FLOW_V2_ENABLED", True):
        return str(gw.LIFECYCLE_ENGINE_MISSION_FLOW_V2)
    if env_bool("LANGGRAPH_ENABLED", False):
        return str(gw.LIFECYCLE_ENGINE_LANGGRAPH)
    return str(gw.LIFECYCLE_ENGINE_LEGACY_V1)


def parse_date_time_value(value: str) -> datetime:
    return parse_date_time(value)


def load_gateway_event_schema() -> dict[str, Any]:
    gw = _gw()
    return load_event_schema(gw.EVENT_SCHEMA_PATH)


def load_gateway_topics() -> set[str]:
    gw = _gw()
    return load_topics(gw.TOPICS_PATH)


def validate_gateway_envelope(envelope: dict[str, Any]) -> None:
    gw = _gw()
    validate_envelope(
        envelope,
        schema=gw._load_event_schema(),
        topics=gw._load_topics(),
        payload_ref_pattern=gw.PAYLOAD_REF_PATTERN,
    )


def build_envelope(
    *,
    correlation_id: str,
    payload_ref: str,
    traceparent: str | None = None,
    tracestate: str | None = None,
) -> dict[str, Any]:
    gw = _gw()
    envelope = {
        "event_id": f"evt-{uuid.uuid4()}",
        "topic": gw.INTAKE_TOPIC,
        "timestamp": datetime.now(UTC).isoformat(),
        "producer": "api-gateway",
        "correlation_id": correlation_id,
        "payload_ref": payload_ref,
        "schema": "missions.intake.v1",
        "priority": "NORMAL",
    }
    if traceparent:
        envelope["traceparent"] = traceparent
    if tracestate:
        envelope["tracestate"] = tracestate
    try:
        from thefactory_common.tracing import inject_envelope_trace_context

        inject_envelope_trace_context(envelope)
    except Exception as exc:
        gw.LOGGER.debug("failed to inject trace context into envelope: %s", exc)
    gw._validate_envelope(envelope)
    return envelope


def request_hash(payload: MissionCreate) -> str:
    canonical = json.dumps(payload.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def normalize_gateway_agent_id(value: Any) -> str | None:
    return normalize_agent_id(value)


def normalize_language(value: str | None) -> str:
    return value.strip().lower() if isinstance(value, str) else ""


def normalize_project_id(value: Any, *, fallback: str = "project-unknown") -> str:
    return _shared_normalize_project_id(value, fallback=fallback)


def resolve_project_id(metadata: dict[str, Any], *, mission_id: str) -> str:
    return _shared_resolve_project_id(metadata, mission_id=mission_id)


def resolve_pod_manager_agent(requested_target_language: str | None) -> str:
    gw = _gw()
    normalized_language = normalize_language(requested_target_language)
    return str(
        gw.POD_MANAGER_BY_LANGUAGE.get(normalized_language, gw.DEFAULT_POD_MANAGER_AGENT_ID)
    )


def normalize_mission_metadata(
    metadata: Any,
    *,
    mission_id: str | None = None,
    requested_target_language: str | None,
) -> dict[str, Any]:
    gw = _gw()
    if metadata is None:
        normalized: dict[str, Any] = {}
    elif isinstance(metadata, dict):
        normalized = dict(metadata)
    else:
        raise HTTPException(status_code=422, detail="metadata must be an object")

    provided_agent = normalize_gateway_agent_id(
        normalized.get("agent_id")
        or normalized.get("selected_agent_id")
        or normalized.get("target_agent_id")
        or normalized.get("assigned_agent_id")
    )
    if provided_agent is not None and provided_agent != gw.PM_AGENT_ID:
        raise HTTPException(
            status_code=422,
            detail=(
                "mission intake must route through AGENT-01-PM; "
                "set agent_id/selected_agent_id to AGENT-01-PM"
            ),
        )

    chain_trace = normalized.get("chain_trace")
    if isinstance(chain_trace, list):
        normalized_chain_trace = [record for record in chain_trace if isinstance(record, dict)]
    else:
        normalized_chain_trace = []

    if not any(
        str(record.get("event_type", "")) == "MISSION_PM_INTAKE"
        for record in normalized_chain_trace
    ):
        normalized_chain_trace.append(
            {
                "event_type": "MISSION_PM_INTAKE",
                "agent_id": gw.PM_AGENT_ID,
                "details": {"source": "api-gateway-intake"},
            }
        )

    normalized["routing_version"] = gw.ROUTING_VERSION
    normalized["lifecycle_engine"] = gw._active_lifecycle_engine_name()
    normalized["routing_enforced"] = True
    normalized["intake_agent_id"] = gw.PM_AGENT_ID
    normalized["executive_agent_id"] = gw.CEO_AGENT_ID
    normalized["expected_pod_manager_agent_id"] = resolve_pod_manager_agent(
        requested_target_language
    )
    normalized["agent_id"] = gw.PM_AGENT_ID
    normalized["selected_agent_id"] = gw.PM_AGENT_ID
    explicit_project_id = normalized.get("project_id")
    if isinstance(explicit_project_id, str) and explicit_project_id.strip():
        normalized["project_id"] = normalize_project_id(
            explicit_project_id,
            fallback="project-unknown",
        )
    else:
        source = normalized.get("source")
        if isinstance(source, str) and source.strip():
            normalized["project_id"] = normalize_project_id(
                source,
                fallback="project-unknown",
            )
        else:
            normalized.pop("project_id", None)
    if "project_name" not in normalized:
        source = normalized.get("source")
        if isinstance(source, str) and source.strip():
            normalized["project_name"] = source.strip()
    normalized["chain_trace"] = normalized_chain_trace
    normalized["last_chain_event_type"] = "MISSION_PM_INTAKE"
    normalized["last_chain_event_at"] = None
    return normalized


def apply_mission_classification(
    payload: MissionCreate,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """Stamp official type/mode/classification onto metadata for the orchestrator."""
    try:
        raw_type = (
            payload.mission_type
            if payload.mission_type is not None
            else metadata.get("mission_type")
        )
        mission_type = normalize_mission_type(raw_type)
        raw_output = (
            payload.output_mode
            if payload.output_mode is not None
            else metadata.get("output_mode")
        )
        if not str(raw_output or "").strip() and mission_type == "PORT":
            output_mode = "FULL_TRANSFORMATION"
        elif not str(raw_output or "").strip() and mission_type == "ANALYZE_ONLY":
            output_mode = "ANALYZE_ONLY"
        else:
            output_mode = normalize_output_mode(raw_output)
        depth_mode = normalize_depth_mode(
            payload.depth_mode if payload.depth_mode is not None else metadata.get("depth_mode")
        )
        data_classification = normalize_data_classification(
            payload.data_classification
            if payload.data_classification is not None
            else metadata.get("data_classification")
        )
    except UnknownMissionTypeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    metadata["mission_type"] = mission_type
    metadata["output_mode"] = output_mode
    metadata["depth_mode"] = depth_mode
    metadata["data_classification"] = data_classification
    return metadata


def should_block_prompt_input_scan(scan: dict[str, Any]) -> bool:
    gw = _gw()
    if gw.PROMPT_GUARD_MODE != "block":
        return False
    detected = _PROMPT_RISK_PRIORITY.get(str(scan.get("max_risk_level") or "low"), 0)
    threshold = _PROMPT_RISK_PRIORITY.get(gw.PROMPT_GUARD_BLOCK_LEVEL, 3)
    return detected >= threshold


def derive_caller_scope(
    *,
    x_api_key: Any = None,
    authorization: Any = None,
) -> str | None:
    """Derive a caller identity string for idempotency scoping.

    Ignores non-string defaults (e.g. FastAPI ``Header(...)`` markers when route
    handlers are invoked directly in unit tests).
    """
    if isinstance(authorization, str) and authorization.strip():
        return f"auth:{authorization.strip()}"
    if isinstance(x_api_key, str) and x_api_key.strip():
        return f"api_key:{x_api_key.strip()}"
    return None


def idempotency_redis_key(
    idempotency_key: str,
    *,
    caller_scope: str | None = None,
) -> str:
    gw = _gw()
    digest = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
    if isinstance(caller_scope, str) and caller_scope.strip():
        scope_digest = hashlib.sha256(caller_scope.strip().encode("utf-8")).hexdigest()
        return f"{gw.IDEMPOTENCY_KEY_PREFIX}:{scope_digest}:{digest}"
    return f"{gw.IDEMPOTENCY_KEY_PREFIX}:{digest}"


async def load_idempotency_record(redis_client: Any, redis_key: str) -> dict[str, Any] | None:
    raw = await redis_client.get(redis_key)
    if not raw:
        return None
    try:
        record = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return record if isinstance(record, dict) else None


async def save_idempotency_record(
    redis_client: Any,
    redis_key: str,
    record: dict[str, Any],
    *,
    nx: bool = False,
) -> bool:
    gw = _gw()
    ttl = (
        gw.IDEMPOTENCY_PROCESSING_TTL_SECONDS
        if record.get("status") == "processing"
        else gw.IDEMPOTENCY_TTL_SECONDS
    )
    saved = await redis_client.set(
        redis_key,
        json.dumps(record),
        ex=ttl,
        nx=nx,
    )
    return bool(saved)


async def reconcile_idempotent_mission(
    redis_client: Any,
    redis_key: str,
    req_hash: str,
    mission_id: str,
) -> MissionRecord | None:
    gw = _gw()
    try:
        existing_mission = await gw._proxy_get_internal(f"/missions/{mission_id}")
    except HTTPException as exc:
        if exc.status_code == 404:
            return None
        raise

    mission_record = MissionRecord(**existing_mission)
    if not mission_record.project_id:
        mission_record.project_id = gw._resolve_project_id(
            mission_record.metadata,
            mission_id=mission_record.mission_id,
        )
    await gw._save_idempotency_record(
        redis_client,
        redis_key,
        {
            "status": "completed",
            "request_hash": req_hash,
            "mission_id": mission_id,
            "mission": mission_record.model_dump(mode="json"),
        },
    )
    return mission_record


def prepare_initial_mission_payload(
    mission_id: str,
    payload: MissionCreate,
    created_at: str,
) -> dict[str, Any]:
    """Construct the initial mission data structure."""
    mission_payload = {
        "mission_id": mission_id,
        "prompt": payload.prompt,
        "requested_target_language": payload.requested_target_language,
        "metadata": payload.metadata,
        "project_id": payload.metadata.get("project_id"),
        "lifecycle_engine": payload.metadata.get("lifecycle_engine"),
        "created_at": created_at,
        "state": "INTAKE",
    }
    metadata_dict = cast(dict[str, Any], mission_payload["metadata"])
    chain_trace = metadata_dict.get("chain_trace")
    if isinstance(chain_trace, list):
        for entry in chain_trace:
            if (
                isinstance(entry, dict)
                and str(entry.get("event_type", "")) == "MISSION_PM_INTAKE"
                and not entry.get("ts")
            ):
                entry["ts"] = created_at
    metadata_dict["last_chain_event_at"] = created_at
    return mission_payload


async def emit_intake_telemetry(
    redis_client: Any,
    mission_id: str,
    mission_payload: dict[str, Any],
) -> None:
    """Publish mission intake event to the Protocol Bus."""
    gw = _gw()
    payload_ref = f"registry://missions/{mission_id}/intake"
    scrubbed_payload = dict(mission_payload)
    if isinstance(scrubbed_payload.get("metadata"), dict):
        scrubbed_payload["metadata"] = strip_vault(scrubbed_payload["metadata"])
    try:
        envelope = gw._build_envelope(correlation_id=mission_id, payload_ref=payload_ref)
        stream_fields = inject_stream_trace_fields(
            {"envelope": json.dumps(envelope), "payload": json.dumps(scrubbed_payload)},
            fallback_traceparent=envelope.get("traceparent"),
        )
        await redis_client.xadd(
            gw.INTAKE_STREAM,
            stream_fields,
            maxlen=gw.MAX_STREAM_LEN,
            approximate=True,
        )
    except (ProtocolValidationError, json.JSONDecodeError) as exc:
        gw.LOGGER.warning(
            "mission intake telemetry envelope validation failed for %s: %s",
            mission_id,
            exc,
        )
    except (ConnectionError, TimeoutError, OSError, gw._RedisConnectionError) as exc:
        gw.LOGGER.warning("failed to publish mission intake telemetry for %s: %s", mission_id, exc)


async def handle_mission_idempotency(
    redis_client: Any,
    idempotency_key: str,
    payload: MissionCreate,
    provisional_mission_id: str,
    *,
    caller_scope: str | None = None,
) -> tuple[str | None, MissionRecord | None]:
    """Process idempotency logic and return (mission_id, existing_record)."""
    gw = _gw()
    trimmed_key = idempotency_key.strip()
    if not trimmed_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key must not be empty")
    if len(trimmed_key) > 256:
        raise HTTPException(status_code=400, detail="Idempotency-Key must be <= 256 characters")

    req_hash = gw._request_hash(payload)
    redis_key = (
        gw._idempotency_redis_key(trimmed_key, caller_scope=caller_scope)
        if caller_scope
        else gw._idempotency_redis_key(trimmed_key)
    )

    in_progress_record = {
        "status": "processing",
        "request_hash": req_hash,
        "mission_id": provisional_mission_id,
    }

    acquired = await gw._save_idempotency_record(
        redis_client,
        redis_key,
        in_progress_record,
        nx=True,
    )
    if not acquired:
        existing = await gw._load_idempotency_record(redis_client, redis_key)
        if existing is None:
            await gw.asyncio.sleep(0.05)
            acquired = await gw._save_idempotency_record(
                redis_client,
                redis_key,
                in_progress_record,
                nx=True,
            )
            if not acquired:
                raise HTTPException(
                    status_code=409,
                    detail="request with this Idempotency-Key is in progress",
                )
        else:
            if existing.get("request_hash") != req_hash:
                raise HTTPException(
                    status_code=409,
                    detail="Idempotency-Key reuse detected with different payload",
                )
            if existing.get("status") == "completed" and isinstance(existing.get("mission"), dict):
                return None, MissionRecord(**existing["mission"])

            existing_id = str(existing.get("mission_id") or "").strip()
            if existing.get("status") == "upstream_unknown" and existing_id:
                reconciled = await gw._reconcile_idempotent_mission(
                    redis_client, redis_key, req_hash, existing_id
                )
                if reconciled is not None:
                    return None, reconciled
                return existing_id, None
            raise HTTPException(
                status_code=409,
                detail="request with this Idempotency-Key is in progress",
            )

    return provisional_mission_id, None
