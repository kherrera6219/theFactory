"""Pod Worker FastAPI entrypoint and backward-compatible runtime façade."""

from __future__ import annotations

import asyncio
import inspect
import logging
import os
import re
import sys
import uuid
from collections.abc import Sequence
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx  # noqa: F401 - exposed on façade for test monkeypatching
import redis.asyncio as redis
from fastapi import FastAPI, HTTPException
from prometheus_client import Counter, Histogram
from redis.exceptions import ResponseError  # noqa: F401 - exposed on façade for tests

from pod_worker.routes import build_pod_worker_router, health, livez, metrics, readyz
from shared_runtime.agent_keys import (
    configured_agent_service_key_map,
    enforce_production_service_auth_config,
    normalize_agent_id,
    service_api_key_for_agent,
)
from shared_runtime.http_errors import install_standard_error_handlers
from shared_runtime.logging_config import configure_logging
from shared_runtime.paths import resolve_protocol_path, resolve_schema_path
from shared_runtime.payload_summary import summarize_mapping as _summarize_mapping  # noqa: F401
from shared_runtime.protocol import (
    ProtocolValidationError,
    load_event_schema,
    load_topics,
    parse_date_time,
    validate_envelope,
)
from shared_runtime.structured_logging import (
    configure_structured_logging,
    install_mission_log_context_middleware,
)

from .consumer import (
    agent_heartbeat_loop as _agent_heartbeat_loop,
)
from .consumer import (
    consumer_loop as _consumer_loop,
)
from .consumer import (
    process_state_entry as _process_state_entry,  # noqa: F401
)
from .consumer import (
    reclaim_pending_entries as _reclaim_pending_entries,  # noqa: F401
)
from .language_extractor import (
    JavaAstExtractor,
    JavaScriptAstExtractor,
    PythonAstExtractor,
    get_extractor,
)
from .logicnode_helpers import (
    build_schema_node as _build_schema_node_impl,
)
from .logicnode_helpers import (
    coerce_schema_node as _coerce_schema_node_impl,
)
from .logicnode_helpers import (
    enclosing_function_for_line as _enclosing_function_for_line,  # noqa: F401
)
from .logicnode_helpers import (
    extract_logicnodes_from_agent_result as _extract_logicnodes_from_agent_result,  # noqa: F401
)
from .logicnode_helpers import (
    logicnodes_from_extraction as _logicnodes_from_extraction_impl,
)
from .logicnode_helpers import (
    routing_stub_logicnode as _routing_stub_logicnode_impl,
)
from .logicnode_helpers import (
    safe_to_dict as _safe_to_dict,  # noqa: F401
)
from .logicnode_helpers import (
    summarize_value as _summarize_value,  # noqa: F401
)
from .mission_handlers import (
    handle_pod_manager_assignment as _handle_pod_manager_assignment,  # noqa: F401
)
from .mission_handlers import (
    handle_running_mission as _handle_running_mission,  # noqa: F401
)
from .orchestrator_client import (
    build_envelope as _build_envelope,  # noqa: F401
)
from .orchestrator_client import (
    emit_audit_event as _emit_audit_event,  # noqa: F401
)
from .orchestrator_client import (
    ensure_group as _ensure_group,
)
from .orchestrator_client import (
    fetch_doc_context as _fetch_doc_context,  # noqa: F401
)
from .orchestrator_client import (
    fetch_mission_agent_id as _fetch_mission_agent_id,  # noqa: F401
)
from .orchestrator_client import (
    fetch_mission_snapshot as _fetch_mission_snapshot,  # noqa: F401
)
from .orchestrator_client import (
    handoff_refined_ir as _handoff_refined_ir,  # noqa: F401
)
from .orchestrator_client import (
    has_assignment as _has_assignment,  # noqa: F401
)
from .orchestrator_client import (
    mission_matches_agent_binding as _mission_matches_agent_binding,  # noqa: F401
)
from .orchestrator_client import (
    post_agent_heartbeat as _post_agent_heartbeat,  # noqa: F401
)
from .orchestrator_client import (
    publish_event as _publish_event,  # noqa: F401
)
from .orchestrator_client import (
    request as _request,  # noqa: F401
)
from .orchestrator_client import (
    run_agent_pipeline as _run_agent_pipeline,  # noqa: F401
)
from .orchestrator_client import (
    write_dlq as _write_dlq,  # noqa: F401
)
from .partition_handlers import (
    handle_partition_ready as _handle_partition_ready,  # noqa: F401
)
from .refined_ir import build_refined_ir_module, write_refined_ir_module  # noqa: F401
from .tracing import configure_tracing
from .worker_identity import (
    _MAX_REPO_CHUNK_CONTEXT_RECORDS,  # noqa: F401
    _SOURCE_BUNDLE_FILE_PATTERN,  # noqa: F401
    DEFAULT_POD_MANAGER_AGENT_IDS,  # noqa: F401
)
from .worker_identity import (
    agent_id_from_metadata as _agent_id_from_metadata,  # noqa: F401
)
from .worker_identity import (
    agent_id_from_payload as _agent_id_from_payload,  # noqa: F401
)
from .worker_identity import (
    apply_partition_suffix as _apply_partition_suffix,  # noqa: F401
)
from .worker_identity import (
    bundle_source_segments as _bundle_source_segments,  # noqa: F401
)
from .worker_identity import (
    condensed_pod_agent_ids as _condensed_pod_agent_ids,  # noqa: F401
)
from .worker_identity import (
    default_agent_id_for_event as _default_agent_id_for_event,  # noqa: F401
)
from .worker_identity import (
    effective_worker_agent_id as _effective_worker_agent_id,
)
from .worker_identity import (
    focus_domains_for_pod as _focus_domains_for_pod,  # noqa: F401
)
from .worker_identity import (
    is_provisional_assignment as _is_provisional_assignment,  # noqa: F401
)
from .worker_identity import (
    logicnode_report_payload as _logicnode_report_payload,  # noqa: F401
)
from .worker_identity import (
    mission_id_for_request as _mission_id_for_request,  # noqa: F401
)
from .worker_identity import (
    mission_targets_supported_language as _mission_targets_supported_language,  # noqa: F401
)
from .worker_identity import (
    parse_agent_binding as _parse_agent_binding,
)
from .worker_identity import (
    partition_id as _partition_id,  # noqa: F401
)
from .worker_identity import (
    partition_items as _partition_items,  # noqa: F401
)
from .worker_identity import (
    partition_payload as _partition_payload,  # noqa: F401
)
from .worker_identity import (
    subset_source_bundle as _subset_source_bundle,  # noqa: F401
)

try:
    from orchestrator.agent_base import make_agent, make_specialist_for_language  # noqa: F401
    from orchestrator.agent_registry import normalize_language  # noqa: F401
except ModuleNotFoundError:
    ORCHESTRATOR_SERVICE_ROOT = Path(__file__).resolve().parents[3] / "services" / "orchestrator"
    if ORCHESTRATOR_SERVICE_ROOT.exists():
        sys.path.insert(0, str(ORCHESTRATOR_SERVICE_ROOT))
    from orchestrator.agent_base import make_agent, make_specialist_for_language  # noqa: F401
    from orchestrator.agent_registry import normalize_language  # noqa: F401

configure_logging("pod-worker")
if os.getenv("STRUCTURED_JSON_LOGS", "").strip().lower() in {"1", "true", "yes", "on"}:
    configure_structured_logging("pod-worker")
LOGGER = logging.getLogger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
STATE_STREAM = os.getenv("STATE_STREAM", "missions.state")
CONSUMER_GROUP = os.getenv("POD_WORKER_GROUP", "pod-workers")
CONSUMER_NAME = os.getenv("POD_WORKER_NAME", f"pod-worker-{uuid.uuid4()}")
ORCHESTRATOR_URL = os.getenv("ORCHESTRATOR_URL", "http://orchestrator:8001")
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()
SERVICE_API_KEY = os.getenv("SERVICE_API_KEY", "worker-key")
AGENT_SERVICE_API_KEYS = os.getenv("AGENT_SERVICE_API_KEYS", "")
AGENT_SERVICE_KEY_MODE = os.getenv("AGENT_SERVICE_KEY_MODE", "shared").strip().lower() or "shared"
POD_WORKER_PEL_IDLE_MS = max(1000, int(os.getenv("POD_WORKER_PEL_IDLE_MS", "300000")))
POD_WORKER_MAX_DELIVERIES = max(1, int(os.getenv("POD_WORKER_MAX_DELIVERIES", "5")))
if ENVIRONMENT == "production":
    if AGENT_SERVICE_KEY_MODE != "strict":
        LOGGER.warning(
            "SECURITY: pod-worker running with AGENT_SERVICE_KEY_MODE=%s in production; "
            "set AGENT_SERVICE_KEY_MODE=strict with per-agent keys to prevent identity spoofing",
            AGENT_SERVICE_KEY_MODE,
        )
        if SERVICE_API_KEY in {"", "worker-key"}:
            raise RuntimeError(
                "SERVICE_API_KEY must be explicitly set in production when "
                "AGENT_SERVICE_KEY_MODE=shared"
            )
REQUEST_TIMEOUT_SECONDS = float(os.getenv("ORCHESTRATOR_TIMEOUT_SECONDS", "5.0"))
REQUEST_MAX_RETRIES = int(os.getenv("ORCHESTRATOR_MAX_RETRIES", "3"))
POD_NAME = os.getenv("POD_NAME", "podA")
SUPPORTED_LANGUAGES = {
    language.strip().lower()
    for language in os.getenv("SUPPORTED_LANGUAGES", "python,typescript,javascript,ruby,php").split(
        ","
    )
    if language.strip()
}
AGENT_BINDING = os.getenv("AGENT_BINDING", "")
WORKER_AGENT_ID = os.getenv("WORKER_AGENT_ID", "").strip().upper()
HEARTBEAT_INTERVAL_SECONDS = max(
    5.0,
    float(os.getenv("AGENT_HEARTBEAT_INTERVAL_SECONDS", "15.0")),
)
REFINED_IR_STORE_PATH = os.getenv("REFINED_IR_STORE_PATH", "").strip()
PYTHON_AST_EXTRACTOR_ENABLED = (
    os.getenv("PYTHON_AST_EXTRACTOR_ENABLED", "false").strip().lower() == "true"
)
JS_AST_EXTRACTOR_ENABLED = os.getenv("JS_AST_EXTRACTOR_ENABLED", "false").strip().lower() == "true"
JAVA_AST_EXTRACTOR_ENABLED = (
    os.getenv("JAVA_AST_EXTRACTOR_ENABLED", "false").strip().lower() == "true"
)

MAX_STREAM_LEN = int(os.getenv("MAX_STREAM_LEN", "20000"))
POD_DLQ_STREAM = os.getenv("POD_DLQ_STREAM", "factory:dlq:pod-worker")
PAYLOAD_REF_PATTERN = re.compile(r"^registry://")

EVENT_SCHEMA_PATH = resolve_schema_path("event.envelope.schema.json", anchor_file=Path(__file__))
TOPICS_PATH = resolve_protocol_path("topics.yaml", anchor_file=Path(__file__))

TASKS_PROCESSED = Counter(
    "pod_worker_tasks_processed_total",
    "Total mission events processed by pod worker",
    ("pod_name", "agent_id"),
)
TASKS_FAILED = Counter(
    "pod_worker_tasks_failed_total",
    "Total mission events failed by pod worker",
    ("pod_name", "agent_id"),
)
TASK_LATENCY_SECONDS = Histogram(
    "pod_worker_task_latency_seconds",
    "Mission event processing latency for pod worker",
    ("pod_name", "agent_id"),
)
CONCEPTS_EXTRACTED = Counter(
    "pod_worker_concepts_extracted_total",
    "Total computational concepts extracted by pod worker",
    ("pod_name", "agent_id", "language"),
)
EXTRACTION_LATENCY = Histogram(
    "pod_worker_extraction_latency_seconds",
    "Source code extraction latency for pod worker",
    ("pod_name", "agent_id"),
)
AGENT_EXECUTION_LATENCY = Histogram(
    "pod_worker_agent_execution_latency_seconds",
    "Agent execution latency for pod worker mission handling",
    ("pod_name", "agent_id", "category"),
)
AGENT_HEARTBEAT_ATTEMPTS = Counter(
    "pod_worker_agent_heartbeat_attempts_total",
    "Total agent heartbeat attempts emitted by pod worker",
    ("pod_name", "agent_id", "status"),
)
BINDING_SKIPS = Counter(
    "pod_worker_binding_skips_total",
    "Total missions skipped because agent binding did not match",
    ("pod_name", "reason"),
)
INTERNAL_AUTH_REJECTIONS = Counter(
    "pod_worker_internal_auth_rejections_total",
    "Total orchestrator internal endpoint auth rejections observed by pod worker",
    ("pod_name",),
)

INTERNAL_AUTH_FAILURES = 0
LAST_INTERNAL_AUTH_STATUS: int | None = None
AGENT_BINDINGS = _parse_agent_binding(AGENT_BINDING)
AGENT_BINDING_SET = frozenset(AGENT_BINDINGS)

CONDENSED_POD_AGENT_IDS: dict[str, tuple[str, ...]] = {
    "poda": (
        "AGENT-12-PODA-MGR",
        "AGENT-13-PODA-AUDIT",
        "AGENT-14-PYTHON",
        "AGENT-15-JAVASCRIPT",
        "AGENT-16-RUBY",
        "AGENT-17-PHP",
    ),
    "podb": (
        "AGENT-18-PODB-MGR",
        "AGENT-19-PODB-AUDIT",
        "AGENT-20-C",
        "AGENT-21-CPP",
        "AGENT-22-RUST",
        "AGENT-23-ZIG",
        "AGENT-36-GO",
    ),
    "podc": (
        "AGENT-24-PODC-MGR",
        "AGENT-25-PODC-AUDIT",
        "AGENT-26-JAVA",
        "AGENT-27-CSHARP",
        "AGENT-28-SCALA",
        "AGENT-29-KOTLIN",
    ),
    "podd": (
        "AGENT-30-PODD-MGR",
        "AGENT-31-PODD-AUDIT",
        "AGENT-32-MATLAB",
        "AGENT-33-R",
        "AGENT-34-JULIA",
        "AGENT-35-MATHEMATICA",
        "AGENT-37-HASKELL",
        "AGENT-38-OCAML",
    ),
}


def _get_extractor(language: str) -> Any:
    """Return the appropriate extractor for *language*.

    Uses AST-backed extractors when their feature flags are true. All flagged
    paths fall back to the standard regex registry when parsing is unavailable.
    """
    if language == "python" and PYTHON_AST_EXTRACTOR_ENABLED:
        return PythonAstExtractor()
    if language in {"javascript", "typescript"} and JS_AST_EXTRACTOR_ENABLED:
        return JavaScriptAstExtractor()
    if language == "java" and JAVA_AST_EXTRACTOR_ENABLED:
        return JavaAstExtractor()
    return get_extractor(language)


def _normalize_agent_id(value: Any) -> str | None:
    return normalize_agent_id(value)


def _agent_service_key_env_name(agent_id: str) -> str | None:
    normalized = _normalize_agent_id(agent_id)
    if normalized is None:
        return None
    return f"{normalized.replace('-', '_')}_SERVICE_API_KEY"


def _parse_agent_service_key_map(raw: str) -> dict[str, str]:
    return configured_agent_service_key_map(raw, env={})


def _configured_agent_service_key_map() -> dict[str, str]:
    return configured_agent_service_key_map(AGENT_SERVICE_API_KEYS)


def _service_api_key_for_agent(agent_id: str | None) -> str:
    return service_api_key_for_agent(
        agent_id,
        fallback_key=SERVICE_API_KEY,
        raw_mapping=AGENT_SERVICE_API_KEYS,
        key_mode=AGENT_SERVICE_KEY_MODE,
    )


def _build_schema_node(
    *,
    node_id: str,
    concept_id: str,
    concept: str,
    domain: str,
    intent: str,
    extraction_language: str,
    target_language: str,
    source_file: str,
    snippet: str,
    agent_id: str,
    extra_payload: dict[str, Any] | None = None,
    types_in: Sequence[str] | None = None,
    types_out: Sequence[str] | None = None,
    purity: str | None = None,
) -> dict[str, Any]:
    return _build_schema_node_impl(
        pod_name=POD_NAME,
        node_id=node_id,
        concept_id=concept_id,
        concept=concept,
        domain=domain,
        intent=intent,
        extraction_language=extraction_language,
        target_language=target_language,
        source_file=source_file,
        snippet=snippet,
        agent_id=agent_id,
        extra_payload=extra_payload,
        types_in=types_in,
        types_out=types_out,
        purity=purity,
    )


def _coerce_schema_node(
    logicnode: dict[str, Any],
    *,
    node_id: str,
    extraction_language: str,
    target_language: str,
    agent_id: str,
) -> dict[str, Any]:
    return _coerce_schema_node_impl(
        logicnode,
        pod_name=POD_NAME,
        node_id=node_id,
        extraction_language=extraction_language,
        target_language=target_language,
        agent_id=agent_id,
    )


def _routing_stub_logicnode(
    *,
    mission_id: str,
    extraction_language: str,
    target_language: str,
    agent_id: str,
    node_id: str | None = None,
) -> dict[str, Any]:
    return _routing_stub_logicnode_impl(
        pod_name=POD_NAME,
        mission_id=mission_id,
        extraction_language=extraction_language,
        target_language=target_language,
        agent_id=agent_id,
        node_id=node_id,
    )


def _logicnodes_from_extraction(
    *,
    mission_id: str,
    target_language: str,
    extraction_language: str,
    concepts: list[Any],
    source_file: str = "",
    agent_id: str = "",
    functions: Sequence[Any] | None = None,
) -> list[dict[str, Any]]:
    return _logicnodes_from_extraction_impl(
        pod_name=POD_NAME,
        mission_id=mission_id,
        target_language=target_language,
        extraction_language=extraction_language,
        concepts=concepts,
        source_file=source_file,
        agent_id=agent_id,
        functions=functions,
    )


def _parse_date_time(value: str) -> datetime:
    return parse_date_time(value)


def _load_event_schema() -> dict[str, Any]:
    return load_event_schema(EVENT_SCHEMA_PATH)


def _load_topics() -> set[str]:
    return load_topics(TOPICS_PATH)


def _validate_envelope(envelope: dict[str, Any]) -> None:
    validate_envelope(
        envelope,
        schema=_load_event_schema(),
        topics=_load_topics(),
        payload_ref_pattern=PAYLOAD_REF_PATTERN,
    )


def _log_consumer_task_exit(task: asyncio.Task[Any]) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        LOGGER.error("pod-worker consumer task crashed", exc_info=exc)


async def _shutdown_worker_resources(app: FastAPI) -> None:
    for task_name in ("consumer_task", "heartbeat_task"):
        task = getattr(app.state, task_name, None)
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    http_client = getattr(app.state, "http_client", None)
    if http_client is not None:
        with suppress(Exception):
            await http_client.aclose()
    aclose = getattr(app.state.redis, "aclose", None)
    if callable(aclose):
        await aclose()
        return
    close = getattr(app.state.redis, "close", None)
    if callable(close):
        result = close()
        if inspect.isawaitable(result):
            await result


@asynccontextmanager
async def lifespan(app: FastAPI):
    global INTERNAL_AUTH_FAILURES, LAST_INTERNAL_AUTH_STATUS
    app.state.redis = redis.from_url(
        REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=5.0,
        socket_timeout=15.0,
    )
    app.state.consumer_task = None
    app.state.consumer_started = False
    app.state.heartbeat_task = None
    app.state.http_client = httpx.AsyncClient(
        timeout=REQUEST_TIMEOUT_SECONDS,
        limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
    )
    app.state.processed = 0
    app.state.errors = 0
    INTERNAL_AUTH_FAILURES = 0
    LAST_INTERNAL_AUTH_STATUS = None

    enforce_production_service_auth_config(
        environment=ENVIRONMENT,
        service_api_key=SERVICE_API_KEY,
        key_mode=AGENT_SERVICE_KEY_MODE,
        required_agent_ids=(_effective_worker_agent_id(),),
        raw_mapping=AGENT_SERVICE_API_KEYS,
        service_name="pod-worker",
    )

    if AGENT_SERVICE_KEY_MODE == "shared":
        LOGGER.warning(
            "AGENT_SERVICE_KEY_MODE is 'shared'; all agents without a dedicated key will use "
            "the shared SERVICE_API_KEY. Set AGENT_SERVICE_KEY_MODE=strict in production."
        )
    if AGENT_BINDING_SET:
        _known_agent_pattern = re.compile(r"^AGENT-\d{2}-[A-Z0-9-]+$")
        _invalid_bindings = [aid for aid in AGENT_BINDINGS if not _known_agent_pattern.match(aid)]
        if _invalid_bindings:
            LOGGER.warning(
                "AGENT_BINDING contains unrecognized agent IDs: %s. "
                "These agents will never match any mission event.",
                ", ".join(_invalid_bindings),
            )

    await app.state.redis.ping()
    await _ensure_group(app.state.redis)
    consumer_task = asyncio.create_task(_consumer_loop(app))
    if hasattr(consumer_task, "add_done_callback"):
        consumer_task.add_done_callback(_log_consumer_task_exit)
    app.state.consumer_task = consumer_task
    app.state.consumer_started = True
    app.state.heartbeat_task = asyncio.create_task(_agent_heartbeat_loop(app))
    yield
    await _shutdown_worker_resources(app)


app = FastAPI(title=f"HolyGrail Pod Worker ({POD_NAME})", version="0.1.0", lifespan=lifespan)
configure_tracing(app, service_name="pod-worker")
install_standard_error_handlers(app, component="pod-worker", logger=LOGGER)
install_mission_log_context_middleware(app)

router = build_pod_worker_router()
app.include_router(router)

__all__ = [
    "app",
    "livez",
    "health",
    "readyz",
    "metrics",
    "HTTPException",
    "ProtocolValidationError",
]
