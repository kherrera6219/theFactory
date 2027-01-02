"""Local and declarative remote ``docker compose`` execution helpers for multi-container RQCA/Epic runs.

Separated from ``sandbox_exec.py`` to keep the core single-container sandbox
module focused and compact. Never invokes ``docker run``; all single-container
executions stay exclusively inside ``sandbox_exec.py``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import tempfile
import uuid
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from .sandbox_validators import (
    _ENV_KEY_RE,
    _validate_rqca_compose_file,
    clamp_memory_mb,
    clamp_timeout,
    configured_sandbox_runtime,
    configured_seccomp_profile,
    validate_docker_bin,
    validate_sandbox_base_image,
    validate_sandbox_runtime,
    validate_seccomp_profile,
)

LOGGER = logging.getLogger(__name__)

_SERVICE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
MAX_COMPOSE_SERVICES = 6


@dataclass(frozen=True, slots=True)
class ComposeServiceSpec:
    """Declarative hardened container definition for one service in an Epic compose run."""

    name: str
    base_image: str
    command: str
    subpath: str = ""
    deps_dir: str | None = None
    memory_mb: int = 256
    env_vars: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SandboxComposeSpec:
    """Declarative multi-container sandbox request safe to forward to ``sandbox-runner``."""

    workspace_dir: str | Path
    services: tuple[ComposeServiceSpec, ...]
    runner_service: str
    timeout_seconds: int = 45
    memory_mb: int = 256
    docker_bin: str = "docker"


def _validate_service_name(raw_name: str) -> str:
    cleaned = str(raw_name or "").strip()
    if not _SERVICE_NAME_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid compose service name: {raw_name!r}")
    return cleaned


def _escape_compose(value: Any) -> str:
    """Stop Compose from replacing ``$NAME`` with the host's own environment."""
    return str(value).replace("$", "$$")


def _resolve_service_workspace_path(base_workspace: Path, subpath: str) -> Path:
    clean_sub = str(subpath or "").strip().replace("\\", "/").strip("/")
    if not clean_sub:
        return base_workspace
    if ".." in clean_sub.split("/"):
        raise ValueError(f"Compose service subpath contains '..' traversal: {subpath!r}")
    resolved_base = base_workspace.resolve()
    candidate = (resolved_base / clean_sub).resolve()
    if candidate != resolved_base and resolved_base not in candidate.parents:
        raise ValueError(f"Compose service subpath escapes workspace: {subpath!r}")
    return candidate


def render_hardened_compose_manifest(
    spec: SandboxComposeSpec,
    *,
    run_token: str,
    daemon_workspace_fn: Any,
    daemon_deps_fn: Any,
    runtime: str | None = None,
    seccomp_profile: str | Path | None = None,
) -> dict[str, Any]:
    """Build a hardened Compose mapping satisfying ``_validate_rqca_compose_file`` parity."""
    if not spec.services or len(spec.services) > MAX_COMPOSE_SERVICES:
        raise ValueError(
            f"Compose spec must declare 1..{MAX_COMPOSE_SERVICES} services (got {len(spec.services)})"
        )
    runner_name = _validate_service_name(spec.runner_service)
    resolved_runtime = (
        configured_sandbox_runtime()
        if runtime is None
        else validate_sandbox_runtime(runtime)
    )
    resolved_seccomp = (
        configured_seccomp_profile()
        if seccomp_profile is None
        else (validate_seccomp_profile(seccomp_profile) if str(seccomp_profile).strip() else None)
    )
    security_opts = ["no-new-privileges:true"]
    if resolved_seccomp:
        security_opts.append(f"seccomp={resolved_seccomp}")

    ws_base = Path(spec.workspace_dir)
    services_map: dict[str, dict[str, Any]] = {}
    for svc in spec.services:
        sname = _validate_service_name(svc.name)
        if sname in services_map:
            raise ValueError(f"Duplicate compose service name: {sname!r}")
        safe_image = validate_sandbox_base_image(svc.base_image)
        svc_ws = _resolve_service_workspace_path(ws_base, svc.subpath)
        volumes = [f"{daemon_workspace_fn(svc_ws)}:/workspace:ro"]
        if svc.deps_dir and str(svc.deps_dir).strip():
            volumes.append(f"{daemon_deps_fn(svc.deps_dir)}:/deps:ro")
        env_clean = {
            str(k).strip(): _escape_compose(v)
            for k, v in (svc.env_vars or {}).items()
            if _ENV_KEY_RE.fullmatch(str(k).strip())
        }
        svc_entry: dict[str, Any] = {
            "image": safe_image,
            "container_name": f"sbx-{run_token}-{sname}",
            "user": "65534:65534",
            "read_only": True,
            "cap_drop": ["ALL"],
            "security_opt": list(security_opts),
            "pids_limit": 256,
            "ulimits": {
                "nofile": {"soft": 1024, "hard": 2048},
                "nproc": {"soft": 512, "hard": 512},
            },
            "mem_limit": f"{clamp_memory_mb(svc.memory_mb)}m",
            # Equal to mem_limit means no swap. Docker reads 0 as "unset" and allows swap.
            "memswap_limit": f"{clamp_memory_mb(svc.memory_mb)}m",
            "cpus": 1.0,
            "tmpfs": ["/tmp:size=64m,mode=1777,exec"],  # nosec B108
            "working_dir": "/workspace",
            "volumes": volumes,
            "environment": env_clean,
            "entrypoint": ["sh", "-c", _escape_compose(svc.command)],
            "networks": ["epic_internal"],
        }
        if resolved_runtime:
            svc_entry["runtime"] = resolved_runtime
        services_map[sname] = svc_entry
    if runner_name not in services_map:
        raise ValueError(f"runner_service {runner_name!r} is not present in services")
    return {
        "services": services_map,
        "networks": {
            "epic_internal": {
                "internal": True,
            }
        },
    }


async def _run_compose_in_sandbox_impl(
    *,
    docker_bin: str,
    compose_file: str | Path,
    runner_service: str,
    timeout_seconds: int,
    memory_mb: int,
    executor_url: str,
    process_grace_seconds: float,
    result_cls: type[Any],
    project_name: str | None = None,
) -> Any:
    """Execute a hardened local ``docker compose`` run when not using a remote runner."""
    timeout = clamp_timeout(timeout_seconds)
    memory = clamp_memory_mb(memory_mb)
    if executor_url:
        return result_cls(
            exit_code=-1,
            stdout="",
            stderr="Multi-container runtime QC cannot bypass SANDBOX_EXECUTOR_URL.",
            timed_out=False,
            timeout_seconds=timeout,
            memory_limit_mb=memory,
            base_image="compose",
            infrastructure_error=(
                "Multi-container runtime QC requires local compose support and cannot "
                "run directly from an orchestrator configured with SANDBOX_EXECUTOR_URL."
            ),
        )
    safe_bin = validate_docker_bin(docker_bin)
    compose_path = await asyncio.to_thread(lambda: str(Path(compose_file).resolve()))
    await asyncio.to_thread(_validate_rqca_compose_file, compose_path)
    prefix_args = [safe_bin, "compose"]
    if project_name:
        prefix_args.extend(["-p", project_name])
    prefix_args.extend(["-f", compose_path])
    docker_args = [
        *prefix_args,
        "up",
        "--abort-on-container-exit",
        f"--exit-code-from={runner_service}",
        "--timeout",
        str(timeout),
    ]
    t0 = asyncio.get_event_loop().time()
    proc: asyncio.subprocess.Process | None = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *docker_args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(), timeout=float(timeout) + process_grace_seconds
            )
        except asyncio.CancelledError:
            try:
                proc.kill()
            except Exception as exc:  # noqa: BLE001 - best effort cleanup only
                LOGGER.debug("sandbox compose process kill failed on cancellation (%s): %s", compose_path, exc)
            try:
                await asyncio.wait_for(proc.communicate(), timeout=5.0)
            except Exception as exc:  # noqa: BLE001 - best effort cleanup only
                LOGGER.debug("sandbox compose process reap failed on cancellation (%s): %s", compose_path, exc)
            raise
        except TimeoutError:
            proc.kill()
            try:
                await asyncio.wait_for(proc.communicate(), timeout=5.0)
            except Exception as exc:  # noqa: BLE001 - best effort cleanup only
                LOGGER.debug("sandbox compose process reap failed after timeout (%s): %s", compose_path, exc)
            return result_cls(
                exit_code=-1,
                stdout="",
                stderr=f"execution exceeded {timeout}s timeout",
                timed_out=True,
                timeout_seconds=timeout,
                memory_limit_mb=memory,
                base_image="compose",
            )
    finally:
        if proc is not None:
            teardown = await asyncio.create_subprocess_exec(
                *prefix_args,
                "down",
                "--remove-orphans",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                await asyncio.wait_for(teardown.wait(), timeout=30.0)
            except Exception as exc:  # noqa: BLE001 - best effort cleanup only
                LOGGER.debug("sandbox compose teardown wait failed (%s): %s", compose_path, exc)
    dt_ms = round((asyncio.get_event_loop().time() - t0) * 1000, 2)
    return result_cls(
        exit_code=int(proc.returncode or 0),
        stdout=stdout_bytes.decode("utf-8", errors="replace"),
        stderr=stderr_bytes.decode("utf-8", errors="replace"),
        timed_out=False,
        timeout_seconds=timeout,
        memory_limit_mb=memory,
        base_image="compose",
        duration_ms=dt_ms,
    )


async def _run_compose_spec_remote(
    spec: SandboxComposeSpec,
    *,
    executor_url: str,
    http_client: httpx.AsyncClient,
    auth_headers: dict[str, str],
    process_grace_seconds: float,
    result_from_payload_fn: Any,
    result_cls: type[Any],
    runtime: str | None = None,
) -> Any:
    timeout = clamp_timeout(spec.timeout_seconds)
    memory = clamp_memory_mb(spec.memory_mb)
    safe_runtime = (
        configured_sandbox_runtime()
        if runtime is None
        else validate_sandbox_runtime(runtime)
    )
    payload_dict: dict[str, Any] = {
        "workspace_dir": str(spec.workspace_dir),
        "runner_service": _validate_service_name(spec.runner_service),
        "timeout_seconds": timeout,
        "memory_mb": memory,
        "docker_bin": str(spec.docker_bin or "docker"),
        "services": [
            {
                "name": _validate_service_name(svc.name),
                "base_image": validate_sandbox_base_image(svc.base_image),
                "command": str(svc.command),
                "subpath": str(svc.subpath or ""),
                "deps_dir": str(svc.deps_dir) if svc.deps_dir else None,
                "memory_mb": clamp_memory_mb(svc.memory_mb),
                "env_vars": {str(k): str(v) for k, v in (svc.env_vars or {}).items()},
            }
            for svc in spec.services
        ],
    }
    if safe_runtime:
        payload_dict["runtime"] = safe_runtime
    url = f"{executor_url.rstrip('/')}/internal/sandbox/execute-compose"
    headers = {"Content-Type": "application/json", **auth_headers}
    try:
        response = await http_client.post(
            url,
            json=payload_dict,
            headers=headers,
            timeout=float(timeout) + process_grace_seconds + 10.0,
        )
    except asyncio.CancelledError:
        raise
    except (httpx.HTTPError, TimeoutError, OSError) as exc:
        return result_cls(
            exit_code=-1,
            stdout="",
            stderr=f"sandbox compose executor unreachable: {exc}",
            timed_out=False,
            timeout_seconds=timeout,
            memory_limit_mb=memory,
            base_image="compose",
            infrastructure_error=f"sandbox executor unreachable: {type(exc).__name__}",
        )
    if response.status_code >= 400:
        return result_cls(
            exit_code=-1,
            stdout="",
            stderr=f"sandbox executor HTTP {response.status_code}: {response.text[:300]}",
            timed_out=False,
            timeout_seconds=timeout,
            memory_limit_mb=memory,
            base_image="compose",
            infrastructure_error=f"sandbox executor HTTP {response.status_code}",
        )
    try:
        parsed = response.json()
    except (json.JSONDecodeError, ValueError) as exc:
        return result_cls(
            exit_code=-1,
            stdout="",
            stderr=f"sandbox executor invalid JSON: {exc}",
            timed_out=False,
            timeout_seconds=timeout,
            memory_limit_mb=memory,
            base_image="compose",
            infrastructure_error=f"sandbox executor invalid JSON: {type(exc).__name__}",
        )
    if not isinstance(parsed, dict):
        return result_cls(
            exit_code=-1,
            stdout="",
            stderr="sandbox executor returned a non-object payload",
            timed_out=False,
            timeout_seconds=timeout,
            memory_limit_mb=memory,
            base_image="compose",
            infrastructure_error="sandbox executor returned a non-object payload",
        )
    return result_from_payload_fn(parsed, fallback_image="compose", timeout=timeout, memory=memory)


async def run_compose_spec_in_sandbox(
    spec: SandboxComposeSpec,
    *,
    runtime: str | None = None,
    seccomp_profile: str | Path | None = None,
) -> Any:
    """Execute a declarative multi-container spec locally or via ``sandbox-runner``."""
    import yaml  # noqa: PLC0415

    from . import sandbox_exec as _sbx  # noqa: PLC0415

    remote = _sbx.sandbox_executor_url()
    if remote:
        return await _run_compose_spec_remote(
            spec,
            executor_url=remote,
            http_client=_sbx._get_sandbox_http_client(),
            auth_headers=_sbx._sandbox_auth_headers(),
            process_grace_seconds=_sbx._PROCESS_GRACE_SECONDS,
            result_from_payload_fn=_sbx.result_from_payload,
            result_cls=_sbx.SandboxResult,
            runtime=runtime,
        )

    run_token = uuid.uuid4().hex[:10]
    manifest = render_hardened_compose_manifest(
        spec,
        run_token=run_token,
        daemon_workspace_fn=_sbx.daemon_workspace_path,
        daemon_deps_fn=_sbx.daemon_deps_path,
        runtime=runtime,
        seccomp_profile=seccomp_profile,
    )
    await asyncio.to_thread(_sbx._make_workspace_readable, spec.workspace_dir)
    fd, tmp_compose_str = tempfile.mkstemp(prefix=f"sbx-cmp-{run_token}-", suffix=".yaml")
    tmp_compose_path = Path(tmp_compose_str)
    try:
        with open(fd, "w", encoding="utf-8") as handle:
            yaml.safe_dump(manifest, handle, sort_keys=False)
        return await _run_compose_in_sandbox_impl(
            docker_bin=spec.docker_bin,
            compose_file=tmp_compose_path,
            runner_service=_validate_service_name(spec.runner_service),
            timeout_seconds=spec.timeout_seconds,
            memory_mb=spec.memory_mb,
            executor_url="",
            process_grace_seconds=_sbx._PROCESS_GRACE_SECONDS,
            result_cls=_sbx.SandboxResult,
            project_name=f"sbx-cmp-{run_token}",
        )
    finally:
        with suppress(OSError):
            tmp_compose_path.unlink(missing_ok=True)


__all__ = [
    "ComposeServiceSpec",
    "MAX_COMPOSE_SERVICES",
    "SandboxComposeSpec",
    "_run_compose_in_sandbox_impl",
    "render_hardened_compose_manifest",
    "run_compose_spec_in_sandbox",
]
