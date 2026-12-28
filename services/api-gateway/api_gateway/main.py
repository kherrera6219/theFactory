import asyncio
import hmac
import logging
import os
import re
import sys
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, cast

import httpx  # noqa: F401
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from api_gateway.routers.admin import (  # noqa: F401
    approve_knowledge_pack_proxy,
    build_admin_router,
    create_gateway_diagnostics,
    erase_mission_compliance_proxy,
    export_dsar_data_proxy,
    get_knowledge_pack_revisions_proxy,
    list_knowledge_packs_proxy,
    preview_knowledge_pack_proxy,
    process_knowledge_pack_jobs_proxy,
    publish_knowledge_pack_proxy,
    query_knowledge_packs_proxy,
    revoke_bearer_token_proxy,
    revoke_knowledge_pack_proxy,
    rollback_knowledge_pack_proxy,
    stage_knowledge_pack_proxy,
    trigger_gateway_backup,
    upload_knowledge_pack_proxy,
    verify_audit_chain_proxy,
)
from api_gateway.routers.builder import (  # noqa: F401
    build_builder_router,
    create_builder_preview,
)
from api_gateway.routers.mission_mutations import (  # noqa: F401
    build_mission_mutations_router,
    create_mission,
    stream_state_events,
    update_mission_state,
)
from api_gateway.routers.missions import build_missions_router
from api_gateway.routers.operations import build_operations_router
from api_gateway.routers.system import build_system_router
from shared_runtime.http_errors import (
    build_http_error_response,
    install_standard_error_handlers,
)
from shared_runtime.logging_config import configure_logging
from shared_runtime.protocol import ProtocolValidationError  # noqa: F401
from shared_runtime.redis_stream_consumer import compute_backoff_with_jitter
from shared_runtime.structured_logging import (
    configure_structured_logging,
    install_mission_log_context_middleware,
)

from .auth_helpers import (  # noqa: F401
    caller_identity_headers as _caller_identity_headers,
)
from .auth_helpers import (  # noqa: F401
    claim_includes_required_role as _claim_includes_required_role,
)
from .auth_helpers import (
    classify_auth_failure_reason as _classify_auth_failure_reason,
)
from .auth_helpers import (
    configured_cors_origins as _configured_cors_origins,
)
from .auth_helpers import decode_oidc_token as _decode_oidc_token  # noqa: F401
from .auth_helpers import decode_oidc_token_async as _decode_oidc_token_async  # noqa: F401
from .auth_helpers import (  # noqa: F401
    ensure_bearer_not_revoked_async as _ensure_bearer_not_revoked_async,
)
from .auth_helpers import extract_bearer_token as _extract_bearer_token  # noqa: F401
from .auth_helpers import gateway_api_key_roles as _gateway_api_key_roles  # noqa: F401
from .auth_helpers import match_gateway_api_key as _match_gateway_api_key  # noqa: F401
from .auth_helpers import operator_header_from_auth as _operator_header_from_auth  # noqa: F401
from .auth_helpers import require_admin_access as _require_admin_access  # noqa: F401
from .auth_helpers import require_api_key_role as _require_api_key_role  # noqa: F401
from .auth_helpers import (  # noqa: F401
    require_compliance_read_access as _require_compliance_read_access,
)
from .auth_helpers import (  # noqa: F401
    require_internal_service_api_key as _require_internal_service_api_key,
)
from .auth_helpers import require_mutation_access as _require_mutation_access  # noqa: F401
from .auth_helpers import require_operator_access as _require_operator_access  # noqa: F401
from .auth_helpers import require_reader_access as _require_reader_access  # noqa: F401
from .auth_helpers import (  # noqa: F401
    resolve_mutation_forward_headers as _resolve_mutation_forward_headers,
)
from .auth_helpers import route_prefix as _route_prefix
from .auth_helpers import tokens_from_claim_value as _tokens_from_claim_value  # noqa: F401
from .auth_helpers import validate_startup_auth_config as _validate_startup_auth_config
from .idempotency import install_idempotency_middleware
from .llm_preview_helpers import _GEMINI_3_MODEL_PATTERN  # noqa: F401
from .llm_preview_helpers import anthropic_builder_preview as _anthropic_builder_preview  # noqa: F401
from .llm_preview_helpers import build_builder_prompt as _build_builder_prompt  # noqa: F401
from .llm_preview_helpers import (  # noqa: F401
    build_offline_builder_preview as _build_offline_builder_preview,
)
from .llm_preview_helpers import collect_distinct_lines as _collect_distinct_lines  # noqa: F401
from .llm_preview_helpers import dispatch_llm_preview as _dispatch_llm_preview  # noqa: F401
from .llm_preview_helpers import extract_anthropic_text as _extract_anthropic_text  # noqa: F401
from .llm_preview_helpers import extract_gemini_text as _extract_gemini_text  # noqa: F401
from .llm_preview_helpers import extract_openai_text as _extract_openai_text  # noqa: F401
from .llm_preview_helpers import gemini_builder_preview as _gemini_builder_preview  # noqa: F401
from .llm_preview_helpers import is_gemini_3_model as _is_gemini_3_model  # noqa: F401
from .llm_preview_helpers import normalize_builder_text as _normalize_builder_text  # noqa: F401
from .llm_preview_helpers import openai_builder_preview as _openai_builder_preview  # noqa: F401
from .llm_preview_helpers import (  # noqa: F401
    resolve_preview_model_route as _resolve_preview_model_route,
)
from .llm_preview_helpers import (  # noqa: F401
    to_gemini_thinking_level as _to_gemini_thinking_level,
)
from .metrics import (  # noqa: F401
    AUTH_FAILURES_TOTAL,
    LIVE_STREAM_CONNECTIONS,
    LIVE_STREAM_ERRORS,
    LIVE_STREAM_EVENTS,
    RATE_LIMITER_FALLBACK_TOTAL,
    REQUEST_COUNTER,
    REQUEST_LATENCY,
)
from .metrics import get_or_create_counter as _counter  # noqa: F401
from .metrics import get_or_create_histogram as _histogram  # noqa: F401
from .metrics import registered_prometheus_collector as _registered_prometheus_collector  # noqa: F401
from .middleware import (  # noqa: F401
    INTERNAL_MTLS_CA_CERT,
    INTERNAL_MTLS_CLIENT_CERT,
    INTERNAL_MTLS_CLIENT_KEY,
    INTERNAL_MTLS_ENABLED,
    OIDC_REQUIRED_TENANT,
    OIDC_STRICT_CLAIMS,
    build_mtls_ssl_context,
    validate_strict_oidc_claims,
)
from .mission_helpers import (  # noqa: F401
    active_lifecycle_engine_name as _active_lifecycle_engine_name,
)
from .mission_helpers import (  # noqa: F401
    apply_mission_classification as _apply_mission_classification,
)
from .mission_helpers import build_envelope as _build_envelope  # noqa: F401
from .mission_helpers import derive_caller_scope as _derive_caller_scope  # noqa: F401
from .mission_helpers import emit_intake_telemetry as _emit_intake_telemetry  # noqa: F401
from .mission_helpers import env_bool as _env_bool  # noqa: F401
from .mission_helpers import handle_mission_idempotency as _handle_mission_idempotency  # noqa: F401
from .mission_helpers import idempotency_redis_key as _idempotency_redis_key  # noqa: F401
from .mission_helpers import load_gateway_event_schema as _load_event_schema  # noqa: F401
from .mission_helpers import load_gateway_topics as _load_topics  # noqa: F401
from .mission_helpers import load_idempotency_record as _load_idempotency_record  # noqa: F401
from .mission_helpers import normalize_gateway_agent_id as _normalize_agent_id  # noqa: F401
from .mission_helpers import normalize_language as _normalize_language  # noqa: F401
from .mission_helpers import normalize_mission_metadata as _normalize_mission_metadata  # noqa: F401
from .mission_helpers import normalize_project_id as _normalize_project_id  # noqa: F401
from .mission_helpers import parse_date_time_value as _parse_date_time  # noqa: F401
from .mission_helpers import (  # noqa: F401
    prepare_initial_mission_payload as _prepare_initial_mission_payload,
)
from .mission_helpers import (  # noqa: F401
    reconcile_idempotent_mission as _reconcile_idempotent_mission,
)
from .mission_helpers import request_hash as _request_hash  # noqa: F401
from .mission_helpers import resolve_pod_manager_agent as _resolve_pod_manager_agent  # noqa: F401
from .mission_helpers import resolve_project_id as _resolve_project_id  # noqa: F401
from .mission_helpers import save_idempotency_record as _save_idempotency_record  # noqa: F401
from .mission_helpers import (  # noqa: F401
    should_block_prompt_input_scan as _should_block_prompt_input_scan,
)
from .mission_helpers import validate_gateway_envelope as _validate_envelope  # noqa: F401
from .openapi import OPENAPI_TAGS as _OPENAPI_TAGS
from .openapi import PUBLIC_PATHS as _PUBLIC_PATHS  # noqa: F401
from .openapi import build_custom_openapi
from .openapi import openapi_tag_for_path as _openapi_tag_for_path  # noqa: F401
from .proxy_helpers import (
    _ACTIVE_PUBLIC_REQUEST,
    _PENDING_PAGINATION_HEADERS,
    _STRUCTURED_ERROR_KEYS,  # noqa: F401
    InMemorySlidingWindowLimiter,
)
from .proxy_helpers import call_proxy_get_with_identity as _call_proxy_get_with_identity  # noqa: F401
from .proxy_helpers import call_proxy_patch_with_identity as _call_proxy_patch_with_identity  # noqa: F401
from .proxy_helpers import call_proxy_post_with_identity as _call_proxy_post_with_identity  # noqa: F401
from .proxy_helpers import check_rate_limit as _check_rate_limit
from .proxy_helpers import client_identifier as _client_identifier
from .proxy_helpers import create_internal_client as _create_internal_client  # noqa: F401
from .proxy_helpers import create_shared_http_client as _create_shared_http_client
from .proxy_helpers import dependency_status as _dependency_status
from .proxy_helpers import extract_upstream_detail as _extract_upstream_detail  # noqa: F401
from .proxy_helpers import (  # noqa: F401
    is_internal_object_store_url as _is_internal_object_store_url,
)
from .proxy_helpers import proxy_delete_internal as _proxy_delete_internal  # noqa: F401
from .proxy_helpers import proxy_get_internal as _proxy_get_internal  # noqa: F401
from .proxy_helpers import proxy_patch_internal as _proxy_patch_internal  # noqa: F401
from .proxy_helpers import proxy_post_internal as _proxy_post_internal  # noqa: F401
from .schemas import (  # noqa: F401
    _METADATA_MAX_BYTES,
    AlertStateUpdate,
    BuilderPreviewRequest,
    MissionAttachment,
    MissionCreate,
    MissionRecord,
    MissionStateUpdate,
    TokenRevokeRequest,
)
from .security_scans import _PROMPT_RISK_PRIORITY  # noqa: F401
from .security_scans import build_prompt_input_scan as _build_prompt_input_scan  # noqa: F401
from .security_scans import build_sensitive_input_scan as _build_sensitive_input_scan  # noqa: F401
from .security_scans import metadata_prompt_fields as _metadata_prompt_fields  # noqa: F401
from .security_scans import redact_mission_input_pii as _redact_mission_input_pii  # noqa: F401
from .stream_helpers import decode_state_stream_event as _decode_state_stream_event  # noqa: F401
from .stream_helpers import is_stream_event_allowed as _is_stream_event_allowed  # noqa: F401
from .stream_helpers import parse_stream_json as _parse_stream_json  # noqa: F401
from .stream_helpers import sse_event_block as _sse_event_block  # noqa: F401
from .stream_helpers import state_stream_sse_generator as _state_stream_sse_generator_impl
from .token_revocation import (  # noqa: F401
    clear_local_revocations as _clear_local_revocations,
)
from .token_revocation import is_token_revoked as _is_token_revoked  # noqa: F401
from .token_revocation import is_token_revoked_async as _is_token_revoked_async  # noqa: F401
from .token_revocation import revoke_token_jti as _revoke_token_jti  # noqa: F401
from .tracing import configure_tracing, current_trace_id
from .versioning import apply_api_version_headers

redis: Any
_RedisConnectionError: type[BaseException]
try:
    import redis.asyncio as _redis_mod
    from redis.exceptions import ConnectionError as _RedisConnErr

    redis = _redis_mod
    _RedisConnectionError = _RedisConnErr
except ModuleNotFoundError:
    redis = None

    class _UnavailableRedisError(Exception):
        pass

    _RedisConnectionError = _UnavailableRedisError

jwt: Any
PyJWKClient: Any
try:
    import jwt as _jwt_mod
    from jwt import PyJWKClient as _PyJWKClient

    jwt = _jwt_mod
    PyJWKClient = _PyJWKClient
except ModuleNotFoundError:
    jwt = None
    PyJWKClient = None

ORCHESTRATOR_URL = os.getenv("ORCHESTRATOR_URL", "http://orchestrator:8001")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
INTAKE_STREAM = os.getenv("INTAKE_STREAM", "missions.intake")
STATE_STREAM = os.getenv("STATE_STREAM", "missions.state")
INTAKE_TOPIC = os.getenv("INTAKE_TOPIC", "intake.feature_contract.created")
MAX_STREAM_LEN = int(os.getenv("MAX_STREAM_LEN", "20000"))
CORS_ALLOW_ORIGINS = os.getenv("CORS_ALLOW_ORIGINS", "http://localhost:3100")
INTERNAL_SERVICE_API_KEY = os.getenv("INTERNAL_SERVICE_API_KEY", "")
# Gateway-side API key registry used to authorize callers in api_key mode.
# Mirrors the orchestrator's role model so the gateway never elevates anonymous
# callers with its own privileged INTERNAL_SERVICE_API_KEY.
#   ORCHESTRATOR_ADMIN_API_KEY    -> {admin, mutate, internal, read}
#   ORCHESTRATOR_READONLY_API_KEY -> {read}
#   ORCHESTRATOR_API_KEYS         -> "key=role1,role2;otherkey=role3"
ORCHESTRATOR_ADMIN_API_KEY = os.getenv("ORCHESTRATOR_ADMIN_API_KEY", "").strip()
ORCHESTRATOR_READONLY_API_KEY = os.getenv("ORCHESTRATOR_READONLY_API_KEY", "").strip()
ORCHESTRATOR_API_KEYS = os.getenv("ORCHESTRATOR_API_KEYS", "")
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()
# Defaults to "block" (not "log"): OWASP LLM01 prompt-injection attempts
# should be rejected out of the box, not merely recorded while the mission
# proceeds. Operators can opt back into observability-only mode by setting
# PROMPT_GUARD_MODE=log explicitly.
PROMPT_GUARD_MODE = os.getenv("PROMPT_GUARD_MODE", "block").strip().lower()
PROMPT_GUARD_BLOCK_LEVEL = os.getenv("PROMPT_GUARD_BLOCK_LEVEL", "high").strip().lower()
PII_GUARD_MODE = os.getenv("PII_GUARD_MODE", "log").strip().lower()
TENANT_ISOLATION_ENABLED = (
    os.getenv("TENANT_ISOLATION_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
)
LOCAL_ONLY_LLM_ENFORCED = (
    os.getenv("LOCAL_ONLY_LLM_ENFORCED", "false").strip().lower() in {"1", "true", "yes", "on"}
)
REDIS_RECOVERY_PROBE_SECONDS = max(
    1.0, float(os.getenv("GATEWAY_REDIS_RECOVERY_PROBE_SECONDS", "10.0"))
)
AUTH_MODE = os.getenv("AUTH_MODE", "api_key").strip().lower()
ALLOWED_AUTH_MODES = {"api_key", "hybrid", "oidc"}
OIDC_ISSUER_URL = os.getenv("OIDC_ISSUER_URL", "").strip()
OIDC_AUDIENCE = os.getenv("OIDC_AUDIENCE", "").strip()
OIDC_JWKS_URL = os.getenv("OIDC_JWKS_URL", "").strip()
OIDC_SHARED_SECRET = os.getenv("OIDC_SHARED_SECRET", "").strip()
OIDC_REQUIRED_ROLE = os.getenv("OIDC_REQUIRED_ROLE", "mutate").strip().lower() or "mutate"
OIDC_OPERATOR_ROLE = os.getenv("OIDC_OPERATOR_ROLE", "observe").strip().lower() or "observe"
OIDC_ENFORCE_OPERATOR_ROUTES = (
    os.getenv("OIDC_ENFORCE_OPERATOR_ROUTES", "true").strip().lower()
    in {"1", "true", "yes", "on"}
)
# DANGER: when true, ALL operator-route authorization is disabled. Defaults to "false";
# set true only for local dev debugging. A startup warning is logged if enabled in production.
GATEWAY_ADMIN_BYPASS: bool = (
    os.getenv("GATEWAY_ADMIN_BYPASS", "false").strip().lower() in {"1", "true", "yes", "on"}
)
OIDC_ROLE_CLAIMS = tuple(
    claim.strip()
    for claim in os.getenv("OIDC_ROLE_CLAIMS", "roles,role,permissions").split(",")
    if claim.strip()
)
OIDC_SCOPE_CLAIMS = tuple(
    claim.strip()
    for claim in os.getenv("OIDC_SCOPE_CLAIMS", "scope,scp").split(",")
    if claim.strip()
)
OIDC_ALLOWED_ALGORITHMS = [
    algorithm.strip()
    for algorithm in os.getenv("OIDC_ALLOWED_ALGORITHMS", "RS256").split(",")
    if algorithm.strip()
] or ["RS256"]
OIDC_LEEWAY_SECONDS = max(0.0, float(os.getenv("OIDC_LEEWAY_SECONDS", "60")))
IDEMPOTENCY_TTL_SECONDS = int(os.getenv("IDEMPOTENCY_TTL_SECONDS", "86400"))
IDEMPOTENCY_PROCESSING_TTL_SECONDS = max(
    30,
    int(os.getenv("IDEMPOTENCY_PROCESSING_TTL_SECONDS", "120")),
)
IDEMPOTENCY_KEY_PREFIX = "idempotency:missions"
_SAFE_PATH_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _validate_path_identifier(value: str, label: str = "identifier") -> str:
    """Reject path traversal, slashes, or query/fragment characters in proxy path params."""
    candidate = str(value or "")
    if (
        not candidate
        or candidate.startswith(".")
        or ".." in candidate
        or not _SAFE_PATH_IDENTIFIER_RE.fullmatch(candidate)
    ):
        raise HTTPException(status_code=400, detail=f"Invalid {label}")
    return candidate


MISSION_CREATE_UPSTREAM_MAX_ATTEMPTS = max(
    1,
    int(os.getenv("MISSION_CREATE_UPSTREAM_MAX_ATTEMPTS", "4")),
)
MISSION_CREATE_UPSTREAM_RETRY_DELAY_SECONDS = max(
    0.0,
    float(os.getenv("MISSION_CREATE_UPSTREAM_RETRY_DELAY_SECONDS", "0.5")),
)
API_RATE_LIMIT_PER_MINUTE = int(os.getenv("API_RATE_LIMIT_PER_MINUTE", "120"))
# Safe (read-only) methods get their own, larger budget. Polling a dashboard is
# not abuse, and counting it against the same allowance as mission creation let
# a single open browser tab 429 every other client. Writes keep the tighter
# limit above -- this separates the buckets, it does not relax the write one.
API_READ_RATE_LIMIT_PER_MINUTE = int(
    os.getenv("API_READ_RATE_LIMIT_PER_MINUTE", str(max(600, API_RATE_LIMIT_PER_MINUTE * 5)))
)
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
RATE_LIMIT_KEY_PREFIX = "ratelimit:api-gateway"
_STRICT_ENVS = frozenset({"production", "prod", "staging"})
_RATE_LIMIT_HMAC_RAW = os.getenv("RATE_LIMIT_HMAC_KEY", "").strip()
if not _RATE_LIMIT_HMAC_RAW:
    if ENVIRONMENT in _STRICT_ENVS:
        raise RuntimeError(
            f"RATE_LIMIT_HMAC_KEY must be set explicitly in {ENVIRONMENT}. "
            "The previous default 'ratelimit-default' is a well-known pepper."
        )
    _RATE_LIMIT_HMAC_RAW = "ratelimit-default"
    logging.getLogger(__name__).warning(
        "RATE_LIMIT_HMAC_KEY is unset; using the well-known development default. "
        "Set an explicit key before any non-local deployment."
    )
elif ENVIRONMENT in _STRICT_ENVS and _RATE_LIMIT_HMAC_RAW == "ratelimit-default":
    raise RuntimeError(
        f"RATE_LIMIT_HMAC_KEY must not be the well-known 'ratelimit-default' in {ENVIRONMENT}."
    )
RATE_LIMIT_HMAC_KEY = _RATE_LIMIT_HMAC_RAW.encode()
# X-Forwarded-For is caller-supplied and unauthenticated. Only honor it for
# rate-limit bucketing when explicitly enabled by an operator who has a
# trusted reverse proxy stripping/overwriting the header before it reaches
# this service -- otherwise any anonymous caller can set a fresh random value
# per request and trivially bypass IP-based rate limiting.
GATEWAY_TRUST_PROXY_HEADERS = (
    os.getenv("GATEWAY_TRUST_PROXY_HEADERS", "false").strip().lower() in {"1", "true", "yes", "on"}
)
LIVE_STREAM_BLOCK_MS = int(os.getenv("LIVE_STREAM_BLOCK_MS", "5000"))
LIVE_STREAM_KEEPALIVE_SECONDS = float(os.getenv("LIVE_STREAM_KEEPALIVE_SECONDS", "15"))
LIVE_STREAM_COUNT = int(os.getenv("LIVE_STREAM_COUNT", "50"))
GATEWAY_MAX_SSE_CONNECTIONS = max(1, int(os.getenv("GATEWAY_MAX_SSE_CONNECTIONS", "50")))
CORS_ALLOW_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
CORS_ALLOW_HEADERS = [
    "Accept",
    "Authorization",
    "Content-Type",
    "Idempotency-Key",
    "X-API-Key",
]
CORS_EXPOSE_HEADERS = [
    "Retry-After",
    "X-RateLimit-Limit",
    "X-RateLimit-Remaining",
    "X-Trace-Id",
    "X-Next-Cursor",
    "X-Has-More",
    "Link",
    "API-Version",
    "X-API-Major-Version",
    "Deprecation",
    "Sunset",
    "X-Idempotency-Replayed",
    "X-Correlation-Id",
]
PAYLOAD_REF_PATTERN = re.compile(r"^registry://")
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-6.1-terra")
OPENAI_TIMEOUT_SECONDS = float(os.getenv("OPENAI_TIMEOUT_SECONDS", "20"))
OPENAI_REASONING_EFFORT = os.getenv("OPENAI_REASONING_EFFORT", "high").strip().lower()
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_BASE_URL = os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com/v1").rstrip("/")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-opus-5-5").strip()
ANTHROPIC_TIMEOUT_SECONDS = float(os.getenv("ANTHROPIC_TIMEOUT_SECONDS", "20"))
ANTHROPIC_VERSION = os.getenv("ANTHROPIC_VERSION", "2023-06-01").strip()
ANTHROPIC_THINKING_MODE = os.getenv("ANTHROPIC_THINKING_MODE", "enabled").strip().lower()
ANTHROPIC_THINKING_BUDGET_TOKENS = int(os.getenv("ANTHROPIC_THINKING_BUDGET_TOKENS", "8192"))
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_BASE_URL = os.getenv(
    "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta"
).rstrip("/")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-4-tiered").strip()
GEMINI_TIMEOUT_SECONDS = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "20"))
GEMINI_THINKING_BUDGET = int(os.getenv("GEMINI_THINKING_BUDGET", "-1"))
GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "high").strip().lower()
# Selectable models: current 12-model 4-tier catalog matching Mission Control.
# Superseded revisions (e.g. gemini-4-argon, gemini-3.x, gpt-5.6, claude-opus-4-8)
# are rejected for new selections; historical missions are unaffected.
ALLOWED_LLM_MODELS: dict[str, str] = {
    # Gemini 4 (4-tier)
    "gemini-4-carbon": "gemini",
    "gemini-4-neon": "gemini",
    "gemini-4-helium": "gemini",
    "gemini-4-hydrogen": "gemini",
    # OpenAI GPT-6 (4-tier)
    "gpt-6.3-astra": "openai",
    "gpt-6.2-sol": "openai",
    "gpt-6.1-terra": "openai",
    "gpt-6-luna": "openai",
    # Anthropic Claude 5 (4-tier)
    "claude-fable-5-2": "anthropic",
    "claude-opus-5-5": "anthropic",
    "claude-sonnet-5-5": "anthropic",
    "claude-haiku-5-5": "anthropic",
}

configure_logging("api-gateway")
if os.getenv("STRUCTURED_JSON_LOGS", "").strip().lower() in {"1", "true", "yes", "on"}:
    configure_structured_logging("api-gateway")
LOGGER = logging.getLogger(__name__)
VALID_AUTH_MODES = {"api_key", "hybrid", "oidc"}
if AUTH_MODE not in VALID_AUTH_MODES:
    raise RuntimeError(
        f"Invalid AUTH_MODE '{AUTH_MODE}'. "
        f"Valid values: {', '.join(sorted(VALID_AUTH_MODES))}. "
        "Set AUTH_MODE to a valid value before starting the service."
    )
LOGGER.info("api-gateway auth mode active: %s (environment=%s)", AUTH_MODE, ENVIRONMENT)
_OIDC_JWKS_CLIENT: Any | None = None

if Path("/app/schemas").exists() and Path("/app/protocol").exists():
    REPO_ROOT = Path("/app")
else:
    REPO_ROOT = Path(__file__).resolve().parents[3]
EVENT_SCHEMA_PATH = Path(
    os.getenv("EVENT_SCHEMA_PATH", str(REPO_ROOT / "schemas/event.envelope.schema.json"))
)
TOPICS_PATH = Path(os.getenv("TOPICS_PATH", str(REPO_ROOT / "protocol/topics.yaml")))
PM_AGENT_ID = "AGENT-01-PM"
CEO_AGENT_ID = "AGENT-02-CEO"
DEFAULT_POD_MANAGER_AGENT_ID = "AGENT-12-PODA-MGR"
ROUTING_VERSION = "v1.1"
LIFECYCLE_ENGINE_MISSION_FLOW_V2 = "mission_flow_v2"
LIFECYCLE_ENGINE_LANGGRAPH = "langgraph"
LIFECYCLE_ENGINE_LEGACY_V1 = "legacy_v1"
_POD_A_LANGUAGES = {"python", "javascript", "typescript", "ruby", "php"}
_POD_B_LANGUAGES = {"go", "rust", "c", "cpp", "zig"}
_POD_C_LANGUAGES = {"java", "csharp", "kotlin", "scala"}
_POD_D_LANGUAGES = {"matlab", "r", "julia", "mathematica", "haskell", "ocaml"}
POD_MANAGER_BY_LANGUAGE: dict[str, str] = {
    **{language: "AGENT-12-PODA-MGR" for language in _POD_A_LANGUAGES},
    **{language: "AGENT-18-PODB-MGR" for language in _POD_B_LANGUAGES},
    **{language: "AGENT-24-PODC-MGR" for language in _POD_C_LANGUAGES},
    **{language: "AGENT-30-PODD-MGR" for language in _POD_D_LANGUAGES},
}


async def _state_stream_sse_generator(
    redis_client: Any,
    *,
    mission_id: str | None,
    include_agent_events: bool,
    last_event_id: str | None,
    tenant_id: str | None = None,
    tenant_isolation_enabled: bool = False,
) -> AsyncIterator[str]:
    async for chunk in _state_stream_sse_generator_impl(
        redis_client,
        mission_id=mission_id,
        include_agent_events=include_agent_events,
        last_event_id=last_event_id,
        intake_stream=INTAKE_STREAM,
        state_stream=STATE_STREAM,
        live_stream_count=LIVE_STREAM_COUNT,
        live_stream_block_ms=LIVE_STREAM_BLOCK_MS,
        live_stream_keepalive_seconds=LIVE_STREAM_KEEPALIVE_SECONDS,
        live_stream_events=LIVE_STREAM_EVENTS,
        live_stream_errors=LIVE_STREAM_ERRORS,
        tenant_id=tenant_id,
        tenant_isolation_enabled=tenant_isolation_enabled,
    ):
        yield chunk


async def _persist_mission_upstream(
    mission_id: str,
    payload: MissionCreate,
    metadata: dict[str, Any],
    created_at: str,
    *,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Proxy the mission creation to the orchestrator persistence layer."""
    json_body = {
        "mission_id": mission_id,
        "prompt": payload.prompt,
        "requested_target_language": payload.requested_target_language,
        "mission_type": metadata.get("mission_type"),
        "depth_mode": metadata.get("depth_mode"),
        "output_mode": metadata.get("output_mode"),
        "data_classification": metadata.get("data_classification"),
        "attachments": [a.model_dump() for a in payload.attachments],
        "global_style_directives": payload.global_style_directives,
        "metadata": metadata,
        "project_id": metadata.get("project_id"),
        "created_at": created_at,
    }
    for attempt in range(1, MISSION_CREATE_UPSTREAM_MAX_ATTEMPTS + 1):
        try:
            return cast(
                dict[str, Any],
                await _call_proxy_post_with_identity(
                    sys.modules[__name__],
                    "/missions",
                    json_body=json_body,
                    extra_headers=extra_headers,
                ),
            )
        except HTTPException as exc:
            retryable = (
                exc.status_code in {502, 504}
                and str(exc.detail) in {"orchestrator unavailable", "orchestrator request timed out"}
                and attempt < MISSION_CREATE_UPSTREAM_MAX_ATTEMPTS
            )
            if not retryable:
                raise
            LOGGER.warning(
                "mission %s upstream persist unavailable on attempt %s/%s; retrying",
                mission_id,
                attempt,
                MISSION_CREATE_UPSTREAM_MAX_ATTEMPTS,
            )
            await asyncio.sleep(
                compute_backoff_with_jitter(
                    attempt - 1,
                    base=MISSION_CREATE_UPSTREAM_RETRY_DELAY_SECONDS,
                    cap=10.0,
                )
            )
    raise RuntimeError("unreachable mission upstream retry state")


@asynccontextmanager
async def lifespan(app: FastAPI):
    _validate_startup_auth_config()

    app.state.redis = None
    app.state.redis_ready = False
    app.state.http_client = _create_shared_http_client()
    app.state.fallback_rate_limiter = InMemorySlidingWindowLimiter()
    app.state.active_sse_connections = 0

    if redis is not None:
        app.state.redis = redis.from_url(
            REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=5.0,
            socket_timeout=5.0,
        )
        try:
            await app.state.redis.ping()
            app.state.redis_ready = True
        except (ConnectionError, TimeoutError, OSError, _RedisConnectionError) as exc:
            LOGGER.warning("redis startup ping failed, marking not ready: %s", exc)
            app.state.redis_ready = False

    yield

    if app.state.http_client is not None:
        http_aclose = getattr(app.state.http_client, "aclose", None)
        if callable(http_aclose):
            await http_aclose()
        app.state.http_client = None

    if app.state.redis is not None:
        aclose = getattr(app.state.redis, "aclose", None)
        if callable(aclose):
            await aclose()
        else:
            await app.state.redis.close()


app = FastAPI(
    title="HolyGrail API Gateway",
    version="2.9.0",
    lifespan=lifespan,
    description=(
        "Public ingress for theFactory (Holy Grail Refinery). Mission, operations, "
        "builder, and maintenance routes require an `X-API-Key` header; system "
        "health/metrics routes are public."
    ),
    openapi_tags=_OPENAPI_TAGS,
)
configure_tracing(app, service_name="api-gateway")
install_standard_error_handlers(app, component="api-gateway", logger=LOGGER)
install_mission_log_context_middleware(app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_configured_cors_origins(),
    allow_credentials=False,
    allow_methods=CORS_ALLOW_METHODS,
    allow_headers=CORS_ALLOW_HEADERS,
    expose_headers=CORS_EXPOSE_HEADERS,
)
install_idempotency_middleware(app)


def _custom_openapi() -> dict[str, Any]:
    return build_custom_openapi(app)


app.openapi = _custom_openapi  # type: ignore[method-assign]


def _request_correlation_id(request: Request) -> str:
    header = (
        request.headers.get("x-request-id")
        or request.headers.get("x-correlation-id")
        or ""
    ).strip()
    if header:
        return header[:128]
    return uuid.uuid4().hex


@app.middleware("http")
async def _request_metrics_and_audit(request: Request, call_next):
    """Combined metrics + structured audit log middleware.

    2026 best practice (OWASP API Security): log every request with
    method, path, status, duration, trace-id, and sanitised identity.
    No secrets or request bodies are logged.
    """
    started = time.perf_counter()
    method = request.method
    status_code = "500"
    trace_id = current_trace_id()
    try:
        response = await call_next(request)
        status_code = str(response.status_code)
        return response
    finally:
        elapsed_ms = (time.perf_counter() - started) * 1000
        route = request.scope.get("route")
        path = route.path if route is not None else request.url.path
        REQUEST_COUNTER.labels(method=method, path=path, status_code=status_code).inc()
        REQUEST_LATENCY.labels(method=method, path=path).observe(elapsed_ms / 1000)
        # Structured audit log — no secrets, no bodies; keyed HMAC pseudonymization for IP
        _client_ip = request.client.host if request.client else "unknown"
        _ip_hmac = hmac.digest(
            RATE_LIMIT_HMAC_KEY, _client_ip.encode("utf-8"), "sha256"
        ).hex()[:16]
        LOGGER.info(
            "audit",
            extra={
                "audit": True,
                "method": method,
                "path": path,
                "status": status_code,
                "duration_ms": round(elapsed_ms, 2),
                "trace_id": trace_id or "",
                "client_ip_hash": _ip_hmac,
            },
        )


@app.exception_handler(HTTPException)
async def _auth_failure_metrics_handler(request: Request, exc: HTTPException):
    """Record authentication/authorization failures, then delegate to the
    shared HTTPException renderer so RFC 9457 negotiation stays consistent."""
    if exc.status_code in (401, 403):
        try:
            AUTH_FAILURES_TOTAL.labels(
                reason=_classify_auth_failure_reason(exc.status_code, str(exc.detail)),
                route_prefix=_route_prefix(request.url.path),
            ).inc()
        except Exception:  # noqa: BLE001
            LOGGER.warning("failed to record auth failure metric", exc_info=True)
    return build_http_error_response(request, exc)


def _get_fallback_rate_limiter() -> InMemorySlidingWindowLimiter:
    limiter = getattr(app.state, "fallback_rate_limiter", None)
    if limiter is None:
        limiter = InMemorySlidingWindowLimiter()
        app.state.fallback_rate_limiter = limiter
    return cast(InMemorySlidingWindowLimiter, limiter)


def _apply_rate_limit_headers(
    response: Response,
    rate_limit_headers: dict[str, str],
    correlation_id: str,
) -> None:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "0"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = (
        "accelerometer=(), camera=(), geolocation=(), gyroscope=(), "
        "magnetometer=(), microphone=(), payment=(), usb=()"
    )
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Embedder-Policy"] = "require-corp"
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Correlation-Id"] = correlation_id
    if ENVIRONMENT != "development":
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains; preload"
        )
    trace_id = current_trace_id()
    if trace_id:
        response.headers["X-Trace-Id"] = trace_id
    for key, value in rate_limit_headers.items():
        response.headers[key] = value


def _rate_limit_exceeded_response(
    *,
    retry_after: int,
    active_limit: int,
    correlation_id: str,
    source: str | None = None,
) -> JSONResponse:
    headers = {
        "Retry-After": str(retry_after),
        "X-RateLimit-Limit": str(active_limit),
        "X-RateLimit-Remaining": "0",
        "X-Correlation-Id": correlation_id,
    }
    if source:
        headers["X-RateLimit-Source"] = source
    return JSONResponse(
        status_code=429,
        content={"detail": "rate limit exceeded"},
        headers=headers,
    )


async def _maybe_recover_redis_ready(redis_client: Any) -> bool:
    if redis_client is None:
        return False
    if bool(getattr(app.state, "redis_ready", False)):
        return True
    now = time.monotonic()
    last_probe = float(getattr(app.state, "redis_last_probe", 0.0))
    if (now - last_probe) < REDIS_RECOVERY_PROBE_SECONDS:
        return False
    app.state.redis_last_probe = now
    try:
        if bool(await redis_client.ping()):
            app.state.redis_ready = True
            return True
    except Exception:  # noqa: BLE001
        app.state.redis_ready = False
    return False


async def _enforce_rate_limit(
    request: Request,
    *,
    is_safe: bool,
    active_limit: int,
    correlation_id: str,
) -> tuple[JSONResponse | None, dict[str, str]]:
    identifier = _client_identifier(request)
    bucket = "read" if is_safe else "write"
    redis_client = getattr(app.state, "redis", None)
    redis_ready = await _maybe_recover_redis_ready(redis_client)
    if redis_client is not None and redis_ready:
        try:
            limited, retry_after, remaining = await _check_rate_limit(
                redis_client,
                identifier,
                limit=active_limit,
                bucket=bucket,
            )
            if limited:
                return (
                    _rate_limit_exceeded_response(
                        retry_after=retry_after,
                        active_limit=active_limit,
                        correlation_id=correlation_id,
                    ),
                    {},
                )
            return None, {
                "X-RateLimit-Limit": str(active_limit),
                "X-RateLimit-Remaining": str(remaining),
            }
        except (ConnectionError, TimeoutError, OSError, _RedisConnectionError) as exc:
            app.state.redis_ready = False
            app.state.redis_last_probe = time.monotonic()
            LOGGER.warning(
                "rate limiter redis unavailable for %s: %s — using in-memory fallback",
                request.url.path,
                exc,
            )

    RATE_LIMITER_FALLBACK_TOTAL.labels(bucket=bucket).inc()
    limited, retry_after, remaining = _get_fallback_rate_limiter().check(
        identifier,
        limit=active_limit,
        window_seconds=RATE_LIMIT_WINDOW_SECONDS,
        bucket=bucket,
    )
    if limited:
        return (
            _rate_limit_exceeded_response(
                retry_after=retry_after,
                active_limit=active_limit,
                correlation_id=correlation_id,
                source="memory-fallback",
            ),
            {},
        )
    return None, {
        "X-RateLimit-Limit": str(active_limit),
        "X-RateLimit-Remaining": str(remaining),
        "X-RateLimit-Source": "memory-fallback",
    }


@app.middleware("http")
async def _security_and_rate_limit(request: Request, call_next):
    response: Response
    rate_limit_headers: dict[str, str] = {}
    path = request.url.path
    correlation_id = _request_correlation_id(request)
    request.state.correlation_id = correlation_id
    is_probe = path in {"/livez", "/health", "/readyz", "/metrics"}
    is_stream = path == "/v1/stream/state"

    if not is_probe and not GATEWAY_ADMIN_BYPASS and AUTH_MODE in {"hybrid", "oidc"}:
        auth_header = request.headers.get("authorization")
        if auth_header:
            redis_client = getattr(app.state, "redis", None)
            try:
                await _ensure_bearer_not_revoked_async(auth_header, redis_client=redis_client)
            except HTTPException as exc:
                err_resp = await _auth_failure_metrics_handler(request, exc)
                _apply_rate_limit_headers(err_resp, {}, correlation_id)
                apply_api_version_headers(path, err_resp)
                return err_resp

    is_safe = request.method.upper() in _SAFE_METHODS
    active_limit = API_READ_RATE_LIMIT_PER_MINUTE if is_safe else API_RATE_LIMIT_PER_MINUTE
    if active_limit > 0 and not is_probe and not is_stream:
        limited_resp, rate_limit_headers = await _enforce_rate_limit(
            request,
            is_safe=is_safe,
            active_limit=active_limit,
            correlation_id=correlation_id,
        )
        if limited_resp is not None:
            _apply_rate_limit_headers(limited_resp, {}, correlation_id)
            apply_api_version_headers(path, limited_resp)
            return limited_resp

    pending_headers: dict[str, str] = {}
    req_token = _ACTIVE_PUBLIC_REQUEST.set(request)
    hdr_token = _PENDING_PAGINATION_HEADERS.set(pending_headers)
    try:
        response = await call_next(request)
    finally:
        _ACTIVE_PUBLIC_REQUEST.reset(req_token)
        _PENDING_PAGINATION_HEADERS.reset(hdr_token)
    for key, value in pending_headers.items():
        response.headers[key] = value
    _apply_rate_limit_headers(response, rate_limit_headers, correlation_id)
    apply_api_version_headers(path, response)
    return response


_URL_CREDENTIAL_RE = re.compile(r"(?P<prefix>[a-zA-Z][a-zA-Z0-9+.\-]*://[^:@/]*):[^@/]*@")


def _redact_url_credentials(url: str) -> str:
    """Mask any password embedded in a URL's userinfo so health/diagnostic
    output never leaks secrets (e.g. the Redis connection password)."""
    if not url:
        return url
    return _URL_CREDENTIAL_RE.sub(r"\g<prefix>:***@", url)


def _health_payload(dependency_status: dict[str, bool]) -> dict[str, Any]:
    return {
        "ok": True,
        "service": "api-gateway",
        "orchestrator_url": ORCHESTRATOR_URL,
        "orchestrator_healthy": dependency_status["orchestrator_healthy"],
        "redis_url": _redact_url_credentials(REDIS_URL),
        "redis_healthy": dependency_status["redis_healthy"],
        "intake_stream": INTAKE_STREAM,
        "state_stream": STATE_STREAM,
        "intake_topic": INTAKE_TOPIC,
        "auth_mode": AUTH_MODE,
        "oidc_role_required": OIDC_REQUIRED_ROLE if AUTH_MODE != "api_key" else None,
        "oidc_operator_role_required": (
            OIDC_OPERATOR_ROLE if AUTH_MODE != "api_key" and OIDC_ENFORCE_OPERATOR_ROUTES else None
        ),
        "oidc_enforce_operator_routes": OIDC_ENFORCE_OPERATOR_ROUTES,
    }


async def _resolve_dependency_status() -> dict[str, bool]:
    return await _dependency_status()


def _resolve_health_payload(dependency_status: dict[str, bool]) -> dict[str, Any]:
    return _health_payload(dependency_status)


app.include_router(
    build_system_router(
        dependency_status_fn=_resolve_dependency_status,
        health_payload_fn=_resolve_health_payload,
    )
)
app.include_router(build_mission_mutations_router())
app.include_router(build_missions_router())
app.include_router(build_operations_router())
app.include_router(build_builder_router())
app.include_router(build_admin_router())
