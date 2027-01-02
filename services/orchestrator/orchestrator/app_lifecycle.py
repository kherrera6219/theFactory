from __future__ import annotations

import asyncio
import logging
import os
import socket
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from typing import Any
from weakref import WeakKeyDictionary

from fastapi import FastAPI, HTTPException

from shared_runtime.distributed_lock import (
    LeaseHandle,
    acquire_distributed_lease,
    renew_distributed_lease,
)
from shared_runtime.paths import parse_otlp_host_port

from . import milvus_store, neo4j_store, object_store, qdrant_store, storage
from .data_plane_metrics import observe_optional_adapter_mirror_write
from .models import MissionRecord
from .protocol import EnvelopeValidator, ProtocolValidationError
from .routes._deps import SETTINGS
from .runtime import ensure_runtime_ready

LOGGER = logging.getLogger(__name__)

LIFECYCLE_RECOVERY_RETRY_SECONDS = max(
    1.0,
    float(os.getenv("LIFECYCLE_RECOVERY_RETRY_SECONDS", "2.0")),
)
LIFECYCLE_RECOVERY_MAX_MISSIONS = max(
    100,
    int(os.getenv("LIFECYCLE_RECOVERY_MAX_MISSIONS", "2000")),
)

# Agent identity the orchestrator uses when subscribing to the Protocol Bus.
# AGENT-03-BROKER is the message-broker agent in the registry — the natural
# orchestrator-side consumer identity for the typed protocol lanes.
ORCHESTRATOR_BUS_AGENT_ID = "AGENT-03-BROKER"

#: Delta ``audit_result`` values that count as a pass. Anything else -- including
#: an unrecognised value -- is treated as not-a-pass, so a producer that invents
#: a new verdict blocks rather than sails through.
_DELTA_PASS_RESULTS = frozenset({"pass", "passed", "verified", "approved", "ok"})

#: Where a consumed Delta verdict is recorded on the mission.
DELTA_AUDIT_GATE_KEY = "delta_audit_gate"

_POD_AUDITOR_IDS = frozenset(
    {
        "AGENT-13-PODA-AUDIT",
        "AGENT-19-PODB-AUDIT",
        "AGENT-25-PODC-AUDIT",
        "AGENT-31-PODD-AUDIT",
    }
)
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


def initialize_app_state(
    app: FastAPI,
    *,
    validator_cls: type[EnvelopeValidator] = EnvelopeValidator,
) -> None:
    defaults: tuple[tuple[str, Any], ...] = (
        ("settings", SETTINGS),
        ("redis", None),
        ("redis_ready", False),
        ("db_ready", False),
        ("consumer_task", None),
        ("self_heal_task", None),
        ("agent_heartbeat_task", None),
        ("protocol_bus_consumer_task", None),
        ("protocol_bus_consumer", None),
        ("nightshift_scheduler_task", None),
        ("lifecycle_recovery_task", None),
        ("lifecycle_tasks", {}),
        ("lifecycle_recovery_bootstrapped", False),
        ("lifecycle_recovery_recovered_count", 0),
        ("lifecycle_recovery_scanned_count", 0),
        ("lifecycle_recovery_last_at", None),
        ("lifecycle_recovery_last_error", None),
        ("protocol_ready", False),
        ("protocol_error", None),
        ("envelope_validator", None),
    )
    for attr, default_value in defaults:
        if getattr(app.state, attr, None) is None:
            setattr(app.state, attr, default_value)
    if getattr(app.state, "startup_lock", None) is None:
        app.state.startup_lock = asyncio.Lock()

    if not app.state.protocol_ready and app.state.envelope_validator is None:
        try:
            app.state.envelope_validator = validator_cls.load(app.state.settings)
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
            LOGGER.exception("failed to load envelope validator at startup: %s", exc)

    # Warm the LogicNode schema validator once so the /internal/logicnodes
    # write boundary validates many nodes without re-reading the schema file.
    if getattr(app.state, "logicnode_schema_ready", None) is None:
        from .logicnode_schema import _load_validator

        try:
            _load_validator(str(app.state.settings.logicnode_schema_path))
            app.state.logicnode_schema_ready = True
        except Exception as exc:  # pragma: no cover - deployment misconfiguration
            app.state.logicnode_schema_ready = False
            LOGGER.exception("failed to load logicnode schema at startup: %s", exc)


async def ensure_db_ready(
    app: FastAPI,
    *,
    init_state: Callable[[FastAPI], None] | None = None,
) -> tuple[bool, bool]:
    (init_state or initialize_app_state)(app)
    redis_ready, db_ready = await ensure_runtime_ready(app)
    if not db_ready:
        raise HTTPException(status_code=503, detail="orchestrator database is unavailable")
    return redis_ready, db_ready


async def run_optional_mirror_write(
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


async def run_bounded_probe(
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


def probe_jaeger() -> bool:
    raw_endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    endpoint = "http://jaeger:4318/v1/traces" if raw_endpoint is None else raw_endpoint
    host_port = parse_otlp_host_port(endpoint)
    if host_port is None:
        return False
    try:
        with socket.create_connection(host_port, timeout=0.5):
            return True
    except Exception:
        return False


async def probe_jaeger_ready() -> bool | None:
    if os.getenv("OTEL_TRACING_ENABLED", "true").lower() not in {"1", "true", "yes", "on"}:
        return None
    raw_endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    if raw_endpoint is not None and not raw_endpoint.strip():
        return None
    return bool(
        await run_bounded_probe("jaeger", probe_jaeger, timeout_seconds=0.5, default=False)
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
            await run_bounded_probe(name, fn, settings, timeout_seconds=timeout_s, default=False)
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


async def fetch_existing_mission(app: FastAPI, mission_id: str) -> MissionRecord:
    mission = await asyncio.to_thread(storage.fetch_mission, app.state.settings, mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")
    return mission


def langgraph_runtime_payload(app: FastAPI) -> dict[str, Any]:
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


def _replica_owner_id() -> str:
    return (
        os.getenv("ORCHESTRATOR_INSTANCE_ID", "").strip()
        or f"{socket.gethostname()}:{os.getpid()}"
    )


@asynccontextmanager
async def acquire_lifecycle_recovery_lease(
    app: FastAPI,
    *,
    lock_name: str = "lifecycle-recovery",
    owner_id: str | None = None,
    ttl_seconds: int = 30,
) -> AsyncIterator[LeaseHandle]:
    """Acquire the leader lease protecting orchestrator recovery/maintenance sweeps."""
    resolved_owner = owner_id or _replica_owner_id()
    async with acquire_distributed_lease(
        getattr(app.state, "redis", None),
        lock_name,
        owner_id=resolved_owner,
        ttl_seconds=ttl_seconds,
    ) as lease:
        yield lease


async def run_lifecycle_recovery_sweep(
    app: FastAPI,
    sweep_fn: Callable[[FastAPI], Awaitable[bool]],
    *,
    ttl_seconds: int = 30,
    owner_id: str | None = None,
) -> bool:
    """Run a lifecycle recovery sweep only when this replica holds the leader lease."""
    async with acquire_lifecycle_recovery_lease(
        app,
        lock_name="lifecycle-recovery",
        owner_id=owner_id,
        ttl_seconds=ttl_seconds,
    ) as lease:
        if not lease.acquired:
            LOGGER.info(
                "skipping lifecycle recovery sweep; leader lease not acquired (mode=%s)",
                lease.mode,
            )
            return False
        return await sweep_fn(app)


async def _run_with_lease_renewal(
    redis_client: Any,
    lease: LeaseHandle,
    work_coro: Awaitable[Any],
    *,
    ttl_seconds: int = 30,
) -> Any:
    """Run ``work_coro`` while periodically renewing ``lease`` in Redis."""
    if lease.mode == "local" or redis_client is None:
        return await work_coro

    renew_interval = max(1.0, float(ttl_seconds) / 3.0)
    work: asyncio.Task[Any] = asyncio.create_task(work_coro)  # type: ignore[arg-type]
    try:
        while not work.done():
            done, _ = await asyncio.wait({work}, timeout=renew_interval)
            if done:
                break
            try:
                renewed = await asyncio.wait_for(
                    renew_distributed_lease(redis_client, lease, ttl_seconds),
                    timeout=renew_interval,
                )
            except (TimeoutError, Exception):
                renewed = False
            if not renewed:
                LOGGER.warning("Lost background job lease %s; cancelling work", lease.name)
                work.cancel()
                await asyncio.gather(work, return_exceptions=True)
                return None
        return await work
    finally:
        if not work.done():
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)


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
            redis_client = getattr(app.state, "redis", None)
            async with acquire_distributed_lease(
                redis_client,
                "knowledge-pack-worker",
                owner_id=_replica_owner_id(),
                ttl_seconds=30,
            ) as lease:
                if not lease.acquired:
                    LOGGER.debug(
                        "skipping knowledge_pack_worker_loop sweep; lease held elsewhere (mode=%s)",
                        lease.mode,
                    )
                    continue
                _, db_ready = await ensure_runtime_ready(app)
                if not db_ready:
                    continue
                stats = await _run_with_lease_renewal(
                    redis_client,
                    lease,
                    asyncio.to_thread(
                        process_pending_jobs,
                        PostgresKnowledgePackStore(),
                        settings=settings,
                        limit=25,
                        worker_id="orchestrator-bg-worker",
                    ),
                    ttl_seconds=30,
                )
                if isinstance(stats, dict) and stats.get("processed", 0) > 0:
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

            redis_client = getattr(app.state, "redis", None)
            async with acquire_distributed_lease(
                redis_client,
                "knowledge-lake-refresh",
                owner_id=_replica_owner_id(),
                ttl_seconds=30,
            ) as lease:
                if not lease.acquired:
                    LOGGER.debug(
                        "skipping knowledge_lake_refresh_loop sweep; lease held elsewhere (mode=%s)",
                        lease.mode,
                    )
                    continue
                _, db_ready = await ensure_runtime_ready(app)
                if not db_ready:
                    continue

                LOGGER.info(
                    "Starting background auto-refresh for knowledge lake bootstrap documents."
                )
                await _run_with_lease_renewal(
                    redis_client,
                    lease,
                    run_fetch_phase(
                        mission_id=_KNOWLEDGE_LAKE_ID,
                        required_languages=list(SUPPORTED_LANGUAGES),
                        settings=settings,
                    ),
                    ttl_seconds=30,
                )
                LOGGER.info(
                    "Background auto-refresh for knowledge lake bootstrap documents completed."
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception("knowledge lake refresh loop iteration failed")


async def handle_sigma_knowledge_ready(message: dict[str, Any], *, app: FastAPI) -> None:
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


def mission_id_from_delta(content: dict[str, Any], message: dict[str, Any]) -> str:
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


def _resolve_support_delta_kind(
    *,
    verification_method: str,
    corr_id: str,
    sender: str,
) -> str | None:
    for method_key, suffix in _SUPPORT_DELTA_METHODS:
        if verification_method == method_key or corr_id.endswith(suffix):
            return method_key
    if sender and sender not in _POD_AUDITOR_IDS:
        return verification_method or sender.lower().replace("-", "_")
    return None


_DELTA_VERDICT_LOCKS: WeakKeyDictionary[
    asyncio.AbstractEventLoop, OrderedDict[str, list[Any]]
] = WeakKeyDictionary()
_MAX_DELTA_VERDICT_LOCKS = 256


@asynccontextmanager
async def _mission_delta_verdict_lock(mission_id: str) -> AsyncIterator[None]:
    """Serialize concurrent in-process Delta verdict updates per mission without evicting active locks."""
    loop = asyncio.get_running_loop()
    pool = _DELTA_VERDICT_LOCKS.get(loop)
    if pool is None:
        pool = OrderedDict()
        _DELTA_VERDICT_LOCKS[loop] = pool
    entry = pool.get(mission_id)
    if entry is None:
        if len(pool) >= _MAX_DELTA_VERDICT_LOCKS:
            for candidate_id, candidate_entry in list(pool.items()):
                if candidate_entry[1] == 0 and not candidate_entry[0].locked():
                    pool.pop(candidate_id, None)
                    break
        entry = [asyncio.Lock(), 0]
        pool[mission_id] = entry
    else:
        pool.move_to_end(mission_id)
    entry[1] += 1
    lock: asyncio.Lock = entry[0]
    try:
        async with lock:
            yield
    finally:
        current = pool.get(mission_id)
        if current is entry:
            current[1] -= 1


async def _persist_support_delta_verdict(
    settings: Any,
    mission_id: str,
    support_kind: str,
    verdict_record: dict[str, Any],
) -> MissionRecord | None:
    """Atomically merge ``support_delta_verdicts[support_kind]`` under row/mission lock."""
    from . import storage_missions

    merge_fn = getattr(storage, "merge_mission_metadata_fields", None)
    real_merge = getattr(storage_missions, "merge_mission_metadata_fields", None)
    locked_update = getattr(storage_missions, "_locked_mission_metadata_update", None)
    if merge_fn is real_merge and callable(locked_update):
        def _merge_nested(metadata: dict[str, Any], _mission: MissionRecord) -> dict[str, Any]:
            merged = dict(metadata)
            existing_support = (
                dict(merged["support_delta_verdicts"])
                if isinstance(merged.get("support_delta_verdicts"), dict)
                else {}
            )
            existing_support[support_kind] = verdict_record
            merged["support_delta_verdicts"] = existing_support
            return merged

        return await asyncio.to_thread(locked_update, settings, mission_id, _merge_nested)

    async with _mission_delta_verdict_lock(mission_id):
        mission = await asyncio.to_thread(storage.fetch_mission, settings, mission_id)
        if mission is None:
            return None
        existing_support = (
            dict(mission.metadata["support_delta_verdicts"])
            if isinstance(mission.metadata, dict)
            and isinstance(mission.metadata.get("support_delta_verdicts"), dict)
            else {}
        )
        existing_support[support_kind] = verdict_record
        return await asyncio.to_thread(
            storage.merge_mission_metadata_fields,
            settings,
            mission_id,
            {"support_delta_verdicts": existing_support},
        )


async def handle_delta_audit_verdict(message: dict[str, Any], *, app: FastAPI) -> None:
    """Delta lane handler: record a pod-audit verdict via row-locked metadata merge."""
    settings = app.state.settings
    if not getattr(settings, "event_driven_control_plane_enabled", False):
        return

    raw_payload = message.get("payload")
    payload: dict[str, Any] = raw_payload if isinstance(raw_payload, dict) else {}
    raw_envelope = message.get("envelope")
    envelope: dict[str, Any] = raw_envelope if isinstance(raw_envelope, dict) else {}
    raw_content = payload.get("content")
    content: dict[str, Any] = raw_content if isinstance(raw_content, dict) else payload
    correlation = {
        "correlation_id": message.get("correlation_id") or envelope.get("correlation_id"),
    }

    mission_id = mission_id_from_delta(content, correlation)
    if not mission_id:
        LOGGER.warning("Delta verdict without a resolvable mission_id; ignoring")
        return

    audit_result = str(content.get("audit_result") or "").strip().lower()
    verification_method = str(content.get("verification_method") or "").strip().lower()
    raw_findings = content.get("findings")
    findings: dict[str, Any] = raw_findings if isinstance(raw_findings, dict) else {}
    corr_id = str(correlation.get("correlation_id") or "")
    verdict_record = {
        "audit_result": audit_result,
        "passed": audit_result in _DELTA_PASS_RESULTS,
        "pod": findings.get("pod"),
        "verification_method": content.get("verification_method"),
        "tolerance_score": content.get("tolerance_score"),
        "consumed_at": datetime.now(UTC).isoformat(),
        "correlation_id": corr_id or None,
    }
    sender = str(
        message.get("sender")
        or envelope.get("sender")
        or payload.get("sender")
        or ""
    ).strip().upper()
    support_kind = _resolve_support_delta_kind(
        verification_method=verification_method,
        corr_id=corr_id,
        sender=sender,
    )

    if support_kind is not None:
        updated = await _persist_support_delta_verdict(
            settings,
            mission_id,
            support_kind,
            verdict_record,
        )
    else:
        updated = await asyncio.to_thread(
            storage.merge_mission_metadata_fields,
            settings,
            mission_id,
            {DELTA_AUDIT_GATE_KEY: verdict_record},
        )
    if updated is None:
        LOGGER.warning("Delta verdict for unknown mission %s; ignoring", mission_id)
        return
    LOGGER.info(
        "Delta audit verdict consumed: mission=%s kind=%s result=%s passed=%s",
        mission_id,
        support_kind or "pod_audit",
        audit_result or "<empty>",
        verdict_record["passed"],
    )


async def handle_rho_traffic_control(message: dict[str, Any]) -> None:
    """Rho lane handler: apply AGENT-03-BROKER rate-limit/throttle directives."""
    from .broker_throttle import record_rho_throttle  # noqa: PLC0415

    raw_payload = message.get("payload")
    payload: dict[str, Any] = raw_payload if isinstance(raw_payload, dict) else {}
    action = str(payload.get("rate_limit_action") or "").strip()
    target = str(payload.get("agent_target") or "global").strip() or "global"
    raw_meta = payload.get("metadata")
    meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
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


async def protocol_bus_consumer_loop(
    app: FastAPI,
    *,
    handlers: dict[str, Any] | None = None,
) -> None:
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

    lane_handlers = handlers or {
        "sigma": lambda message: handle_sigma_knowledge_ready(message, app=app),
        # Delta is load bearing when EDCP is on: the gate in
        # _advance_verified_to_complete refuses COMPLETE without a consumed
        # verdict, so a down consumer blocks rather than silently completes.
        "delta": lambda message: handle_delta_audit_verdict(message, app=app),
        # Rho activates AGENT-03-BROKER concurrency backoff on HTTP 429 bursts.
        "rho": handle_rho_traffic_control,
    }

    while True:
        try:
            redis_ready, _ = await ensure_runtime_ready(app)
            redis_client = getattr(app.state, "redis", None)
            if not redis_ready or redis_client is None:
                await asyncio.sleep(2.0)
                continue

            from .broker_throttle import configure_throttle_redis  # noqa: PLC0415

            configure_throttle_redis(redis_client)
            use_consumer_group = os.getenv(
                "PROTOCOL_BUS_USE_CONSUMER_GROUP", "true"
            ).strip().lower() not in {"0", "false", "no", "off"}
            consumer = ProtocolBusConsumer(
                redis_client=redis_client,
                agent_id=ORCHESTRATOR_BUS_AGENT_ID,
                handlers=lane_handlers,
                # Default to consumer-group mode for single-pass PEL drain and
                # XAUTOCLAIM durability; set PROTOCOL_BUS_USE_CONSUMER_GROUP=false
                # to opt back into legacy XREAD mode.
                use_consumer_group=use_consumer_group,
                consumer_group="protocol-bus-orchestrator",
                consumer_name=f"{ORCHESTRATOR_BUS_AGENT_ID}:{_replica_owner_id()}",
            )
            app.state.protocol_bus_consumer = consumer
            await consumer.start()
            # start() only returns when the consumer stops (e.g. all lanes
            # errored out); loop back to re-establish after a short pause.
            await asyncio.sleep(2.0)
        except asyncio.CancelledError:
            active_consumer = getattr(app.state, "protocol_bus_consumer", None)
            if active_consumer is not None:
                active_consumer.stop()
            raise
        except Exception:
            LOGGER.exception("protocol bus consumer loop iteration failed")
            await asyncio.sleep(2.0)


async def _cancel_and_await_task(
    task: Any,
    label: str,
    *,
    timeout_seconds: float = 5.0,
) -> None:
    cancel = getattr(task, "cancel", None)
    if callable(cancel):
        try:
            cancel()
        except Exception:
            LOGGER.warning("failed to cancel shutdown task %s", label, exc_info=True)
    if not hasattr(task, "__await__"):
        return
    try:
        with suppress(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=max(0.5, float(timeout_seconds)))
    except TimeoutError:
        LOGGER.warning("timed out waiting %.1fs for task %s to cancel", timeout_seconds, label)
    except Exception:
        LOGGER.warning("error awaiting cancelled task %s", label, exc_info=True)


async def _drain_llm_background_tasks(*, timeout_seconds: float = 5.0) -> None:
    try:
        from .llm_delegation import config as llm_config  # noqa: PLC0415
    except Exception:
        return
    drain_fn = getattr(llm_config, "drain_background_tasks", None)
    if callable(drain_fn):
        try:
            await asyncio.wait_for(drain_fn(timeout=timeout_seconds), timeout=timeout_seconds + 1.0)
        except Exception:
            LOGGER.warning("draining llm_delegation background tasks timed out", exc_info=True)
        return
    bg_tasks = list(getattr(llm_config, "_BACKGROUND_TASKS", ()) or ())
    awaitable_bg = [t for t in bg_tasks if hasattr(t, "__await__") and not getattr(t, "done", lambda: False)()]
    if not awaitable_bg:
        return
    try:
        await asyncio.wait_for(
            asyncio.gather(*awaitable_bg, return_exceptions=True),
            timeout=max(0.5, float(timeout_seconds)),
        )
    except TimeoutError:
        for task in awaitable_bg:
            cancel = getattr(task, "cancel", None)
            if callable(cancel):
                cancel()


async def _cancel_lifecycle_tasks(app: FastAPI, *, grace_seconds: float) -> None:
    lifecycle_tasks = getattr(app.state, "lifecycle_tasks", {})
    awaitables: list[Any] = []
    for task_id, task in list(lifecycle_tasks.items()):
        cancel = getattr(task, "cancel", None)
        if callable(cancel):
            try:
                cancel()
            except Exception:
                LOGGER.warning("failed to cancel lifecycle task %s", task_id, exc_info=True)
        if hasattr(task, "__await__"):
            awaitables.append(task)
    if not awaitables:
        return
    try:
        await asyncio.wait_for(
            asyncio.gather(*awaitables, return_exceptions=True),
            timeout=max(1.0, float(grace_seconds)),
        )
    except TimeoutError:
        LOGGER.warning(
            "shutdown grace window (%.1fs) elapsed with %d lifecycle task(s) still running",
            grace_seconds,
            sum(1 for t in awaitables if not getattr(t, "done", lambda: True)()),
        )


async def _close_app_resources(app: FastAPI) -> None:
    try:
        if app.state.redis is not None:
            aclose = getattr(app.state.redis, "aclose", None)
            if callable(aclose):
                await aclose()
            else:
                await app.state.redis.close()
    except Exception:
        LOGGER.warning("failed to close Redis client during shutdown", exc_info=True)
    finally:
        try:
            storage.close_connection_pool()
        except Exception:
            LOGGER.warning("failed to close Postgres pool during shutdown", exc_info=True)


async def shutdown_app_tasks(app: FastAPI) -> None:
    """Bounded graceful shutdown: stop intake, drain lifecycle & background tasks, close pools."""
    grace_seconds = max(
        2.0,
        float(os.getenv("ORCHESTRATOR_SHUTDOWN_GRACE_SECONDS", "20.0") or "20.0"),
    )
    try:
        # 1. Stop intake and self-heal first so no new work is accepted during drain.
        for task_attr in (
            "consumer_task",
            "self_heal_task",
            "lifecycle_recovery_task",
            "agent_heartbeat_task",
            "knowledge_refresh_task",
            "knowledge_pack_worker_task",
            "stale_consumer_reap_task",
            "protocol_bus_consumer_task",
            "nightshift_scheduler_task",
        ):
            task = getattr(app.state, task_attr, None)
            if task is not None:
                await _cancel_and_await_task(task, task_attr, timeout_seconds=min(5.0, grace_seconds))
                # A finished task left here would make a later start report itself unhealthy.
                setattr(app.state, task_attr, None)

        # 2. Cancel and await active lifecycle tasks within the bounded grace window.
        await _cancel_lifecycle_tasks(app, grace_seconds=grace_seconds)

        # 3. Drain fire-and-forget LLM cost-ledger background tasks before closing pools.
        await _drain_llm_background_tasks(timeout_seconds=min(5.0, grace_seconds))
    finally:
        # 4. Always close Redis and PostgreSQL pools even if a task timed out.
        await _close_app_resources(app)
