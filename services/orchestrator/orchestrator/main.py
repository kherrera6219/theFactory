from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from shared_runtime.errors import FactoryError
from shared_runtime.http_errors import install_standard_error_handlers
from shared_runtime.logging_config import configure_logging
from shared_runtime.structured_logging import (
    configure_structured_logging,
    install_mission_log_context_middleware,
)

from . import (  # noqa: F401  (re-exported for callers/tests)
    app_lifecycle,
    milvus_store,
    neo4j_store,
    object_store,
    qdrant_store,
    storage,
)
from .agent_registry import (  # noqa: F401  (used by callers via _main)
    AGENT_REGISTRY,
    normalize_language,
)
from .app_lifecycle import (  # noqa: F401  (re-exported for callers/tests)
    _DELTA_PASS_RESULTS,
    DELTA_AUDIT_GATE_KEY,
    LIFECYCLE_RECOVERY_MAX_MISSIONS,
    LIFECYCLE_RECOVERY_RETRY_SECONDS,
    ORCHESTRATOR_BUS_AGENT_ID,
    knowledge_lake_refresh_loop,
    knowledge_pack_worker_loop,
    probe_jaeger_ready,
    probe_optional_stores,
)
from .app_lifecycle import fetch_existing_mission as _fetch_existing_mission  # noqa: F401
from .app_lifecycle import handle_rho_traffic_control as _handle_rho_traffic_control
from .app_lifecycle import langgraph_runtime_payload as _langgraph_runtime_payload
from .app_lifecycle import mission_id_from_delta as _mission_id_from_delta  # noqa: F401
from .app_lifecycle import probe_jaeger as _probe_jaeger  # noqa: F401
from .app_lifecycle import run_bounded_probe as _run_bounded_probe  # noqa: F401
from .app_lifecycle import run_optional_mirror_write as _run_optional_mirror_write  # noqa: F401
from .auth import require_roles  # noqa: F401  (re-exported for callers)

# Heartbeat synthesis lives in heartbeat_service. Re-exported here because
# routes and tests reach them as orchestrator.main attributes.
from .heartbeat_service import (  # noqa: F401
    AGENT_AUTOFILL_NON_POD_HEARTBEATS,
    AGENT_HEARTBEAT_INTERVAL_SECONDS,
    AGENT_HEARTBEAT_STALE_SECONDS,
    _build_non_pod_heartbeat_payloads,
    _emit_agent_telemetry_event,
    _state_for_agent,
    _upsert_agent_heartbeat,
    _workload_for_agent,
    agent_heartbeat_loop,
)
from .lifecycle_recovery import lifecycle_recovery_loop
from .models import (
    AgentHeartbeatUpsert,  # noqa: F401
    MissionRecord,
)
from .orchestrator_metrics import (
    REQUEST_COUNTER,
    REQUEST_LATENCY,
    refresh_active_mission_metrics,
)
from .protocol import EnvelopeValidator, ProtocolValidationError  # noqa: F401
from .review_policy import (
    REVIEW_APPROVAL_STORAGE_BACKEND,  # noqa: F401
    _review_approval_digest,  # noqa: F401
    _review_approval_id,  # noqa: F401
    _review_approval_record_path,  # noqa: F401
    _sanitize_review_text,  # noqa: F401
)
from .routes._deps import (
    INTERNAL_AUTH,
    INTERNAL_AUTH_DEP,
    MUTATION_AUTH,
    MUTATION_AUTH_DEP,
    READ_AUTH,
    READ_AUTH_DEP,
    SETTINGS,
)
from .runtime import (
    emit_state_event as _emit_state_event,
)
from .runtime import (
    ensure_runtime_ready,
    runtime_self_heal_loop,
    stale_consumer_reap_loop,
    start_lifecycle_task,  # noqa: F401  (re-exported for route modules)
)
from .settings import load_settings  # noqa: F401  (re-exported for callers)
from .tracing import configure_tracing, current_trace_id

configure_logging("orchestrator")
if os.getenv("STRUCTURED_JSON_LOGS", "").strip().lower() in {"1", "true", "yes", "on"}:
    configure_structured_logging("orchestrator")
LOGGER = logging.getLogger(__name__)

__all__ = [
    "SETTINGS",
    "MUTATION_AUTH",
    "INTERNAL_AUTH",
    "READ_AUTH",
    "MUTATION_AUTH_DEP",
    "INTERNAL_AUTH_DEP",
    "READ_AUTH_DEP",
]

emit_state_event = _emit_state_event


def _initialize_app_state(app: FastAPI) -> None:
    app_lifecycle.initialize_app_state(app, validator_cls=EnvelopeValidator)


async def _ensure_db_ready(app: FastAPI) -> tuple[bool, bool]:
    return await app_lifecycle.ensure_db_ready(app, init_state=_initialize_app_state)


async def _handle_sigma_knowledge_ready(message: dict[str, Any]) -> None:
    await app_lifecycle.handle_sigma_knowledge_ready(message, app=app)


async def _handle_delta_audit_verdict(message: dict[str, Any]) -> None:
    await app_lifecycle.handle_delta_audit_verdict(message, app=app)


async def protocol_bus_consumer_loop(app: FastAPI) -> None:
    await app_lifecycle.protocol_bus_consumer_loop(
        app,
        handlers={
            "sigma": _handle_sigma_knowledge_ready,
            "delta": _handle_delta_audit_verdict,
            "rho": _handle_rho_traffic_control,
        },
    )


def _degraded_optional_stores(
    settings: Any,
    *,
    qdrant_ready: bool | None,
    milvus_ready: bool | None,
    neo4j_ready: bool | None,
    object_storage_ready: bool | None,
) -> list[str]:
    degraded: list[str] = []
    checks = (
        ("qdrant", bool(getattr(settings, "qdrant_enabled", False)), qdrant_ready),
        ("milvus", bool(getattr(settings, "milvus_enabled", False)), milvus_ready),
        ("neo4j", bool(getattr(settings, "neo4j_enabled", False)), neo4j_ready),
        (
            "object_storage",
            bool(getattr(settings, "object_storage_enabled", False)),
            object_storage_ready,
        ),
    )
    for name, enabled, is_ready in checks:
        if enabled and not bool(is_ready):
            degraded.append(name)
    return degraded


def _task_running_and_healthy(
    task: Any,
    *,
    enabled: bool = True,
    allow_clean_exit: bool = False,
) -> tuple[bool, bool]:
    """Return ``(is_running, passes_readyz_gate)`` for an orchestrator background task."""
    if not enabled:
        return False, True
    if task is None:
        return False, True
    if not task.done():
        return True, True
    if allow_clean_exit:
        is_cancelled = getattr(task, "cancelled", None)
        get_exc = getattr(task, "exception", None)
        if (not callable(is_cancelled) or not is_cancelled()) and (
            not callable(get_exc) or get_exc() is None
        ):
            return False, True
    return False, False


def _normalize_pod_name(value: str) -> str:
    return value.strip().lower().replace(" ", "").replace("-", "").replace("_", "")


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _build_operations_agents_snapshot(
    *,
    generated_at: datetime,
    runtime: dict[str, bool],
    missions: list[MissionRecord],
    pod_assignments: list[dict[str, Any]],
    recent_events: list[Any],
    agent_heartbeats: list[dict[str, Any]],
) -> dict[str, Any]:
    from .routes.operations import _build_operations_agents_snapshot as _routes_build_snapshot

    return _routes_build_snapshot(
        generated_at=generated_at,
        runtime=runtime,
        missions=missions,
        pod_assignments=pod_assignments,
        recent_events=recent_events,
        agent_heartbeats=agent_heartbeats,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=20))
    _initialize_app_state(app)

    try:
        storage.init_connection_pool(app.state.settings)
    except Exception:
        LOGGER.warning("connection pool initialization failed at startup", exc_info=True)

    try:
        await ensure_runtime_ready(app)
    except Exception:
        LOGGER.warning("initial ensure_runtime_ready failed at startup", exc_info=True)

    try:
        from .llm_delegation.health import run_provider_preflight

        app.state.provider_preflight = await run_provider_preflight(app.state.settings)
    except Exception:
        LOGGER.warning("initial provider preflight probe failed at startup", exc_info=True)

    from .prompt_registry import load_prompt_assets  # noqa: PLC0415

    try:
        await asyncio.to_thread(load_prompt_assets)
    except Exception:
        LOGGER.warning("prompt asset loading failed at startup", exc_info=True)

    app.state.lifecycle_recovery_task = asyncio.create_task(lifecycle_recovery_loop(app, monitor=True))
    app.state.self_heal_task = asyncio.create_task(runtime_self_heal_loop(app))
    app.state.agent_heartbeat_task = asyncio.create_task(agent_heartbeat_loop(app))
    app.state.knowledge_refresh_task = asyncio.create_task(knowledge_lake_refresh_loop(app))
    app.state.knowledge_pack_worker_task = asyncio.create_task(knowledge_pack_worker_loop(app))
    app.state.stale_consumer_reap_task = asyncio.create_task(stale_consumer_reap_loop(app))
    app.state.protocol_bus_consumer_task = asyncio.create_task(
        protocol_bus_consumer_loop(app)
    )
    from .nightshift_scheduler import nightshift_scheduler_loop  # noqa: PLC0415

    app.state.nightshift_scheduler_task = asyncio.create_task(nightshift_scheduler_loop(app))

    yield

    await app_lifecycle.shutdown_app_tasks(app)


app = FastAPI(title="HolyGrail Orchestrator", version="0.3.0", lifespan=lifespan)
configure_tracing(app, service_name="orchestrator")
install_standard_error_handlers(app, component="orchestrator", logger=LOGGER)
install_mission_log_context_middleware(app)
_factory_error_handler = app.exception_handlers[FactoryError]
_initialize_app_state(app)


def _request_correlation_id(request) -> str:
    header = (
        request.headers.get("x-request-id")
        or request.headers.get("x-correlation-id")
        or ""
    ).strip()
    if header:
        return header[:128]
    return uuid.uuid4().hex


@app.middleware("http")
async def _request_metrics(request, call_next):
    started = time.perf_counter()
    method = request.method
    status_code = "500"
    correlation_id = _request_correlation_id(request)
    request.state.correlation_id = correlation_id
    response: Response | None = None
    try:
        response = await call_next(request)
        status_code = str(response.status_code)
        return response
    finally:
        route = request.scope.get("route")
        path = route.path if route is not None else request.url.path
        REQUEST_COUNTER.labels(method=method, path=path, status_code=status_code).inc()
        REQUEST_LATENCY.labels(method=method, path=path).observe(time.perf_counter() - started)
        if response is not None:
            response.headers["X-Correlation-Id"] = correlation_id
            trace_id = current_trace_id()
            if trace_id:
                response.headers["X-Trace-Id"] = trace_id


@app.get("/health")
async def health() -> dict[str, Any]:
    _initialize_app_state(app)
    redis_ready, db_ready = await ensure_runtime_ready(app)
    redis_client = getattr(app.state, "redis", None)
    agent_heartbeat_task = getattr(app.state, "agent_heartbeat_task", None)

    mission_count = 0
    if db_ready:
        try:
            mission_count = await asyncio.to_thread(storage.count_missions, app.state.settings)
        except Exception as exc:
            LOGGER.debug("health check: mission count query failed: %s", exc, exc_info=True)
            db_ready = False

    redis_healthy = False
    if redis_ready and redis_client is not None:
        try:
            redis_healthy = bool(await redis_client.ping())
        except Exception as exc:
            LOGGER.debug("health check: redis ping failed: %s", exc, exc_info=True)
            redis_ready = False
            redis_healthy = False

    (qdrant_ready, milvus_ready, neo4j_ready, object_storage_ready), jaeger_ready = (
        await asyncio.gather(
            probe_optional_stores(app.state.settings, only_when_enabled=True),
            probe_jaeger_ready(),
        )
    )

    agents_with_heartbeat: list[str] = []
    agents_missing_heartbeat: list[str] = []
    if db_ready:
        try:
            heartbeats = await asyncio.to_thread(
                storage.list_agent_heartbeats, app.state.settings, limit=200
            )
            live_ids = {
                str(h.get("agent_id", "")) for h in heartbeats if isinstance(h, dict)
            }
            for _agent in AGENT_REGISTRY:
                if _agent.agent_id in live_ids:
                    agents_with_heartbeat.append(_agent.agent_id)
                else:
                    agents_missing_heartbeat.append(_agent.agent_id)
            if agents_missing_heartbeat:
                LOGGER.debug(
                    "health check: %d/%d agents have no recent heartbeat: %s",
                    len(agents_missing_heartbeat),
                    len(AGENT_REGISTRY),
                    agents_missing_heartbeat[:10],
                )
        except Exception as exc:
            LOGGER.debug("health check: agent heartbeat query failed: %s", exc)

    from .llm_delegation.health import get_provider_preflight_status

    degraded_stores = _degraded_optional_stores(
        app.state.settings,
        qdrant_ready=qdrant_ready,
        milvus_ready=milvus_ready,
        neo4j_ready=neo4j_ready,
        object_storage_ready=object_storage_ready,
    )
    protocol_bus_task = getattr(app.state, "protocol_bus_consumer_task", None)
    recovery_task = getattr(app.state, "lifecycle_recovery_task", None)
    protocol_bus_running, _ = _task_running_and_healthy(
        protocol_bus_task,
        enabled=bool(getattr(app.state.settings, "protocol_bus_consumer_enabled", True)),
    )
    recovery_running, _ = _task_running_and_healthy(
        recovery_task,
        allow_clean_exit=getattr(app.state, "redis", None) is None
        and bool(getattr(app.state, "lifecycle_recovery_bootstrapped", False)),
    )

    return {
        "ok": True,
        "service": "orchestrator",
        "redis_healthy": redis_healthy,
        "db_ready": db_ready,
        "qdrant_ready": qdrant_ready,
        "milvus_ready": milvus_ready,
        "neo4j_ready": neo4j_ready,
        "neo4j_url": app.state.settings.neo4j_url if app.state.settings.neo4j_enabled else None,
        "object_storage_ready": object_storage_ready,
        "object_storage_object_lock_ready": object_store.object_lock_ready(app.state.settings),
        "object_storage_endpoint": (
            app.state.settings.object_storage_endpoint
            if app.state.settings.object_storage_enabled
            else None
        ),
        "degraded_optional_stores": degraded_stores,
        "jaeger_ready": jaeger_ready,
        "mission_count": mission_count,
        "intake_stream": app.state.settings.intake_stream,
        "state_stream": app.state.settings.state_stream,
        "auto_transition_enabled": app.state.settings.auto_transition_enabled,
        "transition_step_seconds": app.state.settings.transition_step_seconds,
        "active_lifecycle_tasks": len(getattr(app.state, "lifecycle_tasks", {})),
        "agent_heartbeat_task_running": bool(
            agent_heartbeat_task is not None and not agent_heartbeat_task.done()
        ),
        "protocol_bus_consumer_running": protocol_bus_running,
        "lifecycle_recovery_running": recovery_running,
        "protocol_ready": bool(getattr(app.state, "protocol_ready", False)),
        "protocol_error": getattr(app.state, "protocol_error", None),
        "provider_preflight": get_provider_preflight_status(),
        "agents_total": len(AGENT_REGISTRY),
        "agents_with_heartbeat": len(agents_with_heartbeat),
        "agents_missing_heartbeat": len(agents_missing_heartbeat),
        "agents_missing_ids": agents_missing_heartbeat if agents_missing_heartbeat else None,
        **_langgraph_runtime_payload(app),
    }


@app.get("/livez")
async def livez() -> dict[str, Any]:
    """Liveness probe — returns 200 as soon as the process can serve a request.

    This is the signal the Docker healthcheck and the ``depends_on`` chain gate
    on. Unlike ``/health`` — which additionally issues live readiness probes to
    the optional backends (Qdrant/Milvus/Neo4j/object storage) plus several DB
    queries, making it slow under cold-start contention and prone to exceeding
    the healthcheck timeout — ``/livez`` performs no blocking probes. It only
    reflects cached core-dependency state. ``/health`` and ``/readyz`` keep their
    full payloads; ``/readyz`` remains the strict readiness signal that gates on
    optional-backend reachability.
    """
    _initialize_app_state(app)
    return {
        "ok": True,
        "service": "orchestrator",
        "live": True,
        "db_ready": bool(getattr(app.state, "db_ready", False)),
        "redis_ready": bool(getattr(app.state, "redis_ready", False)),
    }


@app.get("/readyz")
async def readyz() -> dict[str, Any]:
    _initialize_app_state(app)
    redis_ready, db_ready = await ensure_runtime_ready(app)
    qdrant_ready, milvus_ready, neo4j_ready, object_storage_ready = await probe_optional_stores(
        app.state.settings, only_when_enabled=True
    )
    from .llm_delegation.health import get_provider_preflight_status

    protocol_ready = bool(getattr(app.state, "protocol_ready", False))
    consumer_task = getattr(app.state, "consumer_task", None)
    consumer_running = consumer_task is not None and not consumer_task.done()
    protocol_bus_enabled = bool(
        getattr(app.state.settings, "protocol_bus_consumer_enabled", True)
    )
    protocol_bus_consumer_running, protocol_bus_ok = _task_running_and_healthy(
        getattr(app.state, "protocol_bus_consumer_task", None),
        enabled=protocol_bus_enabled,
    )
    lifecycle_recovery_running, lifecycle_recovery_ok = _task_running_and_healthy(
        getattr(app.state, "lifecycle_recovery_task", None),
        allow_clean_exit=getattr(app.state, "redis", None) is None
        and bool(getattr(app.state, "lifecycle_recovery_bootstrapped", False)),
    )
    degraded_stores = _degraded_optional_stores(
        app.state.settings,
        qdrant_ready=qdrant_ready,
        milvus_ready=milvus_ready,
        neo4j_ready=neo4j_ready,
        object_storage_ready=object_storage_ready,
    )
    provider_preflight = get_provider_preflight_status()
    provider_preflight_ready = bool(provider_preflight.get("any_provider_ready", False))
    provider_preflight_required = bool(
        getattr(app.state.settings, "provider_preflight_required", False)
    )
    # Optional mirror stores (Qdrant/Milvus/Neo4j/SeaweedFS) are reported as
    # degraded telemetry only and never fail the orchestrator's readiness gate.
    ready = (
        redis_ready
        and db_ready
        and protocol_ready
        and consumer_running
        and protocol_bus_ok
        and lifecycle_recovery_ok
    )
    if provider_preflight_required:
        ready = ready and provider_preflight_ready

    payload: dict[str, Any] = {
        "ready": ready,
        "service": "orchestrator",
        "redis_ready": redis_ready,
        "db_ready": db_ready,
        "qdrant_ready": qdrant_ready,
        "milvus_ready": milvus_ready,
        "neo4j_ready": neo4j_ready,
        "object_storage_ready": object_storage_ready,
        "degraded_optional_stores": degraded_stores,
        "protocol_ready": protocol_ready,
        "consumer_running": consumer_running,
        "protocol_bus_consumer_running": protocol_bus_consumer_running,
        "lifecycle_recovery_running": lifecycle_recovery_running,
        "provider_preflight_ready": provider_preflight_ready,
        "provider_preflight_required": provider_preflight_required,
        "provider_preflight": provider_preflight,
        **_langgraph_runtime_payload(app),
    }
    if not ready:
        raise HTTPException(status_code=503, detail=payload)

    payload["object_storage_object_lock_ready"] = object_store.object_lock_ready(
        app.state.settings
    )
    return payload


@app.get("/metrics")
async def metrics() -> Response:
    if bool(getattr(app.state, "db_ready", False)):
        await asyncio.to_thread(refresh_active_mission_metrics, app.state.settings)
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


from .routes.deepwiki import router as deepwiki_router  # noqa: E402
from .routes.epics import router as epics_router  # noqa: E402
from .routes.internal import router as internal_router  # noqa: E402
from .routes.knowledge_packs import router as knowledge_packs_router  # noqa: E402
from .routes.knowledge_postmortem import router as knowledge_postmortem_router  # noqa: E402
from .routes.missions import router as missions_router  # noqa: E402
from .routes.nightshift import router as nightshift_router  # noqa: E402
from .routes.operations import router as operations_router  # noqa: E402
from .routes.sprints import router as sprints_router  # noqa: E402
from .routes.workflows import router as workflows_router  # noqa: E402

app.include_router(missions_router)
app.include_router(internal_router)
app.include_router(knowledge_packs_router)
app.include_router(knowledge_postmortem_router)
app.include_router(operations_router)
app.include_router(deepwiki_router)
app.include_router(sprints_router)
app.include_router(epics_router)
app.include_router(workflows_router)
app.include_router(nightshift_router)
