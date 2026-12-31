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

import asyncio
import hmac
import logging
import os
import posixpath
import threading
import time
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, Field

from shared_runtime.http_errors import install_standard_error_handlers
from shared_runtime.logging_config import configure_logging
from shared_runtime.structured_logging import configure_structured_logging
from shared_runtime.tracing import configure_tracing, start_linked_span

from .sandbox_exec import (
    _FORBIDDEN_HOST_MOUNT_PREFIXES,
    SandboxResult,
    _docker_quiet,
    _normalize_and_contain,
    clamp_memory_mb,
    clamp_timeout,
    configured_sandbox_runtime,
    configured_seccomp_profile,
    run_in_sandbox_local,
    validate_docker_bin,
    validate_sandbox_base_image,
    validate_sandbox_runtime,
)
from .sandbox_runner_compose import (
    SandboxComposeExecuteRequest,
    handle_sandbox_compose_execute,
)

configure_logging("sandbox-runner")
if os.getenv("STRUCTURED_JSON_LOGS", "").strip().lower() in {"1", "true", "yes", "on"}:
    configure_structured_logging("sandbox-runner")
LOGGER = logging.getLogger(__name__)


def _get_metric(name: str) -> Any:
    return REGISTRY._names_to_collectors.get(name)


SANDBOX_RUNS_TOTAL = _get_metric("sandbox_runner_executions_total") or Counter(
    "sandbox_runner_executions_total",
    "Total sandbox container executions served by sandbox-runner",
    ("outcome",),
)
SANDBOX_RUN_DURATION_SECONDS = _get_metric("sandbox_runner_execution_duration_seconds") or Histogram(
    "sandbox_runner_execution_duration_seconds",
    "Wall-clock duration of sandbox executions in seconds",
)
SANDBOX_CONCURRENCY_REJECTIONS_TOTAL = _get_metric(
    "sandbox_runner_concurrency_rejections_total"
) or Counter(
    "sandbox_runner_concurrency_rejections_total",
    "Total sandbox requests rejected due to semaphore saturation",
)
SANDBOX_ORPHANS_REAPED_TOTAL = _get_metric("sandbox_runner_orphans_reaped_total") or Counter(
    "sandbox_runner_orphans_reaped_total",
    "Total orphaned sbx-* containers reaped by sandbox-runner",
)
SANDBOX_ORPHAN_NETWORKS_REAPED_TOTAL = _get_metric(
    "sandbox_runner_orphan_networks_reaped_total"
) or Counter(
    "sandbox_runner_orphan_networks_reaped_total",
    "Total orphaned sbx-cmp-*_epic_internal networks reaped by sandbox-runner",
)
SANDBOX_INFLIGHT_RUNS = _get_metric("sandbox_runner_inflight_executions") or Gauge(
    "sandbox_runner_inflight_executions",
    "Currently executing sandbox containers",
)


def _parse_docker_created_at(raw: str) -> datetime | None:
    """Parse Docker ``{{.CreatedAt}}`` or ISO-8601 timestamps into aware UTC datetimes."""
    cleaned = str(raw or "").strip()
    if not cleaned:
        return None
    try:
        iso_dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        return iso_dt.astimezone(UTC) if iso_dt.tzinfo is not None else iso_dt.replace(tzinfo=UTC)
    except ValueError:
        pass
    # Docker ps {{.CreatedAt}} emits e.g. "2026-12-27 21:40:00 +0000 UTC" or "-0800 PST".
    parts = cleaned.split()
    if len(parts) >= 3:
        candidate = " ".join(parts[:3])
        try:
            return datetime.strptime(candidate, "%Y-%m-%d %H:%M:%S %z").astimezone(UTC)
        except ValueError:
            pass
    if len(parts) >= 2:
        try:
            return datetime.strptime(" ".join(parts[:2]), "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        except ValueError:
            pass
    return None


def _should_reap_container(
    created_raw: str,
    state_raw: str,
    *,
    now: datetime,
    max_age_seconds: int,
) -> bool:
    """Only reap exited/dead containers or running containers older than ``max_age_seconds``."""
    state = str(state_raw or "").strip().lower()
    if state in {"exited", "dead"}:
        return True
    created_at = _parse_docker_created_at(created_raw)
    if created_at is None:
        return False
    return (now - created_at).total_seconds() >= float(max_age_seconds)


async def reap_orphan_sandbox_networks(docker_bin: str = "docker") -> int:
    """Reap orphaned ``sbx-cmp-*_epic_internal`` Docker networks with zero attached containers."""
    safe_bin = validate_docker_bin(docker_bin)
    try:
        proc = await asyncio.create_subprocess_exec(
            safe_bin,
            "network",
            "ls",
            "--filter",
            "name=sbx-cmp-",
            "--format",
            "{{.Name}}",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError:
        return 0
    try:
        stdout_b, _ = await asyncio.wait_for(proc.communicate(), timeout=10.0)
    except (TimeoutError, OSError):
        with suppress(Exception):
            proc.kill()
        return 0
    if proc.returncode != 0:
        return 0
    reaped = 0
    for line in stdout_b.decode("utf-8", errors="replace").splitlines():
        net_name = line.strip()
        if not (net_name.startswith("sbx-cmp-") and net_name.endswith("_epic_internal")):
            continue
        code, count_raw = await _docker_quiet(
            safe_bin, "network", "inspect", "--format", "{{len .Containers}}", net_name, timeout=5.0
        )
        if code != 0 or count_raw.strip() != "0":
            continue
        rm_code, _ = await _docker_quiet(safe_bin, "network", "rm", net_name, timeout=5.0)
        if rm_code == 0:
            reaped += 1
    if reaped > 0:
        SANDBOX_ORPHAN_NETWORKS_REAPED_TOTAL.inc(reaped)
        LOGGER.warning("reaped %d orphaned sbx-cmp-*_epic_internal Docker network(s)", reaped)
    return reaped


async def reap_orphan_sandbox_containers(
    docker_bin: str = "docker",
    *,
    min_age_seconds: int | None = None,
    now: datetime | None = None,
) -> int:
    """Reap orphaned ``sbx-*`` containers and unattached ``sbx-cmp-*_epic_internal`` networks."""
    safe_bin = validate_docker_bin(docker_bin)
    max_age = (
        int(min_age_seconds)
        if min_age_seconds is not None
        else max(60, int(os.getenv("SANDBOX_ORPHAN_AGE_SECONDS", "300")))
    )
    proc = await asyncio.create_subprocess_exec(
        safe_bin,
        "ps",
        "-a",
        "--filter",
        "name=sbx-",
        "--format",
        "{{.Names}}\t{{.CreatedAt}}\t{{.State}}",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, _ = await asyncio.wait_for(proc.communicate(), timeout=10.0)
    except (TimeoutError, OSError):
        with suppress(Exception):
            proc.kill()
        return 0
    if proc.returncode != 0:
        await reap_orphan_sandbox_networks(safe_bin)
        return 0
    ref_now = now.astimezone(UTC) if now is not None else datetime.now(UTC)
    reaped = 0
    for line in stdout_b.decode("utf-8", errors="replace").splitlines():
        cols = line.split("\t")
        name = cols[0].strip() if cols else ""
        created_raw = cols[1].strip() if len(cols) >= 2 else ""
        state_raw = cols[2].strip() if len(cols) >= 3 else ""
        if not name.startswith("sbx-"):
            continue
        if not _should_reap_container(
            created_raw, state_raw, now=ref_now, max_age_seconds=max_age
        ):
            continue
        code, _ = await _docker_quiet(safe_bin, "rm", "-f", name, timeout=5.0)
        if code == 0:
            reaped += 1
    if reaped > 0:
        SANDBOX_ORPHANS_REAPED_TOTAL.inc(reaped)
        LOGGER.warning("reaped %d orphaned sbx-* sandbox container(s) (age>=%ds)", reaped, max_age)
    await reap_orphan_sandbox_networks(safe_bin)
    return reaped


async def _orphan_reaper_loop() -> None:
    interval = max(30.0, float(os.getenv("SANDBOX_ORPHAN_REAP_INTERVAL_SECONDS", "120")))
    while True:
        try:
            await asyncio.sleep(interval)
            await reap_orphan_sandbox_containers()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            LOGGER.debug("sandbox orphan reaper iteration skipped: %s", exc)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    reaper_task: asyncio.Task[None] | None = None
    if os.getenv("SANDBOX_ORPHAN_REAPER_ENABLED", "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        reaper_task = asyncio.create_task(_orphan_reaper_loop())
    try:
        yield
    finally:
        if reaper_task is not None:
            reaper_task.cancel()
            with suppress(asyncio.CancelledError):
                await reaper_task


app = FastAPI(title="HGR sandbox runner", docs_url=None, redoc_url=None, lifespan=_lifespan)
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
    """Validate and resolve the runner's runtime and seccomp hardening policy."""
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


_STRICT_ENVIRONMENTS = frozenset({"production", "prod", "staging"})


def _is_strict_environment() -> bool:
    return os.getenv("ENVIRONMENT", "development").strip().lower() in _STRICT_ENVIRONMENTS


def _expected_key() -> str:
    dedicated = os.getenv("SANDBOX_RUNNER_API_KEY", "").strip()
    key = (
        dedicated
        if _is_strict_environment()
        else (dedicated or os.getenv("INTERNAL_SERVICE_API_KEY", "").strip())
    )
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
_WARM_POOL_LOCK = threading.Lock()
_SEMAPHORE_LOCK = threading.Lock()
_SEMAPHORES: dict[tuple[int, int], asyncio.Semaphore] = {}
_MAX_SEMAPHORE_CACHE = 8


def max_concurrent_sandbox_runs() -> int:
    """Return configured SANDBOX_MAX_CONCURRENT_RUNS clamped to ``1..32``."""
    raw = os.getenv("SANDBOX_MAX_CONCURRENT_RUNS", "6").strip()
    try:
        value = int(raw)
    except ValueError:
        LOGGER.warning("invalid SANDBOX_MAX_CONCURRENT_RUNS=%r; defaulting to 6", raw)
        value = 6
    return max(1, min(32, value))


def _semaphore_acquire_timeout_seconds() -> float:
    raw = os.getenv("SANDBOX_SEMAPHORE_ACQUIRE_TIMEOUT_SECONDS", "15.0").strip()
    try:
        return max(0.05, float(raw))
    except ValueError:
        return 15.0


def _get_execution_semaphore() -> asyncio.Semaphore:
    limit = max_concurrent_sandbox_runs()
    loop_key = id(asyncio.get_running_loop())
    cache_key = (loop_key, limit)
    with _SEMAPHORE_LOCK:
        sem = _SEMAPHORES.get(cache_key)
        if sem is None:
            if len(_SEMAPHORES) >= _MAX_SEMAPHORE_CACHE:
                _SEMAPHORES.clear()
            sem = asyncio.Semaphore(limit)
            _SEMAPHORES[cache_key] = sem
        return sem


def record_warm_image(image: str) -> None:
    with _WARM_POOL_LOCK:
        _WARM_POOL_IMAGES.add(image)


def get_warm_pool_status() -> dict[str, Any]:
    """Report locally verified sandbox image tags cached by the runner."""
    with _WARM_POOL_LOCK:
        warm_images = sorted(_WARM_POOL_IMAGES)
    return {
        "ok": True,
        "mode": "image_tag_cache",
        "pool_size": len(warm_images),
        "warm_images": warm_images,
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


@app.get("/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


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


def _is_runner_mode() -> bool:
    return os.getenv("SANDBOX_RUNNER_MODE", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _reject_unrooted_dangerous_path(raw: str, *, label: str) -> None:
    if any(ch in raw for ch in ("\x00", "\r", "\n")):
        raise ValueError(f"{label} contains disallowed control character")
    posix = raw.replace("\\", "/").strip()
    if not posix:
        raise ValueError(f"{label} must not be empty")
    if ".." in posix.split("/"):
        raise ValueError(f"{label} contains disallowed '..' traversal")
    norm = posixpath.normpath(posix)
    if norm == "/" or any(
        norm == prefix or norm.startswith(prefix + "/")
        for prefix in _FORBIDDEN_HOST_MOUNT_PREFIXES
    ):
        raise ValueError(f"{label} {raw!r} targets a forbidden host path")


def _validate_runner_paths(
    workspace_dir: str,
    deps_dir: str | None,
) -> None:
    """Enforce workspace and deps path containment for sandbox runner requests."""
    runner_mode = _is_runner_mode()
    ws_root = os.getenv("SANDBOX_WORKSPACE_ROOT", "").strip()
    if not ws_root and runner_mode:
        ws_root = "/sandbox-workspace"
    if ws_root:
        _normalize_and_contain(workspace_dir, ws_root, label="workspace_dir")
    else:
        _reject_unrooted_dangerous_path(str(workspace_dir), label="workspace_dir")

    if deps_dir is not None and str(deps_dir).strip():
        deps_root = os.getenv("SANDBOX_DEPS_ROOT", "").strip()
        if not deps_root and runner_mode:
            deps_root = "/dep-cache"
        if deps_root:
            _normalize_and_contain(deps_dir, deps_root, label="deps_dir")
        else:
            _reject_unrooted_dangerous_path(str(deps_dir), label="deps_dir")


async def _execute_with_semaphore(
    *,
    payload: SandboxExecuteRequest,
    safe_image: str,
    docker_bin: str,
    timeout: int,
    memory: int,
    effective_runtime: str,
    seccomp_profile: str | None,
) -> SandboxResult:
    sem = _get_execution_semaphore()
    acquire_timeout = _semaphore_acquire_timeout_seconds()
    try:
        await asyncio.wait_for(sem.acquire(), timeout=acquire_timeout)
    except TimeoutError as exc:
        SANDBOX_CONCURRENCY_REJECTIONS_TOTAL.inc()
        raise HTTPException(
            status_code=503,
            detail="sandbox runner concurrency limit reached; retry shortly",
            headers={"Retry-After": "5"},
        ) from exc
    started = time.perf_counter()
    SANDBOX_INFLIGHT_RUNS.inc()
    try:
        result = await run_in_sandbox_local(
            docker_bin=docker_bin,
            workspace_dir=payload.workspace_dir,
            base_image=safe_image,
            command=payload.command,
            timeout_seconds=timeout,
            memory_mb=memory,
            deps_dir=payload.deps_dir,
            env_vars=payload.env_vars or None,
            runtime=effective_runtime,
            seccomp_profile=seccomp_profile or "",
        )
    finally:
        SANDBOX_INFLIGHT_RUNS.dec()
        sem.release()
    SANDBOX_RUN_DURATION_SECONDS.observe(time.perf_counter() - started)
    outcome = (
        "timeout"
        if result.timed_out
        else ("infra_error" if result.infrastructure_error else ("ok" if result.succeeded else "fail"))
    )
    SANDBOX_RUNS_TOTAL.labels(outcome=outcome).inc()
    return result


@app.post("/internal/sandbox/execute")
async def sandbox_execute(
    payload: SandboxExecuteRequest,
    authorization: str | None = Header(default=None),
    traceparent: str | None = Header(default=None),
    tracestate: str | None = Header(default=None),
) -> dict[str, Any]:
    _authorize(authorization)
    try:
        safe_image = validate_sandbox_base_image(payload.base_image)
        _validate_runner_paths(payload.workspace_dir, payload.deps_dir)
        effective_runtime, seccomp_profile = _resolve_runner_hardening(payload.runtime)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    timeout = clamp_timeout(payload.timeout_seconds)
    memory = clamp_memory_mb(payload.memory_mb)
    docker_bin = payload.docker_bin.strip() or "docker"
    if any(ch in docker_bin for ch in ("/", "\\", " ", "\t")):
        docker_bin = "docker"
    LOGGER.info(
        "sandbox-runner execute image=%s timeout=%s memory=%s runtime=%s seccomp=%s",
        safe_image,
        timeout,
        memory,
        effective_runtime or "default",
        seccomp_profile is not None,
    )
    trace_carrier: dict[str, str] = {}
    if traceparent:
        trace_carrier["traceparent"] = traceparent
    if tracestate:
        trace_carrier["tracestate"] = tracestate
    with start_linked_span(
        "sandbox.execute",
        carrier=trace_carrier,
        attributes={"sandbox.image": safe_image},
    ):
        result = await _execute_with_semaphore(
            payload=payload,
            safe_image=safe_image,
            docker_bin=docker_bin,
            timeout=timeout,
            memory=memory,
            effective_runtime=effective_runtime,
            seccomp_profile=seccomp_profile,
        )
    record_warm_image(safe_image)
    return result_to_payload(result)


def _check_compose_networks_allowed() -> None:
    """Fail fast with HTTP 503 when docker-proxy blocks Compose bridge network creation."""
    docker_host = os.getenv("DOCKER_HOST", "").strip().lower()
    if not docker_host.startswith("tcp://"):
        return
    raw_flag = os.getenv("DOCKER_PROXY_ALLOW_NETWORKS", "").strip().lower()
    if raw_flag not in {"1", "true", "yes", "on"}:
        raise HTTPException(
            status_code=503,
            detail=(
                "Multi-container Epic Compose execution is disabled: docker-proxy "
                "blocks Docker network creation (NETWORKS=0). Set "
                "DOCKER_PROXY_ALLOW_NETWORKS=1 (with matching docker-proxy NETWORKS policy) "
                "to opt in."
            ),
        )


@app.post("/internal/sandbox/execute-compose")
async def sandbox_execute_compose(
    payload: SandboxComposeExecuteRequest,
    authorization: str | None = Header(default=None),
    traceparent: str | None = Header(default=None),
    tracestate: str | None = Header(default=None),
) -> dict[str, Any]:
    import sys  # noqa: PLC0415

    _authorize(authorization)
    _check_compose_networks_allowed()
    return await handle_sandbox_compose_execute(
        payload,
        runner_mod=sys.modules[__name__],
        authorization=authorization,
        traceparent=traceparent,
        tracestate=tracestate,
    )


configure_tracing(app, service_name="sandbox-runner", instrument_httpx=False)
