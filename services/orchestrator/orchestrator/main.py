from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from shared_runtime.errors import ErrorSeverity, FactoryError
from shared_runtime.logging_config import configure_logging

from . import milvus_store, neo4j_store, object_store, qdrant_store, storage
from .agent_registry import (  # noqa: F401  (used by callers via _main)
    AGENT_REGISTRY,
    normalize_language,
)
from .auth import require_roles
from .data_plane_metrics import observe_optional_adapter_mirror_write

# Heartbeat synthesis lives in heartbeat_service. main.py kept its own stale
# copies after the extraction, and the lifespan started *those*, so fixes made
# in heartbeat_service (e.g. synthesized agents not claiming live probes,
# ignoring completion-blocked missions) never ran. Re-exported here because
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
from .orchestrator_metrics import REQUEST_COUNTER, REQUEST_LATENCY
from .protocol import EnvelopeValidator, ProtocolValidationError
from .review_policy import (
    REVIEW_APPROVAL_STORAGE_BACKEND,  # noqa: F401
    _review_approval_digest,  # noqa: F401
    _review_approval_id,  # noqa: F401
    _review_approval_record_path,  # noqa: F401
    _sanitize_review_text,  # noqa: F401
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
from .settings import load_settings
from .tracing import configure_tracing, current_trace_id

configure_logging("orchestrator")
LOGGER = logging.getLogger(__name__)

SETTINGS = load_settings()
MUTATION_AUTH = require_roles(SETTINGS, {"mutate", "admin", "worker"})
INTERNAL_AUTH = require_roles(SETTINGS, {"internal", "admin", "worker"})
READ_AUTH = require_roles(SETTINGS, {"read", "mutate", "admin", "worker", "internal"})
MUTATION_AUTH_DEP = Depends(MUTATION_AUTH)
INTERNAL_AUTH_DEP = Depends(INTERNAL_AUTH)
READ_AUTH_DEP = Depends(READ_AUTH)


LIFECYCLE_RECOVERY_RETRY_SECONDS = max(
    1.0,
    float(os.getenv("LIFECYCLE_RECOVERY_RETRY_SECONDS", "2.0")),
)
LIFECYCLE_RECOVERY_MAX_MISSIONS = max(
    100,
    int(os.getenv("LIFECYCLE_RECOVERY_MAX_MISSIONS", "2000")),
)
emit_state_event = _emit_state_event


def _initialize_app_state(app: FastAPI) -> None:
    if getattr(app.state, "settings", None) is None:
        app.state.settings = SETTINGS
    if getattr(app.state, "redis", None) is None:
        app.state.redis = None
    if getattr(app.state, "redis_ready", None) is None:
        app.state.redis_ready = False
    if getattr(app.state, "db_ready", None) is None:
        app.state.db_ready = False
    if getattr(app.state, "consumer_task", None) is None:
        app.state.consumer_task = None
    if getattr(app.state, "self_heal_task", None) is None:
        app.state.self_heal_task = None
    if getattr(app.state, "agent_heartbeat_task", None) is None:
        app.state.agent_heartbeat_task = None
    if getattr(app.state, "protocol_bus_consumer_task", None) is None:
        app.state.protocol_bus_consumer_task = None
    if getattr(app.state, "protocol_bus_consumer", None) is None:
        app.state.protocol_bus_consumer = None
    if getattr(app.state, "lifecycle_recovery_task", None) is None:
        app.state.lifecycle_recovery_task = None
    if getattr(app.state, "lifecycle_tasks", None) is None:
        app.state.lifecycle_tasks = {}
    if getattr(app.state, "lifecycle_recovery_bootstrapped", None) is None:
        app.state.lifecycle_recovery_bootstrapped = False
    if getattr(app.state, "lifecycle_recovery_recovered_count", None) is None:
        app.state.lifecycle_recovery_recovered_count = 0
    if getattr(app.state, "lifecycle_recovery_scanned_count", None) is None:
        app.state.lifecycle_recovery_scanned_count = 0
    if getattr(app.state, "lifecycle_recovery_last_at", None) is None:
        app.state.lifecycle_recovery_last_at = None
    if getattr(app.state, "lifecycle_recovery_last_error", None) is None:
        app.state.lifecycle_recovery_last_error = None
    if getattr(app.state, "startup_lock", None) is None:
        app.state.startup_lock = asyncio.Lock()
    if getattr(app.state, "protocol_ready", None) is None:
        app.state.protocol_ready = False
    if getattr(app.state, "protocol_error", None) is None:
        app.state.protocol_error = None
    if getattr(app.state, "envelope_validator", None) is None:
        app.state.envelope_validator = None

    if not app.state.protocol_ready and app.state.envelope_validator is None:
        try:
            app.state.envelope_validator = EnvelopeValidator.load(app.state.settings)
            app.state.protocol_ready = True
            app.state.protocol_error = None
        except ProtocolValidationError as exc:
            app.state.protocol_ready = False
            app.state.protocol_error = str(exc)
        except Exception as exc:  # pragma: no cover - deployment misconfiguration
            # A malformed/unreadable schema or topics file must not crash the
            # process at import or startup — degrade to not-ready and let the
            # self-heal loop retry so the orchestrator can still serve /health.
            app.state.protocol_ready = False
            app.state.protocol_error = f"{type(exc).__name__}: {exc}"
            LOGGER.error("failed to load envelope validator at startup: %s", exc)

    # Warm the LogicNode schema validator once so the /internal/logicnodes
    # write boundary validates many nodes without re-reading the schema file.
    if getattr(app.state, "logicnode_schema_ready", None) is None:
        from .logicnode_schema import _load_validator

        try:
            _load_validator(str(app.state.settings.logicnode_schema_path))
            app.state.logicnode_schema_ready = True
        except Exception as exc:  # pragma: no cover - deployment misconfiguration
            app.state.logicnode_schema_ready = False
            LOGGER.error("failed to load logicnode schema at startup: %s", exc)


async def _ensure_db_ready(app: FastAPI) -> tuple[bool, bool]:
    _initialize_app_state(app)
    redis_ready, db_ready = await ensure_runtime_ready(app)
    if not db_ready:
        raise HTTPException(status_code=503, detail="orchestrator database is unavailable")
    return redis_ready, db_ready


async def _run_optional_mirror_write(
    *,
    adapter: str,
    artifact: str,
    fn: Any,
    args: tuple[Any, ...],
) -> None:
    started = time.perf_counter()
    success = False
    try:
        await asyncio.to_thread(fn, *args)
        success = True
    finally:
        observe_optional_adapter_mirror_write(
            adapter=adapter,
            artifact=artifact,
            duration_seconds=time.perf_counter() - started,
            success=success,
        )


async def _run_bounded_probe(
    name: str,
    fn: Any,
    *args: Any,
    timeout_seconds: float,
    default: Any = False,
) -> Any:
    bound = max(1.0, float(timeout_seconds or 3.0) + 0.5)
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn, *args), timeout=bound)
    except TimeoutError:
        LOGGER.warning("readiness probe %s timed out after %.2fs", name, bound)
        return default
    except Exception as exc:
        LOGGER.debug("readiness probe %s failed: %s", name, exc)
        return default


def _probe_jaeger() -> bool:
    import socket

    try:
        with socket.create_connection(("jaeger", 4318), timeout=0.5):
            return True
    except Exception:
        return False


async def probe_jaeger_ready() -> bool | None:
    if os.getenv("OTEL_TRACING_ENABLED", "true").lower() not in {"1", "true", "yes", "on"}:
        return None
    return bool(
        await _run_bounded_probe("jaeger", _probe_jaeger, timeout_seconds=0.5, default=False)
    )


async def probe_optional_stores(
    settings: Any,
    *,
    only_when_enabled: bool = True,
) -> tuple[bool | None, bool | None, bool | None, bool | None]:
    async def _probe(enabled: bool, name: str, fn: Any, timeout_s: float) -> bool | None:
        if only_when_enabled and not enabled:
            return None
        return bool(
            await _run_bounded_probe(name, fn, settings, timeout_seconds=timeout_s, default=False)
        )

    results = await asyncio.gather(
        _probe(
            bool(getattr(settings, "qdrant_enabled", False)),
            "qdrant",
            qdrant_store.qdrant_ready,
            float(getattr(settings, "qdrant_timeout_seconds", 3.0) or 3.0),
        ),
        _probe(
            bool(getattr(settings, "milvus_enabled", False)),
            "milvus",
            milvus_store.milvus_ready,
            float(getattr(settings, "milvus_timeout_seconds", 3.0) or 3.0),
        ),
        _probe(
            bool(getattr(settings, "neo4j_enabled", False)),
            "neo4j",
            neo4j_store.neo4j_ready,
            float(getattr(settings, "neo4j_timeout_seconds", 3.0) or 3.0),
        ),
        _probe(
            bool(getattr(settings, "object_storage_enabled", False)),
            "object_storage",
            object_store.object_storage_ready,
            float(getattr(settings, "object_storage_timeout_seconds", 5.0) or 5.0),
        ),
    )
    return results[0], results[1], results[2], results[3]


async def _fetch_existing_mission(app: FastAPI, mission_id: str) -> MissionRecord:
    mission = await asyncio.to_thread(storage.fetch_mission, app.state.settings, mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")
    return mission


def _langgraph_runtime_payload(app: FastAPI) -> dict[str, Any]:
    settings = app.state.settings
    return {
        "langgraph_enabled": settings.langgraph_enabled,
        "langgraph_fail_open": settings.langgraph_fail_open,
        "langgraph_checkpointer": settings.langgraph_checkpointer,
        "langgraph_checkpointer_setup": settings.langgraph_checkpointer_setup,
        "langgraph_checkpoint_namespace": settings.langgraph_checkpoint_namespace or None,
        "langgraph_postgres_checkpointer_setup_done": bool(
            getattr(app.state, "langgraph_postgres_checkpointer_setup_done", False)
        ),
        "lifecycle_recovery_bootstrapped": bool(
            getattr(app.state, "lifecycle_recovery_bootstrapped", False)
        ),
        "lifecycle_recovery_recovered_count": int(
            getattr(app.state, "lifecycle_recovery_recovered_count", 0)
        ),
        "lifecycle_recovery_scanned_count": int(
            getattr(app.state, "lifecycle_recovery_scanned_count", 0)
        ),
        "lifecycle_recovery_last_at": getattr(app.state, "lifecycle_recovery_last_at", None),
        "lifecycle_recovery_last_error": getattr(
            app.state,
            "lifecycle_recovery_last_error",
            None,
        ),
    }

async def knowledge_pack_worker_loop(app: FastAPI) -> None:
    """Periodically drain queued and retryable Knowledge Lake mirror jobs."""
    from .knowledge_pack_service import PostgresKnowledgePackStore  # noqa: PLC0415
    from .knowledge_pack_worker import process_pending_jobs  # noqa: PLC0415

    while True:
        try:
            settings = app.state.settings
            interval = max(
                5.0,
                float(getattr(settings, "knowledge_pack_worker_interval_seconds", 15.0) or 15.0),
            )
            await asyncio.sleep(interval)
            if not getattr(settings, "knowledge_packs_enabled", True):
                continue
            _, db_ready = await ensure_runtime_ready(app)
            if not db_ready:
                continue
            stats = await asyncio.to_thread(
                process_pending_jobs,
                PostgresKnowledgePackStore(),
                settings=settings,
                limit=25,
                worker_id="orchestrator-bg-worker",
            )
            if stats.get("processed", 0) > 0:
                LOGGER.info("knowledge_pack_worker_loop processed batch: %s", stats)
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception("knowledge pack worker loop iteration failed")


async def knowledge_lake_refresh_loop(app: FastAPI) -> None:
    """Periodically refresh bootstrap docs for all supported languages in the knowledge lake."""
    from .is_agent import _KNOWLEDGE_LAKE_ID, SUPPORTED_LANGUAGES, run_fetch_phase  # noqa: PLC0415
    while True:
        try:
            settings = app.state.settings
            interval = getattr(settings, "knowledge_refresh_interval_seconds", 3600)
            await asyncio.sleep(interval)
            
            _, db_ready = await ensure_runtime_ready(app)
            if not db_ready:
                continue

            LOGGER.info("Starting background auto-refresh for knowledge lake bootstrap documents.")
            await run_fetch_phase(
                mission_id=_KNOWLEDGE_LAKE_ID,
                required_languages=list(SUPPORTED_LANGUAGES),
                settings=settings,
            )
            LOGGER.info(
                "Background auto-refresh for knowledge lake bootstrap documents completed."
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception("knowledge lake refresh loop iteration failed")


# Agent identity the orchestrator uses when subscribing to the Protocol Bus.
# AGENT-03-BROKER is the message-broker agent in the registry — the natural
# orchestrator-side consumer identity for the typed protocol lanes.
ORCHESTRATOR_BUS_AGENT_ID = "AGENT-03-BROKER"


async def _handle_sigma_knowledge_ready(message: dict[str, Any]) -> None:
    """Sigma lane handler: confirm Knowledge Lake availability on a ready event.

    The IS-Agent broadcasts a Sigma ``knowledge_ready`` event after FETCH indexes
    bootstrap docs. On receipt we re-check ``is_stocked`` against PostgreSQL (the
    source of truth) and log confirmed availability so a silent write/broadcast
    divergence surfaces in the logs rather than only on the producer side.
    """
    from .knowledge_lake import is_stocked  # noqa: PLC0415

    payload = message.get("payload") or {}
    content = payload.get("content") if isinstance(payload, dict) else None
    content = content if isinstance(content, dict) else {}
    mission_id = str(content.get("mission_id") or "")
    languages = content.get("languages")
    languages = languages if isinstance(languages, list) else []

    if not mission_id:
        LOGGER.debug("Sigma knowledge_ready event without mission_id; ignoring")
        return

    if mission_id.startswith("pack-rev:"):
        revision_id = mission_id.split("pack-rev:", 1)[1].strip()
        if not revision_id:
            LOGGER.debug("Sigma knowledge_ready pack-rev event without revision_id; ignoring")
            return

        def _revision_exists(rev_id: str) -> bool:
            from .storage_core import get_connection  # noqa: PLC0415

            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT 1 FROM knowledge_revisions WHERE revision_id = %s LIMIT 1",
                        (rev_id,),
                    )
                    return cur.fetchone() is not None

        exists = False
        try:
            exists = await asyncio.to_thread(_revision_exists, revision_id)
        except Exception as exc:
            LOGGER.debug("Sigma pack-rev check failed for %s: %s", revision_id, exc)
        if exists:
            LOGGER.info(
                "Sigma knowledge_ready confirmed: pack revision=%s languages=%s present in knowledge_revisions",
                revision_id,
                languages,
            )
        else:
            LOGGER.warning(
                "Sigma knowledge_ready received for pack revision=%s but no row found in knowledge_revisions",
                revision_id,
            )
        return

    settings = app.state.settings
    stocked = await asyncio.to_thread(is_stocked, settings=settings, mission_id=mission_id)
    if stocked:
        LOGGER.info(
            "Sigma knowledge_ready confirmed: mission=%s languages=%s knowledge present in lake",
            mission_id,
            languages,
        )
    else:
        LOGGER.warning(
            "Sigma knowledge_ready received for mission=%s but no rows found in storage "
            "(possible write/broadcast divergence)",
            mission_id,
        )


#: Delta ``audit_result`` values that count as a pass. Anything else -- including
#: an unrecognised value -- is treated as not-a-pass, so a producer that invents
#: a new verdict blocks rather than sails through.
_DELTA_PASS_RESULTS = frozenset({"pass", "passed", "verified", "approved", "ok"})

#: Where a consumed Delta verdict is recorded on the mission.
DELTA_AUDIT_GATE_KEY = "delta_audit_gate"


def _mission_id_from_delta(content: dict[str, Any], message: dict[str, Any]) -> str:
    """Resolve the mission a Delta verdict belongs to.

    ``findings.mission_id`` is authoritative. The correlation id is the fallback
    and is parsed by PREFIX, never compared for equality: the bus reuses
    correlation ids for replay and dedup, and the producer builds them as
    ``delta-<mission_id>-<pod_name>``.
    """
    findings = content.get("findings")
    findings = findings if isinstance(findings, dict) else {}
    mission_id = str(findings.get("mission_id") or "").strip()
    if mission_id:
        return mission_id

    correlation_id = str(message.get("correlation_id") or "").strip()
    if correlation_id.startswith("delta-"):
        remainder = correlation_id[len("delta-") :]
        # Strip the trailing -<pod_name>; mission ids contain hyphens themselves,
        # so take everything up to the LAST separator.
        return remainder.rsplit("-", 1)[0] if "-" in remainder else remainder
    return ""


async def _handle_delta_audit_verdict(message: dict[str, Any]) -> None:
    """Delta lane handler: record a pod-audit verdict so completion can gate on it.

    This is what makes the Delta lane load bearing rather than telemetry. The
    verdict is written onto the mission so ``_advance_verified_to_complete`` can
    refuse COMPLETE without one -- meaning a *down* consumer blocks the mission
    instead of letting it silently complete, which is the EDCP exit criterion.

    Inert unless ``EVENT_DRIVEN_CONTROL_PLANE_ENABLED``: with the flag off the
    message is consumed and dropped, so behaviour is byte-identical.
    """
    from . import storage  # noqa: PLC0415

    settings = app.state.settings
    if not getattr(settings, "event_driven_control_plane_enabled", False):
        return

    payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}
    envelope = message.get("envelope") if isinstance(message.get("envelope"), dict) else {}
    content = payload.get("content") if isinstance(payload.get("content"), dict) else payload
    correlation = {
        "correlation_id": message.get("correlation_id") or envelope.get("correlation_id"),
    }

    mission_id = _mission_id_from_delta(content, correlation)
    if not mission_id:
        LOGGER.warning("Delta verdict without a resolvable mission_id; ignoring")
        return

    audit_result = str(content.get("audit_result") or "").strip().lower()
    verification_method = str(content.get("verification_method") or "").strip().lower()
    findings = content.get("findings") if isinstance(content.get("findings"), dict) else {}
    corr_id = str(correlation.get("correlation_id") or "")
    mission = await asyncio.to_thread(storage.fetch_mission, settings, mission_id)
    if mission is None:
        LOGGER.warning("Delta verdict for unknown mission %s; ignoring", mission_id)
        return

    metadata = dict(mission.metadata) if isinstance(mission.metadata, dict) else {}
    verdict_record = {
        "audit_result": audit_result,
        "passed": audit_result in _DELTA_PASS_RESULTS,
        "pod": findings.get("pod"),
        "verification_method": content.get("verification_method"),
        "tolerance_score": content.get("tolerance_score"),
        "consumed_at": datetime.now(UTC).isoformat(),
        "correlation_id": corr_id or None,
    }
    # Keep non-pod-audit Support Ring & Pod E verdicts isolated so they never
    # clobber the pod-audit DELTA_AUDIT_GATE_KEY used by EDCP-02a.
    sender = str(
        message.get("sender")
        or envelope.get("sender")
        or payload.get("sender")
        or ""
    ).strip().upper()
    _POD_AUDITOR_IDS = {
        "AGENT-13-PODA-AUDIT",
        "AGENT-19-PODB-AUDIT",
        "AGENT-25-PODC-AUDIT",
        "AGENT-31-PODD-AUDIT",
    }
    _SUPPORT_DELTA_METHODS = (
        ("security_qc", "-security-qc"),
        ("visual_qc", "-visual-qc"),
        ("requirement_validation", "-requirement-validation"),
        ("code_review", "-code-review"),
        ("pod_e_traceability", "-pod-e-traceability"),
        ("privacy_audit", "-privacy-audit"),
        ("data_migration", "-data-migration"),
        ("performance_audit", "-performance-audit"),
        ("sre_audit", "-sre-audit"),
    )
    support_kind: str | None = None
    for method_key, suffix in _SUPPORT_DELTA_METHODS:
        if verification_method == method_key or corr_id.endswith(suffix):
            support_kind = method_key
            break
    if support_kind is None and sender and sender not in _POD_AUDITOR_IDS:
        support_kind = verification_method or sender.lower().replace("-", "_")
    if support_kind is not None:
        support_verdicts = (
            dict(metadata["support_delta_verdicts"])
            if isinstance(metadata.get("support_delta_verdicts"), dict)
            else {}
        )
        support_verdicts[support_kind] = verdict_record
        metadata["support_delta_verdicts"] = support_verdicts
    else:
        metadata[DELTA_AUDIT_GATE_KEY] = verdict_record
    await asyncio.to_thread(storage.update_mission_metadata, settings, mission_id, metadata)
    LOGGER.info(
        "Delta audit verdict consumed: mission=%s kind=%s result=%s passed=%s",
        mission_id,
        support_kind or "pod_audit",
        audit_result or "<empty>",
        verdict_record["passed"],
    )


async def _handle_rho_traffic_control(message: dict[str, Any]) -> None:
    """Rho lane handler: apply AGENT-03-BROKER rate-limit/throttle directives."""
    from .broker_throttle import record_rho_throttle  # noqa: PLC0415

    payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}
    action = str(payload.get("rate_limit_action") or "").strip()
    target = str(payload.get("agent_target") or "global").strip() or "global"
    meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    if not action:
        LOGGER.debug("Rho traffic-control message without rate_limit_action; ignoring")
        return
    result = record_rho_throttle(
        rate_limit_action=action,
        agent_target=target,
        metadata=meta,
    )
    LOGGER.info(
        "Rho traffic-control consumed: target=%s action=%s active=%s max_workers=%s",
        target,
        action,
        result.get("active"),
        result.get("max_workers"),
    )


async def protocol_bus_consumer_loop(app: FastAPI) -> None:
    """Run the Protocol Bus consumer, restarting it if the Redis client rotates.

    Subscribes the orchestrator to the Sigma (knowledge-ready), Delta (audit
    verdicts), and Rho (traffic-control throttling) lanes. The consumer is
    resilient: it waits for the async Redis client to be ready and restarts on
    transient failures without crashing the lifespan.
    """
    from .protocol_bus_consumer import ProtocolBusConsumer  # noqa: PLC0415

    settings = app.state.settings
    if not getattr(settings, "protocol_bus_consumer_enabled", True):
        LOGGER.info("Protocol Bus consumer disabled via PROTOCOL_BUS_CONSUMER_ENABLED")
        return

    handlers = {
        "sigma": _handle_sigma_knowledge_ready,
        # Delta is load bearing when EDCP is on: the gate in
        # _advance_verified_to_complete refuses COMPLETE without a consumed
        # verdict, so a down consumer blocks rather than silently completes.
        "delta": _handle_delta_audit_verdict,
        # Rho activates AGENT-03-BROKER concurrency backoff on HTTP 429 bursts.
        "rho": _handle_rho_traffic_control,
    }

    while True:
        try:
            redis_ready, _ = await ensure_runtime_ready(app)
            redis_client = getattr(app.state, "redis", None)
            if not redis_ready or redis_client is None:
                await asyncio.sleep(2.0)
                continue

            consumer = ProtocolBusConsumer(
                redis_client=redis_client,
                agent_id=ORCHESTRATOR_BUS_AGENT_ID,
                handlers=handlers,
                # XREAD is the proven live path. Consumer groups remain available
                # but a BUSYGROUP cursor can miss the single Delta verdict that
                # EDCP-02a needs to consume.
                use_consumer_group=False,
                consumer_group="protocol-bus-orchestrator",
                consumer_name=ORCHESTRATOR_BUS_AGENT_ID,
            )
            app.state.protocol_bus_consumer = consumer
            await consumer.start()
            # start() only returns when the consumer stops (e.g. all lanes
            # errored out); loop back to re-establish after a short pause.
            await asyncio.sleep(2.0)
        except asyncio.CancelledError:
            consumer = getattr(app.state, "protocol_bus_consumer", None)
            if consumer is not None:
                consumer.stop()
            raise
        except Exception:
            LOGGER.exception("protocol bus consumer loop iteration failed")
            await asyncio.sleep(2.0)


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
        # Fail open: if the pool cannot be created at boot (dependency missing
        # or DB unreachable), readiness stays false via ensure_runtime_ready and
        # the self-heal loop retries. Storage calls surface the error lazily.
        LOGGER.warning("connection pool initialization failed at startup", exc_info=True)

    try:
        await ensure_runtime_ready(app)
    except Exception:
        # ensure_runtime_ready is internally fail-open, but never let a startup
        # readiness probe crash the lifespan — the self-heal loop retries.
        LOGGER.warning("initial ensure_runtime_ready failed at startup", exc_info=True)

    try:
        from .llm_delegation.health import run_provider_preflight

        app.state.provider_preflight = await run_provider_preflight(app.state.settings)
    except Exception:
        LOGGER.warning("initial provider preflight probe failed at startup", exc_info=True)

    # Load versioned prompt assets into registry. Non-fatal: a missing or
    # malformed prompt-assets directory must degrade (no prompts registered)
    # rather than crash startup.
    from .prompt_registry import load_prompt_assets  # noqa: PLC0415
    try:
        await asyncio.to_thread(load_prompt_assets)
    except Exception:
        LOGGER.warning("prompt asset loading failed at startup", exc_info=True)

    app.state.lifecycle_recovery_task = asyncio.create_task(lifecycle_recovery_loop(app))
    app.state.self_heal_task = asyncio.create_task(runtime_self_heal_loop(app))
    app.state.agent_heartbeat_task = asyncio.create_task(agent_heartbeat_loop(app))
    app.state.knowledge_refresh_task = asyncio.create_task(knowledge_lake_refresh_loop(app))
    app.state.knowledge_pack_worker_task = asyncio.create_task(knowledge_pack_worker_loop(app))
    app.state.stale_consumer_reap_task = asyncio.create_task(stale_consumer_reap_loop(app))
    app.state.protocol_bus_consumer_task = asyncio.create_task(
        protocol_bus_consumer_loop(app)
    )

    yield

    lifecycle_recovery_task = getattr(app.state, "lifecycle_recovery_task", None)
    if lifecycle_recovery_task is not None:
        lifecycle_recovery_task.cancel()
        with suppress(asyncio.CancelledError):
            await lifecycle_recovery_task

    agent_heartbeat_task = getattr(app.state, "agent_heartbeat_task", None)
    if agent_heartbeat_task is not None:
        agent_heartbeat_task.cancel()
        with suppress(asyncio.CancelledError):
            await agent_heartbeat_task

    knowledge_refresh_task = getattr(app.state, "knowledge_refresh_task", None)
    if knowledge_refresh_task is not None:
        knowledge_refresh_task.cancel()
        with suppress(asyncio.CancelledError):
            await knowledge_refresh_task

    knowledge_pack_worker_task = getattr(app.state, "knowledge_pack_worker_task", None)
    if knowledge_pack_worker_task is not None:
        knowledge_pack_worker_task.cancel()
        with suppress(asyncio.CancelledError):
            await knowledge_pack_worker_task

    stale_consumer_reap_task = getattr(app.state, "stale_consumer_reap_task", None)
    if stale_consumer_reap_task is not None:
        stale_consumer_reap_task.cancel()
        with suppress(asyncio.CancelledError):
            await stale_consumer_reap_task

    protocol_bus_consumer_task = getattr(app.state, "protocol_bus_consumer_task", None)
    if protocol_bus_consumer_task is not None:
        protocol_bus_consumer_task.cancel()
        with suppress(asyncio.CancelledError):
            await protocol_bus_consumer_task

    self_heal_task = getattr(app.state, "self_heal_task", None)
    if self_heal_task is not None:
        self_heal_task.cancel()
        with suppress(asyncio.CancelledError):
            await self_heal_task

    consumer_task = getattr(app.state, "consumer_task", None)
    if consumer_task is not None:
        consumer_task.cancel()
        with suppress(asyncio.CancelledError):
            await consumer_task

    lifecycle_tasks = getattr(app.state, "lifecycle_tasks", {})
    for task in list(lifecycle_tasks.values()):
        cancel = getattr(task, "cancel", None)
        if callable(cancel):
            cancel()
    for task in list(lifecycle_tasks.values()):
        if not hasattr(task, "__await__"):
            continue
        with suppress(asyncio.CancelledError):
            await task

    if app.state.redis is not None:
        aclose = getattr(app.state.redis, "aclose", None)
        if callable(aclose):
            await aclose()
        else:
            await app.state.redis.close()

    storage.close_connection_pool()


app = FastAPI(title="HolyGrail Orchestrator", version="0.3.0", lifespan=lifespan)
configure_tracing(app, service_name="orchestrator")
_initialize_app_state(app)


# Map standard-error severities to HTTP status codes (Local-First Error Handling Standard).
_SEVERITY_STATUS = {
    ErrorSeverity.INFO: 200,
    ErrorSeverity.WARNING: 400,
    ErrorSeverity.RECOVERABLE: 400,
    ErrorSeverity.CRITICAL: 500,
    ErrorSeverity.FATAL: 500,
}


@app.exception_handler(FactoryError)
async def _factory_error_handler(request: Request, exc: FactoryError) -> JSONResponse:
    """Render a FactoryError as the secret-free user payload; log the full object.

    The user payload ({user_message, recovery_action, error_code}) is what Mission
    Control's parseError() upgrades into the four-line standard display. The full
    standard object (with developer_message) goes to structured logs only.
    """
    if exc.correlation_id is None:
        exc.correlation_id = _request_correlation_id(request)
    LOGGER.warning("FactoryError %s: %s", exc.error_code, exc.to_dict())
    status = _SEVERITY_STATUS.get(exc.severity, 500)
    return JSONResponse(status_code=status, content={"detail": exc.to_user_payload()})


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
        except Exception:
            db_ready = False

    redis_healthy = False
    if redis_ready and redis_client is not None:
        try:
            redis_healthy = bool(await redis_client.ping())
        except Exception:
            redis_ready = False
            redis_healthy = False

    (qdrant_ready, milvus_ready, neo4j_ready, object_storage_ready), jaeger_ready = (
        await asyncio.gather(
            probe_optional_stores(app.state.settings, only_when_enabled=True),
            probe_jaeger_ready(),
        )
    )

    # Cross-reference AGENT_REGISTRY against recent heartbeats so missing agents
    # are visible at the /health endpoint rather than only surfacing when a mission stalls.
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
        # Reachability and compliance capability are separate facts: the bucket can
        # be perfectly reachable and still be unable to hold a legal hold, in which
        # case every failed-audit artifact is refused. Reported alongside rather
        # than folded into object_storage_ready so neither masks the other.
        "object_storage_object_lock_ready": object_store.object_lock_ready(app.state.settings),
        "object_storage_endpoint": app.state.settings.object_storage_endpoint if app.state.settings.object_storage_enabled else None,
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
    provider_preflight = get_provider_preflight_status()
    provider_preflight_ready = bool(provider_preflight.get("any_provider_ready", False))
    provider_preflight_required = bool(
        getattr(app.state.settings, "provider_preflight_required", False)
    )
    ready = redis_ready and db_ready and protocol_ready and consumer_running
    if provider_preflight_required:
        ready = ready and provider_preflight_ready
    if app.state.settings.qdrant_enabled:
        ready = ready and bool(qdrant_ready)
    if app.state.settings.milvus_enabled:
        ready = ready and bool(milvus_ready)
    if app.state.settings.neo4j_enabled:
        ready = ready and bool(neo4j_ready)
    if app.state.settings.object_storage_enabled:
        ready = ready and bool(object_storage_ready)
    if not ready:
        raise HTTPException(
            status_code=503,
            detail={
                "ready": False,
                "service": "orchestrator",
                "redis_ready": redis_ready,
                "db_ready": db_ready,
                "qdrant_ready": qdrant_ready,
                "milvus_ready": milvus_ready,
                "neo4j_ready": neo4j_ready,
                "object_storage_ready": object_storage_ready,
                "protocol_ready": protocol_ready,
                "consumer_running": consumer_running,
                "provider_preflight_ready": provider_preflight_ready,
                "provider_preflight_required": provider_preflight_required,
                "provider_preflight": provider_preflight,
                **_langgraph_runtime_payload(app),
            },
        )

    return {
        "ready": True,
        "service": "orchestrator",
        "redis_ready": redis_ready,
        "db_ready": db_ready,
        "qdrant_ready": qdrant_ready,
        "milvus_ready": milvus_ready,
        "neo4j_ready": neo4j_ready,
        "object_storage_ready": object_storage_ready,
        # Deliberately not folded into `ready` above: a bucket without Object Lock
        # is a compliance misconfiguration, not an unhealthy process, and taking
        # the orchestrator out of rotation for it would be a worse outage than the
        # one it reports. Visible here, plus an ERROR log and a Prometheus gauge.
        "object_storage_object_lock_ready": object_store.object_lock_ready(app.state.settings),
        "protocol_ready": protocol_ready,
        "consumer_running": consumer_running,
        "provider_preflight_ready": provider_preflight_ready,
        "provider_preflight_required": provider_preflight_required,
        "provider_preflight": provider_preflight,
        **_langgraph_runtime_payload(app),
    }


@app.get("/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


from .routes.internal import router as internal_router  # noqa: E402
from .routes.knowledge_packs import router as knowledge_packs_router  # noqa: E402
from .routes.missions import router as missions_router  # noqa: E402
from .routes.operations import router as operations_router  # noqa: E402

app.include_router(missions_router)
app.include_router(internal_router)
app.include_router(knowledge_packs_router)
app.include_router(operations_router)
