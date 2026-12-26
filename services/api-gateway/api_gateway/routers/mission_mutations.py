"""Mission creation, state transition, and live SSE state stream router."""

from __future__ import annotations

import sys
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, cast

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import StreamingResponse

from shared_runtime.mission_vault import load_vault, split_vault, store_vault, vault_key

from ..schemas import MissionCreate, MissionRecord, MissionStateUpdate


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


async def stream_state_events(
    mission_id: str | None = Query(default=None, min_length=1),
    include_agent_events: bool = Query(default=True),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> StreamingResponse:
    gw = _gw()
    gw._require_operator_access(
        x_api_key=x_api_key,
        authorization=authorization,
        enforce_oidc_regardless_of_operator_flag=True,
    )

    redis_client = getattr(gw.app.state, "redis", None)
    if redis_client is None:
        raise HTTPException(status_code=503, detail="redis dependency is not installed")
    try:
        gw.app.state.redis_ready = bool(await redis_client.ping())
    except (ConnectionError, TimeoutError, OSError, gw._RedisConnectionError) as exc:
        gw.app.state.redis_ready = False
        gw.LOGGER.warning("stream_state_events redis ping failed: %s", exc)
        raise HTTPException(status_code=503, detail="redis unavailable") from exc

    max_connections = max(1, int(getattr(gw, "GATEWAY_MAX_SSE_CONNECTIONS", 50)))
    active = int(getattr(gw.app.state, "active_sse_connections", 0))
    if active >= max_connections:
        raise HTTPException(
            status_code=503,
            detail="SSE stream capacity reached",
            headers={"Retry-After": "5"},
        )

    gw.app.state.active_sse_connections = active + 1
    gw.LIVE_STREAM_CONNECTIONS.inc()
    headers = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    raw_generator = gw._state_stream_sse_generator(
        redis_client,
        mission_id=mission_id,
        include_agent_events=include_agent_events,
        last_event_id=last_event_id,
    )

    async def _bounded_generator() -> AsyncIterator[str]:
        try:
            async for chunk in raw_generator:
                yield chunk
        finally:
            current = int(getattr(gw.app.state, "active_sse_connections", 0))
            gw.app.state.active_sse_connections = max(0, current - 1)

    return StreamingResponse(_bounded_generator(), media_type="text/event-stream", headers=headers)


def _prepare_and_scan_mission_payload(
    gw: Any,
    payload: MissionCreate,
    provisional_id: str,
) -> tuple[MissionCreate, dict[str, Any]]:
    normalized_metadata = gw._normalize_mission_metadata(
        payload.metadata,
        mission_id=provisional_id,
        requested_target_language=payload.requested_target_language,
    )
    normalized_metadata, vault_secrets = split_vault(normalized_metadata)
    if payload.source_code:
        normalized_metadata["source_code"] = payload.source_code
    normalized_metadata = gw._apply_mission_classification(payload, normalized_metadata)
    payload = payload.model_copy(update={"metadata": normalized_metadata})

    prompt_input_scan = gw._build_prompt_input_scan(payload)
    normalized_metadata["prompt_input_scan"] = prompt_input_scan
    normalized_metadata["contains_prompt_injection_risk"] = prompt_input_scan[
        "has_prompt_injection_risk"
    ]
    if prompt_input_scan["has_prompt_injection_risk"]:
        normalized_metadata["prompt_injection_attack_types"] = prompt_input_scan["attack_types"]
        if gw._should_block_prompt_input_scan(prompt_input_scan):
            raise HTTPException(
                status_code=422,
                detail=(
                    "mission input failed prompt-injection validation "
                    f"({prompt_input_scan['max_risk_level']} risk)"
                ),
            )

    sensitive_input_scan = gw._build_sensitive_input_scan(payload)
    normalized_metadata["sensitive_input_scan"] = sensitive_input_scan
    normalized_metadata["contains_sensitive_input"] = sensitive_input_scan["has_sensitive_input"]
    if sensitive_input_scan["has_sensitive_input"]:
        normalized_metadata["sensitive_input_pii_types"] = sensitive_input_scan["pii_types"]
        current_classification = str(normalized_metadata.get("data_classification") or "").upper()
        if current_classification not in {"TIER_2_SENSITIVE", "TIER_3_REGULATED"}:
            normalized_metadata["data_classification"] = "TIER_2_SENSITIVE"
    else:
        normalized_metadata.setdefault("data_classification", "TIER_1_INTERNAL")

    return payload.model_copy(update={"metadata": normalized_metadata}), vault_secrets


async def _handle_persist_failure(
    gw: Any,
    redis_client: Any,
    mission_id: str,
    idempotency_redis_key: str | None,
    req_hash: str | None,
    vault_secrets: dict[str, Any],
    exc: Exception,
) -> None:
    gw.LOGGER.warning("mission %s upstream persist failed: %s", mission_id, exc)
    if idempotency_redis_key:
        await gw._save_idempotency_record(
            redis_client,
            idempotency_redis_key,
            {
                "status": "upstream_unknown",
                "request_hash": req_hash,
                "mission_id": mission_id,
                "last_error": str(exc),
            },
        )
    elif vault_secrets and callable(getattr(redis_client, "delete", None)):
        try:
            await redis_client.delete(vault_key(mission_id))
        except Exception as cleanup_exc:
            gw.LOGGER.debug(
                "failed to delete orphaned vault key for %s: %s", mission_id, cleanup_exc
            )


def _merge_persisted_mission_payload(
    gw: Any,
    mission_id: str,
    mission_payload: dict[str, Any],
    persisted: dict[str, Any],
    created_at: str,
) -> None:
    persisted_metadata = persisted.get("metadata")
    mission_payload.update(
        {
            "state": str(persisted.get("state", "QUEUED")),
            "created_at": str(persisted.get("created_at", created_at)),
            "metadata": (
                persisted_metadata
                if isinstance(persisted_metadata, dict)
                else mission_payload["metadata"]
            ),
            "project_id": str(
                persisted.get("project_id")
                or mission_payload["metadata"].get("project_id")
                or mission_payload["project_id"]
                or gw._resolve_project_id(mission_payload["metadata"], mission_id=mission_id)
            ),
            "lifecycle_engine": (
                persisted.get("lifecycle_engine")
                or (
                    persisted_metadata.get("lifecycle_engine")
                    if isinstance(persisted_metadata, dict)
                    else None
                )
                or mission_payload.get("lifecycle_engine")
            ),
        }
    )


async def _record_idempotency_completion(
    gw: Any,
    redis_client: Any,
    idempotency_redis_key: str | None,
    req_hash: str | None,
    mission_id: str,
    mission_payload: dict[str, Any],
) -> None:
    if not idempotency_redis_key:
        return
    try:
        await gw._save_idempotency_record(
            redis_client,
            idempotency_redis_key,
            {
                "status": "completed",
                "request_hash": req_hash,
                "mission_id": mission_id,
                "mission": mission_payload,
            },
        )
    except (ConnectionError, TimeoutError, OSError, gw._RedisConnectionError) as exc:
        gw.LOGGER.warning(
            "mission %s queued but failed to persist idempotency completion: %s",
            mission_id,
            exc,
        )


async def create_mission(
    payload: MissionCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> MissionRecord:
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    redis_client = getattr(gw.app.state, "redis", None)
    if redis_client is None:
        raise HTTPException(status_code=503, detail="redis dependency is not installed")
    try:
        gw.app.state.redis_ready = bool(await redis_client.ping())
    except (ConnectionError, TimeoutError, OSError, gw._RedisConnectionError) as exc:
        gw.LOGGER.warning("create_mission redis ping failed: %s", exc)
        raise HTTPException(status_code=503, detail="redis unavailable") from exc

    provisional_id = f"mission-{uuid.uuid4()}"
    payload, vault_secrets = _prepare_and_scan_mission_payload(gw, payload, provisional_id)

    mission_id: str | None = provisional_id
    idempotency_redis_key = None
    req_hash = None

    if idempotency_key:
        caller_scope = gw._derive_caller_scope(
            x_api_key=x_api_key,
            authorization=authorization,
        )
        if caller_scope:
            mission_id, existing = await gw._handle_mission_idempotency(
                redis_client,
                idempotency_key,
                payload,
                provisional_id,
                caller_scope=caller_scope,
            )
        else:
            mission_id, existing = await gw._handle_mission_idempotency(
                redis_client, idempotency_key, payload, provisional_id
            )
        if existing:
            if vault_secrets and not await load_vault(redis_client, existing.mission_id):
                await store_vault(redis_client, existing.mission_id, vault_secrets)
            return cast(MissionRecord, existing)
        idempotency_redis_key = (
            gw._idempotency_redis_key(idempotency_key.strip(), caller_scope=caller_scope)
            if caller_scope
            else gw._idempotency_redis_key(idempotency_key.strip())
        )
        req_hash = gw._request_hash(payload)

    assert mission_id is not None
    await store_vault(redis_client, mission_id, vault_secrets)

    created_at = datetime.now(UTC).isoformat()
    mission_payload = gw._prepare_initial_mission_payload(mission_id, payload, created_at)

    try:
        persisted = await gw._persist_mission_upstream(
            mission_id, payload, mission_payload["metadata"], created_at
        )
    except Exception as exc:
        await _handle_persist_failure(
            gw, redis_client, mission_id, idempotency_redis_key, req_hash, vault_secrets, exc
        )
        raise

    _merge_persisted_mission_payload(gw, mission_id, mission_payload, persisted, created_at)
    await gw._emit_intake_telemetry(redis_client, mission_id, mission_payload)
    await _record_idempotency_completion(
        gw, redis_client, idempotency_redis_key, req_hash, mission_id, mission_payload
    )
    return MissionRecord(**mission_payload)


async def update_mission_state(
    mission_id: str,
    payload: MissionStateUpdate,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    safe_mission_id = gw._validate_path_identifier(mission_id, "mission_id")
    if x_api_key and not gw.GATEWAY_ADMIN_BYPASS and gw.AUTH_MODE in {"api_key", "hybrid"}:
        matched_roles = gw._match_gateway_api_key(x_api_key)
        if matched_roles is not None and "mutate" not in matched_roles:
            raise HTTPException(status_code=403, detail="insufficient role for endpoint")
    forward_headers = gw._resolve_mutation_forward_headers(
        x_api_key=x_api_key,
        authorization=authorization,
    )

    try:
        async with gw._create_internal_client(timeout=4.0) as client:
            response = await client.post(
                f"{gw.ORCHESTRATOR_URL}/missions/{safe_mission_id}/state",
                json=payload.model_dump(),
                headers=forward_headers,
            )
    except gw.httpx.RequestError as exc:
        gw.LOGGER.exception(
            "orchestrator mission state update failed for mission %s", safe_mission_id
        )
        raise HTTPException(status_code=502, detail="orchestrator unavailable") from exc

    if response.status_code in {401, 403}:
        try:
            detail = response.json().get("detail")
        except (ValueError, TypeError, AttributeError):
            detail = "unauthorized"
        raise HTTPException(status_code=response.status_code, detail=detail)
    if response.status_code == 404:
        raise HTTPException(status_code=404, detail="mission not found")
    if 400 <= response.status_code < 500:
        raise HTTPException(
            status_code=response.status_code,
            detail=gw._extract_upstream_detail(response, "orchestrator mutation rejected"),
        )
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="orchestrator mutation failed")
    try:
        return cast(dict[str, Any], response.json())
    except (ValueError, TypeError) as exc:
        gw.LOGGER.warning(
            "orchestrator returned invalid JSON for mission %s state update: %s",
            safe_mission_id,
            exc,
        )
        raise HTTPException(status_code=502, detail="orchestrator returned invalid JSON") from exc


def build_mission_mutations_router() -> APIRouter:
    router = APIRouter(tags=["missions"])
    router.get("/v1/stream/state")(stream_state_events)
    router.post("/v1/missions", status_code=201)(create_mission)
    router.post("/v1/missions/{mission_id}/state")(update_mission_state)
    return router
