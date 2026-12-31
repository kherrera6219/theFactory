"""HTTP auth, workspace-path sanitization, and standalone FastAPI helpers for provisioning."""

from __future__ import annotations

import hmac
import logging
import os
import re
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

from shared_runtime.http_errors import install_standard_error_handlers
from shared_runtime.logging_config import configure_logging
from shared_runtime.structured_logging import configure_structured_logging
from shared_runtime.tracing import TRUTHY_VALUES, configure_tracing, start_linked_span

from .dependency_provisioner_unpack import _safe_cache_key

configure_logging("dependency-provisioner")
if os.getenv("STRUCTURED_JSON_LOGS", "").strip().lower() in {"1", "true", "yes", "on"}:
    configure_structured_logging("dependency-provisioner")
LOGGER = logging.getLogger(__name__)


def _get_metric(name: str) -> Any:
    return REGISTRY._names_to_collectors.get(name)


PROVISIONER_REQUESTS_TOTAL = _get_metric("dependency_provisioner_requests_total") or Counter(
    "dependency_provisioner_requests_total",
    "Total dependency provisioning requests",
    ("language", "status"),
)
PROVISIONER_DURATION_SECONDS = _get_metric(
    "dependency_provisioner_request_duration_seconds"
) or Histogram(
    "dependency_provisioner_request_duration_seconds",
    "Dependency provisioning request duration in seconds",
    ("language",),
)


class ProvisionRequest(BaseModel):
    workspace_dir: str = Field(min_length=1, max_length=1024)
    mission_id: str = Field(min_length=1, max_length=128)
    workspace_id: str = Field(default="", max_length=128)
    language: str = Field(default="", max_length=64)
    data_classification: str = Field(default="TIER_1_INTERNAL", max_length=64)
    declared_dependencies: list[str] = Field(default_factory=list)
    execute_fetch: bool = False


_STRICT_ENVIRONMENTS = frozenset({"production", "prod", "staging"})


def _is_strict_environment(settings: Any = None) -> bool:
    env = str(
        getattr(settings, "environment", "") or os.getenv("ENVIRONMENT", "development")
    ).strip().lower()
    return env in _STRICT_ENVIRONMENTS


def _expected_service_key(settings: Any = None) -> str:
    dedicated = str(
        getattr(settings, "dependency_provisioner_api_key", "")
        or os.getenv("DEPENDENCY_PROVISIONER_API_KEY", "")
    ).strip()
    key = (
        dedicated
        if _is_strict_environment(settings)
        else (dedicated or os.getenv("INTERNAL_SERVICE_API_KEY", "").strip())
    )
    if not key or key.lower().startswith("change_me"):
        return ""
    return key


def _authorize(authorization: str | None) -> None:
    expected = _expected_service_key()
    if not expected:
        LOGGER.warning(
            "dependency provisioner rejecting request with 503: "
            "DEPENDENCY_PROVISIONER_API_KEY is not configured"
        )
        raise HTTPException(status_code=503, detail="dependency provisioner key is not configured")
    provided = (authorization or "").strip()
    if provided.lower().startswith("bearer "):
        provided = provided[7:].strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="unauthorized")


def _sanitize_provision_workspace_dir(raw_dir: str) -> Path:
    base_tmp = os.path.realpath(tempfile.gettempdir())
    configured_root = os.getenv("WORKSPACE_ROOT", "").strip()
    base_ws = os.path.realpath(configured_root) if configured_root else base_tmp
    candidate = os.path.realpath(str(raw_dir))
    cand_norm = os.path.normcase(candidate)
    for root_real in (base_ws, base_tmp):
        root_norm = os.path.normcase(root_real)
        try:
            common = os.path.commonpath([root_norm, cand_norm])
        except ValueError:
            continue
        if common == root_norm and cand_norm != root_norm:
            return Path(candidate)
    raise HTTPException(
        status_code=403,
        detail="workspace_dir must reside under WORKSPACE_ROOT or tempdir",
    )


def _provisioner_url(settings: Any = None) -> str:
    raw = str(
        getattr(settings, "dependency_provisioner_url", "")
        or os.getenv("DEPENDENCY_PROVISIONER_URL", "")
    ).strip()
    return raw.rstrip("/") if raw.startswith(("http://", "https://")) else ""


_SAFE_LANG_MAP: dict[str, str] = {
    "python": "python",
    "javascript": "javascript",
    "typescript": "typescript",
    "java": "java",
    "kotlin": "kotlin",
    "scala": "scala",
    "csharp": "csharp",
    "go": "go",
    "rust": "rust",
    "php": "php",
    "ruby": "ruby",
}


def _provisioner_tracing_enabled() -> bool:
    """Default tracing off for the isolated provisioner-net service unless opted in."""
    return os.getenv("OTEL_TRACING_ENABLED", "false").strip().lower() in TRUTHY_VALUES


def build_provisioner_app(
    provision_fn: Callable[..., dict[str, Any]],
) -> tuple[FastAPI, Callable[..., Any], Callable[..., Any]]:
    """Build the standalone FastAPI microservice app delegating to *provision_fn*."""
    app = FastAPI(title="HGR dependency provisioner", docs_url=None, redoc_url=None)
    install_standard_error_handlers(app, component="dependency-provisioner", logger=LOGGER)
    configure_tracing(
        app,
        service_name="dependency-provisioner",
        instrument_httpx=False,
        enabled=_provisioner_tracing_enabled(),
    )

    @app.get("/livez")
    async def livez() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/metrics")
    async def metrics() -> Response:
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post("/internal/provision")
    async def provision_endpoint(
        payload: ProvisionRequest,
        authorization: str | None = Header(default=None),
        traceparent: str | None = Header(default=None),
        tracestate: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _authorize(authorization)
        safe_ws_dir = _sanitize_provision_workspace_dir(payload.workspace_dir)
        safe_deps = [
            cleaned
            for item in payload.declared_dependencies
            if (cleaned := re.sub(r"[^A-Za-z0-9._/:=@+,~-]", "", str(item).strip()))
        ]
        safe_lang = _SAFE_LANG_MAP.get(str(payload.language or "").strip().lower())
        lang_label = safe_lang or "unknown"
        carrier: dict[str, str] = {}
        if traceparent:
            carrier["traceparent"] = traceparent
        if tracestate:
            carrier["tracestate"] = tracestate
        started = time.perf_counter()
        status_label = "error"
        try:
            with start_linked_span(
                "dependency_provisioner.provision",
                carrier=carrier,
                attributes={"provisioner.language": lang_label},
            ):
                result = provision_fn(
                    safe_ws_dir,
                    mission_id=_safe_cache_key(payload.mission_id),
                    workspace_id=(
                        _safe_cache_key(payload.workspace_id) if payload.workspace_id else ""
                    ),
                    language=safe_lang,
                    data_classification=payload.data_classification,
                    declared_dependencies=safe_deps,
                    execute_fetch=bool(payload.execute_fetch),
                )
            status_label = "ok"
            return result
        except FileNotFoundError as exc:
            status_label = "not_found"
            LOGGER.warning("workspace directory not found during provisioning: %s", exc)
            raise HTTPException(status_code=404, detail="Workspace directory not found") from exc
        finally:
            PROVISIONER_REQUESTS_TOTAL.labels(language=lang_label, status=status_label).inc()
            PROVISIONER_DURATION_SECONDS.labels(language=lang_label).observe(
                time.perf_counter() - started
            )

    return app, livez, provision_endpoint
