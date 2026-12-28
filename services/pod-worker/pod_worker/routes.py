"""Health, readiness, and Prometheus metrics routes for Pod Workers."""

from __future__ import annotations

import logging
import sys
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

LOGGER = logging.getLogger("pod_worker.routes")


def _worker_main() -> Any:
    module = sys.modules.get("pod_worker.main")
    if module is not None:
        return module
    from pod_worker import main as worker_main

    return worker_main


async def livez() -> dict[str, Any]:
    """Lightweight non-blocking liveness probe."""
    worker_main = _worker_main()
    return {"alive": True, "service": "pod-worker", "pod_name": worker_main.POD_NAME}


async def health() -> dict[str, Any]:
    """Return liveness status, stream metadata, and auth/processing counters."""
    worker_main = _worker_main()
    ready = False
    redis_client = getattr(worker_main.app.state, "redis", None)
    if redis_client is not None:
        try:
            ready = bool(await redis_client.ping())
        except Exception:
            ready = False
    consumer_task = getattr(worker_main.app.state, "consumer_task", None)
    consumer_started = bool(getattr(worker_main.app.state, "consumer_started", False))
    consumer_running = consumer_task is not None and not consumer_task.done()
    return {
        "ok": ready and (consumer_running or not consumer_started),
        "service": "pod-worker",
        "consumer_running": consumer_running,
        "pod_name": worker_main.POD_NAME,
        "supported_languages": sorted(worker_main.SUPPORTED_LANGUAGES),
        "state_stream": worker_main.STATE_STREAM,
        "group": worker_main.CONSUMER_GROUP,
        "consumer": worker_main.CONSUMER_NAME,
        "worker_agent_id": worker_main._effective_worker_agent_id(),
        "agent_binding": list(worker_main.AGENT_BINDINGS),
        "agent_service_key_mode": worker_main.AGENT_SERVICE_KEY_MODE,
        "configured_agent_service_keys": len(worker_main._configured_agent_service_key_map()),
        "processed": worker_main.app.state.processed,
        "errors": worker_main.app.state.errors,
        "internal_auth_failures": worker_main.INTERNAL_AUTH_FAILURES,
        "last_internal_auth_status": worker_main.LAST_INTERNAL_AUTH_STATUS,
    }


async def readyz() -> dict[str, Any]:
    """Verify Redis connectivity and return readiness status."""
    worker_main = _worker_main()
    redis_client = getattr(worker_main.app.state, "redis", None)
    if redis_client is None:
        raise HTTPException(status_code=503, detail="redis unavailable")
    try:
        ready = bool(await redis_client.ping())
    except Exception as exc:
        LOGGER.warning("pod-worker readyz redis ping failed: %s", exc)
        raise HTTPException(status_code=503, detail="redis unavailable") from exc
    if not ready:
        raise HTTPException(status_code=503, detail="redis unavailable")
    consumer_task = getattr(worker_main.app.state, "consumer_task", None)
    consumer_started = bool(getattr(worker_main.app.state, "consumer_started", False))
    consumer_running = consumer_task is not None and not consumer_task.done()
    if consumer_started and not consumer_running:
        raise HTTPException(status_code=503, detail="consumer not running")
    return {"ready": True, "service": "pod-worker", "pod_name": worker_main.POD_NAME}


async def metrics() -> Response:
    """Expose Prometheus metrics in text exposition format."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


def build_pod_worker_router() -> APIRouter:
    """Create the Pod Worker APIRouter bound directly to named endpoint handlers."""
    router = APIRouter()
    router.add_api_route("/livez", livez, methods=["GET"])
    router.add_api_route("/health", health, methods=["GET"])
    router.add_api_route("/readyz", readyz, methods=["GET"])
    router.add_api_route("/metrics", metrics, methods=["GET"])
    return router
