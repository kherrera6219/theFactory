"""Privileged sandbox executor — the only process that should mount docker.sock.

Condensed topology still runs RQCA *verdicts* in the orchestrator. This
service only executes ``docker run`` with :data:`SANDBOX_SECURITY_FLAGS`.
The orchestrator calls it when ``SANDBOX_EXECUTOR_URL`` is set so the
mission orchestrator no longer needs host-root socket access.

AGENT-41-RQCA remains the named verdict owner. In condensed deploy this
runner is the privilege boundary; the dedicated overlay may point the
same URL at ``agent-41-rqca`` once that worker serves this API.
"""

from __future__ import annotations

import hmac
import logging
import os
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from shared_runtime.http_errors import install_standard_error_handlers

from .sandbox_exec import (
    SandboxResult,
    clamp_memory_mb,
    clamp_timeout,
    configured_sandbox_runtime,
    configured_seccomp_profile,
    run_in_sandbox_local,
    validate_sandbox_runtime,
)

LOGGER = logging.getLogger(__name__)

app = FastAPI(title="HGR sandbox runner", docs_url=None, redoc_url=None)
install_standard_error_handlers(app, component="sandbox-runner", logger=LOGGER)


class SandboxExecuteRequest(BaseModel):
    workspace_dir: str = Field(min_length=1, max_length=1024)
    base_image: str = Field(min_length=1, max_length=256)
    command: str = Field(min_length=1, max_length=8000)
    timeout_seconds: int = 30
    memory_mb: int = 256
    docker_bin: str = Field(default="docker", max_length=128)
    deps_dir: str | None = Field(default=None, max_length=1024)
    env_vars: dict[str, str] = Field(default_factory=dict)
    runtime: str | None = Field(default=None, max_length=64)


def _resolve_runner_hardening(requested_runtime: str | None = None) -> tuple[str, str | None]:
    """Validate and resolve the runner's runtime and seccomp hardening policy.

    A caller may opt into an allowlisted runtime when the runner does not pin
    ``SANDBOX_RUNTIME``, but may never downgrade or override a runner-pinned
    runtime or disable the runner's seccomp profile.
    """
    server_runtime = configured_sandbox_runtime()
    seccomp_profile = configured_seccomp_profile()
    if requested_runtime is None:
        return server_runtime, seccomp_profile
    validated_req = validate_sandbox_runtime(requested_runtime)
    if server_runtime and validated_req and validated_req != server_runtime:
        raise ValueError(
            f"Requested runtime {validated_req!r} conflicts with runner "
            f"SANDBOX_RUNTIME={server_runtime!r}"
        )
    return server_runtime or validated_req, seccomp_profile


def _expected_key() -> str:
    key = os.getenv("INTERNAL_SERVICE_API_KEY", "").strip()
    if not key or key.lower().startswith("change_me"):
        return ""
    return key


def _authorize(authorization: str | None) -> None:
    expected = _expected_key()
    if not expected:
        raise HTTPException(status_code=503, detail="sandbox runner key is not configured")
    provided = (authorization or "").strip()
    if provided.lower().startswith("bearer "):
        provided = provided[7:].strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="unauthorized")


_WARM_POOL_IMAGES: set[str] = set()


def record_warm_image(image: str) -> None:
    _WARM_POOL_IMAGES.add(image)


def get_warm_pool_status() -> dict[str, Any]:
    """Report locally verified sandbox image tags cached by the runner.

    This reflects the in-process image-tag cache (`_PRESENT_IMAGES` /
    seen tags); every sandbox call still launches an ephemeral
    ``docker run --rm`` container rather than reusing a live container.
    """
    return {
        "ok": True,
        "mode": "image_tag_cache",
        "pool_size": len(_WARM_POOL_IMAGES),
        "warm_images": sorted(_WARM_POOL_IMAGES),
    }


def result_to_payload(result: SandboxResult) -> dict[str, Any]:
    return {
        "exit_code": result.exit_code,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "timed_out": result.timed_out,
        "timeout_seconds": result.timeout_seconds,
        "memory_limit_mb": result.memory_limit_mb,
        "base_image": result.base_image,
        "infrastructure_error": result.infrastructure_error,
        "duration_ms": result.duration_ms,
        "warm_pool_hit": result.warm_pool_hit,
    }


@app.get("/livez")
async def livez() -> dict[str, bool]:
    return {"ok": True}


@app.get("/internal/sandbox/health")
async def sandbox_health(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    _authorize(authorization)
    try:
        runtime, seccomp_profile = _resolve_runner_hardening()
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        "ok": True,
        "runner": "sandbox-runner",
        "runtime": runtime or "default",
        "seccomp_enabled": seccomp_profile is not None,
    }


@app.get("/internal/sandbox/warm-pool")
async def sandbox_warm_pool(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    _authorize(authorization)
    return get_warm_pool_status()


@app.post("/internal/sandbox/execute")
async def sandbox_execute(
    payload: SandboxExecuteRequest,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _authorize(authorization)
    try:
        effective_runtime, seccomp_profile = _resolve_runner_hardening(payload.runtime)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    timeout = clamp_timeout(payload.timeout_seconds)
    memory = clamp_memory_mb(payload.memory_mb)
    docker_bin = payload.docker_bin.strip() or "docker"
    if any(ch in docker_bin for ch in ("/", "\\", " ", "\t")):
        # Refuse path-like or spaced binaries; runner uses the image default.
        docker_bin = "docker"
    LOGGER.info(
        "sandbox-runner execute image=%s timeout=%s memory=%s runtime=%s seccomp=%s",
        payload.base_image,
        timeout,
        memory,
        effective_runtime or "default",
        seccomp_profile is not None,
    )
    result = await run_in_sandbox_local(
        docker_bin=docker_bin,
        workspace_dir=payload.workspace_dir,
        base_image=payload.base_image,
        command=payload.command,
        timeout_seconds=timeout,
        memory_mb=memory,
        deps_dir=payload.deps_dir,
        env_vars=payload.env_vars or None,
        runtime=effective_runtime,
        seccomp_profile=seccomp_profile or "",
    )
    record_warm_image(payload.base_image)
    return result_to_payload(result)
