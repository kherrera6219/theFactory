"""Declarative multi-container Compose execution handler for ``sandbox-runner``.

Validates every service image, mount path, runtime, and seccomp policy inside
the ``sandbox-runner`` privilege boundary before generating and executing a
hardened temporary ``docker compose`` manifest under the runner semaphore.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field

from shared_runtime.tracing import start_linked_span

from .sandbox_compose import (
    MAX_COMPOSE_SERVICES,
    ComposeServiceSpec,
    SandboxComposeSpec,
    run_compose_spec_in_sandbox,
)
from .sandbox_exec import (
    SandboxResult,
    clamp_memory_mb,
    clamp_timeout,
    validate_sandbox_base_image,
)

LOGGER = logging.getLogger(__name__)


class RunnerComposeServicePayload(BaseModel):
    """Single hardened service entry in a remote Compose execution request."""

    name: str = Field(min_length=1, max_length=32)
    base_image: str = Field(min_length=1, max_length=256)
    command: str = Field(min_length=1, max_length=8000)
    subpath: str = Field(default="", max_length=240)
    deps_dir: str | None = Field(default=None, max_length=1024)
    memory_mb: int = 256
    env_vars: dict[str, str] = Field(default_factory=dict)


class SandboxComposeExecuteRequest(BaseModel):
    """Payload accepted by ``POST /internal/sandbox/execute-compose``."""

    workspace_dir: str = Field(min_length=1, max_length=1024)
    services: list[RunnerComposeServicePayload] = Field(
        min_length=1, max_length=MAX_COMPOSE_SERVICES
    )
    runner_service: str = Field(min_length=1, max_length=32)
    timeout_seconds: int = 45
    memory_mb: int = 256
    docker_bin: str = Field(default="docker", max_length=128)
    runtime: str | None = Field(default=None, max_length=64)


def _validate_and_build_compose_spec(
    payload: SandboxComposeExecuteRequest,
    *,
    validate_runner_paths_fn: Any,
    docker_bin: str,
    timeout: int,
    memory: int,
) -> tuple[SandboxComposeSpec, list[str]]:
    validate_runner_paths_fn(payload.workspace_dir, None)
    specs: list[ComposeServiceSpec] = []
    images: list[str] = []
    for svc in payload.services:
        safe_image = validate_sandbox_base_image(svc.base_image)
        validate_runner_paths_fn(payload.workspace_dir, svc.deps_dir)
        images.append(safe_image)
        specs.append(
            ComposeServiceSpec(
                name=svc.name,
                base_image=safe_image,
                command=svc.command,
                subpath=svc.subpath,
                deps_dir=svc.deps_dir,
                memory_mb=clamp_memory_mb(svc.memory_mb),
                env_vars=dict(svc.env_vars or {}),
            )
        )
    spec = SandboxComposeSpec(
        workspace_dir=payload.workspace_dir,
        services=tuple(specs),
        runner_service=payload.runner_service,
        timeout_seconds=timeout,
        memory_mb=memory,
        docker_bin=docker_bin,
    )
    return spec, images


async def handle_sandbox_compose_execute(
    payload: SandboxComposeExecuteRequest,
    *,
    runner_mod: Any,
    authorization: str | None,
    traceparent: str | None,
    tracestate: str | None,
) -> dict[str, Any]:
    """Authorize, validate, semaphore-gate, and execute a multi-container Compose spec."""
    runner_mod._authorize(authorization)
    timeout = clamp_timeout(payload.timeout_seconds)
    memory = clamp_memory_mb(payload.memory_mb)
    docker_bin = payload.docker_bin.strip() or "docker"
    if any(ch in docker_bin for ch in ("/", "\\", " ", "\t")):
        docker_bin = "docker"

    try:
        spec, images = _validate_and_build_compose_spec(
            payload,
            validate_runner_paths_fn=runner_mod._validate_runner_paths,
            docker_bin=docker_bin,
            timeout=timeout,
            memory=memory,
        )
        effective_runtime, seccomp_profile = runner_mod._resolve_runner_hardening(
            payload.runtime
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    sem = runner_mod._get_execution_semaphore()
    acquire_timeout = runner_mod._semaphore_acquire_timeout_seconds()
    try:
        await asyncio.wait_for(sem.acquire(), timeout=acquire_timeout)
    except TimeoutError as exc:
        runner_mod.SANDBOX_CONCURRENCY_REJECTIONS_TOTAL.inc()
        raise HTTPException(
            status_code=503,
            detail="sandbox runner concurrency limit reached; retry shortly",
            headers={"Retry-After": "5"},
        ) from exc

    trace_carrier: dict[str, str] = {}
    if traceparent:
        trace_carrier["traceparent"] = traceparent
    if tracestate:
        trace_carrier["tracestate"] = tracestate

    started = time.perf_counter()
    runner_mod.SANDBOX_INFLIGHT_RUNS.inc()
    try:
        with start_linked_span(
            "sandbox.execute_compose",
            carrier=trace_carrier,
            attributes={"sandbox.service_count": len(spec.services)},
        ):
            result: SandboxResult = await run_compose_spec_in_sandbox(
                spec,
                seccomp_profile=seccomp_profile or "",
                runtime=effective_runtime,
            )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        runner_mod.SANDBOX_INFLIGHT_RUNS.dec()
        sem.release()

    runner_mod.SANDBOX_RUN_DURATION_SECONDS.observe(time.perf_counter() - started)
    outcome = (
        "timeout"
        if result.timed_out
        else ("infra_error" if result.infrastructure_error else ("ok" if result.succeeded else "fail"))
    )
    runner_mod.SANDBOX_RUNS_TOTAL.labels(outcome=outcome).inc()
    for img in images:
        runner_mod.record_warm_image(img)
    return dict(runner_mod.result_to_payload(result))
