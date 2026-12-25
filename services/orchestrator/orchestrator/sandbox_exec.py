"""Shared hardened Docker sandbox for executing untrusted generated code.

Extracted from ``rqca_agent._execute_in_sandbox`` by UPG-50 so that RQCA runtime
QC and behavioural equivalence verification run through **one** invocation with
**one** set of security flags. Anything that needs to run generated code calls
:func:`run_in_sandbox`; nothing else builds a ``docker run`` command line.

**Do not relax any flag in :data:`SANDBOX_SECURITY_FLAGS`.** Each one is load
bearing:

``--network=none``
    Generated code cannot exfiltrate the workspace, reach internal services, or
    pull further payloads.
``--read-only`` + ``--volume=…:ro``
    The container filesystem and the mounted workspace are immutable, so a
    sample cannot rewrite the artifact it is being judged against.
``--tmpfs=/tmp:size=64m,mode=1777,exec``
    The one writable location, capped and discarded with the container.
    ``exec`` is required so compiled languages can link and run their binary
    inside the read-only container; ``/workspace`` remains ``:ro``.
``--cap-drop=ALL`` + ``--security-opt=no-new-privileges:true``
    No Linux capabilities, and no regaining them via setuid binaries.
``--memory`` / ``--memory-swap=0`` / ``--cpus=1``
    Bounded blast radius for a runaway or deliberately hostile sample; disabling
    swap prevents trading memory pressure for unbounded disk use.

Treat every input as hostile: equivalence vectors and generated artifacts are
both attacker-influenced in the threat model this sandbox exists for.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import urllib.error
import urllib.request
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from .sandbox_compose import _run_compose_in_sandbox_impl
from .sandbox_paths import make_workspace_readable
from .sandbox_validators import (
    _COMPOSE_MEM_RE,
    _ENV_KEY_RE,
    _FALSY_ENV_VALUES,
    _FORBIDDEN_HOST_MOUNT_PREFIXES,
    _SANDBOX_IMAGE_REF_RE,
    _TRUTHY_ENV_VALUES,
    ALLOWED_SANDBOX_RUNTIMES,
    DEFAULT_ALLOWED_IMAGE_PREFIXES,
    DEFAULT_SECCOMP_PROFILE_RELPATH,
    MAX_MEMORY_MB,
    MAX_TIMEOUT_SECONDS,
    MIN_MEMORY_MB,
    _allowed_sandbox_image_prefixes,
    _normalize_and_contain,
    _parse_mem_limit_mb,
    _validate_rqca_compose_file,
    clamp_memory_mb,
    clamp_timeout,
    configured_sandbox_runtime,
    configured_seccomp_profile,
    default_seccomp_profile_path,
    validate_docker_bin,
    validate_sandbox_base_image,
    validate_sandbox_runtime,
    validate_seccomp_profile,
)

LOGGER = logging.getLogger(__name__)

# Sibling-container workspace addressing: bind-mount a host directory into the
# orchestrator at SANDBOX_WORKSPACE_ROOT and translate back to host form for
# `--volume`. When either var is missing the path passes through unchanged.
_WORKSPACE_ROOT = os.getenv("SANDBOX_WORKSPACE_ROOT", "").strip()
_WORKSPACE_HOST_ROOT = os.getenv("SANDBOX_WORKSPACE_HOST_ROOT", "").strip()

# Grace added to the wall-clock wait so Docker itself can start and tear down
# before we treat the run as hung.
_PROCESS_GRACE_SECONDS = 5.0

# The single source of truth for sandbox hardening. Both RQCA and equivalence
# execution build their command line from this list.
SANDBOX_SECURITY_FLAGS: tuple[str, ...] = (
    "--user=65534:65534",
    "--pids-limit=256",
    "--ulimit=nofile=1024:2048",
    "--ulimit=nproc=512:512",
    "--network=none",
    "--memory-swap=0",
    "--cpus=1",
    "--read-only",
    # `exec` is load bearing for compiled languages -- see the module docstring.
    "--tmpfs=/tmp:size=64m,mode=1777,exec",
    "--security-opt=no-new-privileges:true",
    "--cap-drop=ALL",
)

#: The one writable, executable location inside the sandbox. Compiled languages
#: must place build output here: ``/workspace`` is mounted read-only on purpose.
SANDBOX_BUILD_DIR = "/tmp"  # nosec B108


@dataclass(frozen=True, slots=True)
class SandboxResult:
    """Outcome of one sandboxed execution."""

    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool
    timeout_seconds: int
    memory_limit_mb: int
    base_image: str
    #: Set when the *harness* failed so the artifact never ran. Callers must
    #: report these as "not verified", never as a defect in the artifact.
    infrastructure_error: str | None = None
    duration_ms: float = 0.0
    warm_pool_hit: bool = False

    @property
    def succeeded(self) -> bool:
        return not self.timed_out and self.exit_code == 0 and not self.infrastructure_error


def workspace_root() -> str | None:
    """Directory that sandbox workspaces must be created in, or ``None``."""
    return _WORKSPACE_ROOT or None


def daemon_workspace_path(workspace_dir: str | Path) -> str:
    """Translate a path in this container to the path the Docker daemon sees.

    Fails closed (raises :class:`ValueError`) when ``SANDBOX_WORKSPACE_ROOT`` is
    configured and ``workspace_dir`` escapes it or contains ``..`` traversal.
    """
    raw = str(workspace_dir)
    ws_root = _WORKSPACE_ROOT or os.getenv("SANDBOX_WORKSPACE_ROOT", "").strip()
    ws_host_root = _WORKSPACE_HOST_ROOT or os.getenv("SANDBOX_WORKSPACE_HOST_ROOT", "").strip()
    if not ws_root:
        return raw
    relative = _normalize_and_contain(raw, ws_root, label="sandbox workspace")
    if not ws_host_root:
        return raw
    host_root = ws_host_root.replace("\\", "/").rstrip("/")
    return f"{host_root}/{relative.as_posix()}" if relative.parts else host_root


def daemon_deps_path(deps_dir: str | Path) -> str:
    """Translate a provisioned dependency cache path for the host Docker daemon.

    Fails closed (raises :class:`ValueError`) when ``SANDBOX_DEPS_ROOT`` is
    configured and ``deps_dir`` escapes it or contains ``..`` traversal.
    """
    raw = str(deps_dir)
    deps_root = os.getenv("SANDBOX_DEPS_ROOT", "").strip()
    deps_host_root = os.getenv("SANDBOX_DEPS_HOST_ROOT", "").strip()
    if not deps_root:
        return raw
    relative = _normalize_and_contain(raw, deps_root, label="sandbox deps")
    if not deps_host_root:
        return raw
    host_root = deps_host_root.replace("\\", "/").rstrip("/")
    return f"{host_root}/{relative.as_posix()}" if relative.parts else host_root


def build_sandbox_args(
    *,
    docker_bin: str,
    workspace_dir: str | Path,
    base_image: str,
    command: str,
    timeout_seconds: int,
    memory_mb: int,
    container_name: str | None = None,
    deps_dir: str | Path | None = None,
    env_vars: Mapping[str, str] | None = None,
    runtime: str | None = None,
    seccomp_profile: str | Path | None = None,
) -> list[str]:
    """Return the full ``docker run`` argv for a hardened sandbox execution."""
    safe_bin = validate_docker_bin(docker_bin)
    safe_image = validate_sandbox_base_image(base_image)
    safe_runtime = (
        configured_sandbox_runtime()
        if runtime is None
        else validate_sandbox_runtime(runtime)
    )
    if seccomp_profile is None:
        safe_seccomp = configured_seccomp_profile()
    elif str(seccomp_profile).strip():
        safe_seccomp = validate_seccomp_profile(seccomp_profile)
    else:
        safe_seccomp = None
    args = [
        safe_bin,
        "run",
        "--rm",
        *SANDBOX_SECURITY_FLAGS,
    ]
    if safe_runtime:
        args.append(f"--runtime={safe_runtime}")
    if safe_seccomp:
        args.append(f"--security-opt=seccomp={safe_seccomp}")
    if container_name:
        args.append(f"--name={container_name}")
    args.extend(
        [
            f"--memory={clamp_memory_mb(memory_mb)}m",
            "--workdir=/workspace",
            f"--volume={daemon_workspace_path(workspace_dir)}:/workspace:ro",
        ]
    )
    if deps_dir is not None and str(deps_dir).strip():
        # Provisioned dependencies are always read-only inside the offline sandbox.
        args.append(f"--volume={daemon_deps_path(deps_dir)}:/deps:ro")
    for env_key, env_val in (env_vars or {}).items():
        clean_key = str(env_key).strip()
        if _ENV_KEY_RE.fullmatch(clean_key):
            args.append(f"--env={clean_key}={env_val}")
    args.extend(
        [
            # Run under plain sh regardless of image ENTRYPOINT (e.g. ocaml/opam, sbtscala).
            "--entrypoint=sh",
            safe_image,
            "-c",
            command,
        ]
    )
    return args


def _make_workspace_readable(workspace_dir: str | Path) -> None:
    """Let the sandbox read the workspace despite ``--cap-drop=ALL``."""
    make_workspace_readable(workspace_dir, workspace_root=_WORKSPACE_ROOT)


def sandbox_executor_url() -> str:
    """Remote executor base URL, or empty when this process runs docker locally."""
    runner_mode = os.getenv("SANDBOX_RUNNER_MODE", "").strip().lower() in _TRUTHY_ENV_VALUES
    if runner_mode:
        return ""
    raw = os.getenv("SANDBOX_EXECUTOR_URL", "").strip().rstrip("/")
    if raw.startswith("https://") or raw.startswith("http://"):
        return raw
    return ""


def _sandbox_auth_header() -> str:
    key = os.getenv("INTERNAL_SERVICE_API_KEY", "").strip()
    return f"Bearer {key}" if key else ""


def _sandbox_auth_headers() -> dict[str, str]:
    header = _sandbox_auth_header()
    return {"Authorization": header} if header else {}


def _payload_int(value: object, default: int) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, (str, bytes, bytearray)):
        return int(value)
    return default


def _payload_float(value: object, default: float) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, (str, bytes, bytearray)):
        return float(value)
    return default


def result_from_payload(
    payload: dict[str, object],
    *,
    fallback_image: str,
    timeout: int,
    memory: int,
) -> SandboxResult:
    return SandboxResult(
        exit_code=_payload_int(payload.get("exit_code"), 0),
        stdout=str(payload.get("stdout") or ""),
        stderr=str(payload.get("stderr") or ""),
        timed_out=bool(payload.get("timed_out")),
        timeout_seconds=_payload_int(payload.get("timeout_seconds"), timeout),
        memory_limit_mb=_payload_int(payload.get("memory_limit_mb"), memory),
        base_image=str(payload.get("base_image") or fallback_image),
        infrastructure_error=(
            str(payload["infrastructure_error"]) if payload.get("infrastructure_error") else None
        ),
        duration_ms=_payload_float(payload.get("duration_ms"), 0.0),
        warm_pool_hit=bool(payload.get("warm_pool_hit")),
    )


async def run_in_sandbox_remote(
    *,
    executor_url: str,
    workspace_dir: str | Path,
    base_image: str,
    command: str,
    timeout_seconds: int = 30,
    memory_mb: int = 256,
    docker_bin: str = "docker",
    deps_dir: str | Path | None = None,
    env_vars: Mapping[str, str] | None = None,
    runtime: str | None = None,
) -> SandboxResult:
    """POST a sandbox job to the privileged runner. No local docker.sock."""
    timeout = clamp_timeout(timeout_seconds)
    memory = clamp_memory_mb(memory_mb)
    safe_image = validate_sandbox_base_image(base_image)
    safe_runtime = (
        configured_sandbox_runtime()
        if runtime is None
        else validate_sandbox_runtime(runtime)
    )
    payload_dict: dict[str, object] = {
        "workspace_dir": str(workspace_dir),
        "base_image": safe_image,
        "command": str(command),
        "timeout_seconds": timeout,
        "memory_mb": memory,
        "docker_bin": str(docker_bin or "docker"),
    }
    if deps_dir is not None and str(deps_dir).strip():
        payload_dict["deps_dir"] = str(deps_dir)
    if env_vars:
        payload_dict["env_vars"] = {str(k): str(v) for k, v in env_vars.items()}
    if safe_runtime:
        payload_dict["runtime"] = safe_runtime
    body = json.dumps(payload_dict).encode("utf-8")
    request = urllib.request.Request(
        f"{executor_url.rstrip('/')}/internal/sandbox/execute",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            **_sandbox_auth_headers(),
        },
    )
    http_timeout = float(timeout) + _PROCESS_GRACE_SECONDS + 5.0

    def _post() -> SandboxResult:
        try:
            with urllib.request.urlopen(request, timeout=http_timeout) as response:  # nosec B310
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            LOGGER.warning("sandbox executor HTTP %s: %s", exc.code, detail[:300])
            return SandboxResult(
                exit_code=-1,
                stdout="",
                stderr=f"sandbox executor HTTP {exc.code}: {detail[:300]}",
                infrastructure_error=f"sandbox executor HTTP {exc.code}",
                timed_out=False,
                timeout_seconds=timeout,
                memory_limit_mb=memory,
                base_image=str(base_image),
            )
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            LOGGER.warning("sandbox executor unreachable: %s", exc)
            return SandboxResult(
                exit_code=-1,
                stdout="",
                stderr=f"sandbox executor unreachable: {exc}",
                infrastructure_error=f"sandbox executor unreachable: {type(exc).__name__}",
                timed_out=False,
                timeout_seconds=timeout,
                memory_limit_mb=memory,
                base_image=str(base_image),
            )
        if not isinstance(payload, dict):
            return SandboxResult(
                exit_code=-1,
                stdout="",
                stderr="sandbox executor returned a non-object payload",
                infrastructure_error="sandbox executor returned a non-object payload",
                timed_out=False,
                timeout_seconds=timeout,
                memory_limit_mb=memory,
                base_image=str(base_image),
            )
        return result_from_payload(
            payload,
            fallback_image=str(base_image),
            timeout=timeout,
            memory=memory,
        )

    return await asyncio.to_thread(_post)


#: Images confirmed present on this daemon.
_PRESENT_IMAGES: set[str] = set()
_IMAGE_PULL_TIMEOUT_SECONDS = float(os.getenv("SANDBOX_IMAGE_PULL_TIMEOUT_SECONDS", "600"))


async def _docker_quiet(docker_bin: str, *args: str, timeout: float) -> tuple[int, str]:
    safe_bin = validate_docker_bin(docker_bin)
    safe_args: list[str] = []
    for arg in args:
        text = str(arg)
        if "\x00" in text or "\n" in text or "\r" in text:
            raise ValueError("Disallowed control character in container runtime argument")
        safe_args.append(text)
    proc = await asyncio.create_subprocess_exec(
        safe_bin,
        *safe_args,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        proc.kill()
        try:
            await asyncio.wait_for(proc.wait(), timeout=5.0)
        except Exception as exc:  # noqa: BLE001 - best effort cleanup only
            LOGGER.debug(
                "docker %s process reap failed after timeout: %s",
                args[0] if args else "cmd",
                exc,
            )
        return -1, f"docker {args[0]} timed out after {int(timeout)}s"
    return int(proc.returncode or 0), stderr.decode("utf-8", errors="replace")


async def ensure_sandbox_image(docker_bin: str, image: str) -> str | None:
    """Ensure *image* is present on the daemon before any artifact runs in it."""
    try:
        safe_image = validate_sandbox_base_image(image)
    except ValueError as exc:
        return f"sandbox image rejected: {exc}"
    if safe_image in _PRESENT_IMAGES:
        return None
    try:
        code, _ = await _docker_quiet(docker_bin, "image", "inspect", safe_image, timeout=30.0)
        if code == 0:
            _PRESENT_IMAGES.add(safe_image)
            return None
        allow_pull_raw = os.getenv("SANDBOX_ALLOW_IMAGE_PULL", "false").strip().lower()
        if allow_pull_raw not in _TRUTHY_ENV_VALUES:
            return (
                f"sandbox image {safe_image} is not preloaded locally and "
                "SANDBOX_ALLOW_IMAGE_PULL is disabled"
            )
        code, stderr = await _docker_quiet(
            docker_bin, "pull", "--quiet", safe_image, timeout=_IMAGE_PULL_TIMEOUT_SECONDS
        )
    except (OSError, ValueError) as exc:
        return f"sandbox image check failed: {type(exc).__name__}"
    if code == 0:
        _PRESENT_IMAGES.add(safe_image)
        return None
    detail = " ".join(stderr.split())[-240:]
    return f"sandbox image {safe_image} is unavailable: {detail or f'docker pull exit {code}'}"


async def _cleanup_sandbox_process_and_container(
    docker_bin: str,
    proc: asyncio.subprocess.Process,
    container_name: str,
    *,
    reason: str,
) -> None:
    """Kill and reap the local docker CLI process plus its detached sibling container."""
    try:
        proc.kill()
    except Exception as exc:  # noqa: BLE001 - best effort cleanup only
        LOGGER.debug(
            "sandbox process kill failed after %s (container=%s): %s",
            reason,
            container_name,
            exc,
        )
    try:
        await asyncio.wait_for(proc.communicate(), timeout=5.0)
    except Exception as exc:  # noqa: BLE001 - best effort cleanup only
        LOGGER.debug(
            "sandbox process reap failed after %s (container=%s): %s",
            reason,
            container_name,
            exc,
        )
    try:
        await _docker_quiet(docker_bin, "kill", container_name, timeout=5.0)
    except Exception as exc:  # noqa: BLE001 - container may already have exited
        LOGGER.debug(
            "sandbox container kill cleanup failed after %s (container=%s): %s",
            reason,
            container_name,
            exc,
        )
    try:
        await _docker_quiet(docker_bin, "rm", "-f", container_name, timeout=5.0)
    except Exception as exc:  # noqa: BLE001 - best effort cleanup only
        LOGGER.debug(
            "sandbox container rm cleanup failed after %s (container=%s): %s",
            reason,
            container_name,
            exc,
        )


async def run_in_sandbox_local(
    *,
    docker_bin: str,
    workspace_dir: str | Path,
    base_image: str,
    command: str,
    timeout_seconds: int = 30,
    memory_mb: int = 256,
    deps_dir: str | Path | None = None,
    env_vars: Mapping[str, str] | None = None,
    runtime: str | None = None,
    seccomp_profile: str | Path | None = None,
) -> SandboxResult:
    """Execute *command* against *workspace_dir* with a local ``docker run``."""
    timeout = clamp_timeout(timeout_seconds)
    memory = clamp_memory_mb(memory_mb)
    safe_runtime = (
        configured_sandbox_runtime()
        if runtime is None
        else validate_sandbox_runtime(runtime)
    )
    if seccomp_profile is None:
        safe_seccomp = configured_seccomp_profile()
    elif str(seccomp_profile).strip():
        safe_seccomp = validate_seccomp_profile(seccomp_profile)
    else:
        safe_seccomp = None
    t0 = asyncio.get_event_loop().time()
    was_cached = str(base_image) in _PRESENT_IMAGES
    image_problem = await ensure_sandbox_image(docker_bin, str(base_image))
    if image_problem:
        dt_ms = round((asyncio.get_event_loop().time() - t0) * 1000, 2)
        return SandboxResult(
            exit_code=-1,
            stdout="",
            stderr=image_problem,
            timed_out=False,
            timeout_seconds=timeout,
            memory_limit_mb=memory,
            base_image=str(base_image),
            infrastructure_error=image_problem,
            duration_ms=dt_ms,
            warm_pool_hit=False,
        )
    _make_workspace_readable(workspace_dir)
    container_name = f"sbx-{uuid.uuid4().hex[:12]}"
    args = build_sandbox_args(
        docker_bin=docker_bin,
        workspace_dir=workspace_dir,
        base_image=base_image,
        command=command,
        timeout_seconds=timeout,
        memory_mb=memory,
        container_name=container_name,
        deps_dir=deps_dir,
        env_vars=env_vars,
        runtime=safe_runtime,
        seccomp_profile=safe_seccomp or "",
    )

    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(), timeout=float(timeout) + _PROCESS_GRACE_SECONDS
        )
    except asyncio.CancelledError:
        await _cleanup_sandbox_process_and_container(
            docker_bin, proc, container_name, reason="cancellation"
        )
        raise
    except TimeoutError:
        await _cleanup_sandbox_process_and_container(
            docker_bin, proc, container_name, reason="timeout"
        )
        LOGGER.warning("sandbox execution timed out after %ss (container=%s)", timeout, container_name)
        return SandboxResult(
            exit_code=-1,
            stdout="",
            stderr=f"execution exceeded {timeout}s timeout",
            timed_out=True,
            timeout_seconds=timeout,
            memory_limit_mb=memory,
            base_image=str(base_image),
        )

    dt_ms = round((asyncio.get_event_loop().time() - t0) * 1000, 2)
    return SandboxResult(
        exit_code=int(proc.returncode or 0),
        stdout=stdout_bytes.decode("utf-8", errors="replace"),
        stderr=stderr_bytes.decode("utf-8", errors="replace"),
        timed_out=False,
        timeout_seconds=timeout,
        memory_limit_mb=memory,
        base_image=str(base_image),
        duration_ms=dt_ms,
        warm_pool_hit=was_cached,
    )


async def run_in_sandbox(
    *,
    docker_bin: str,
    workspace_dir: str | Path,
    base_image: str,
    command: str,
    timeout_seconds: int = 30,
    memory_mb: int = 256,
    deps_dir: str | Path | None = None,
    env_vars: Mapping[str, str] | None = None,
    runtime: str | None = None,
    seccomp_profile: str | Path | None = None,
) -> SandboxResult:
    """Execute *command* against *workspace_dir* inside the hardened sandbox."""
    remote = sandbox_executor_url()
    if remote:
        return await run_in_sandbox_remote(
            executor_url=remote,
            workspace_dir=workspace_dir,
            base_image=base_image,
            command=command,
            timeout_seconds=timeout_seconds,
            memory_mb=memory_mb,
            docker_bin=docker_bin,
            deps_dir=deps_dir,
            env_vars=env_vars,
            runtime=runtime,
        )
    return await run_in_sandbox_local(
        docker_bin=docker_bin,
        workspace_dir=workspace_dir,
        base_image=base_image,
        command=command,
        timeout_seconds=timeout_seconds,
        memory_mb=memory_mb,
        deps_dir=deps_dir,
        env_vars=env_vars,
        runtime=runtime,
        seccomp_profile=seccomp_profile,
    )


async def run_compose_in_sandbox(
    *,
    docker_bin: str,
    compose_file: str | Path,
    runner_service: str,
    timeout_seconds: int = 30,
    memory_mb: int = 256,
) -> SandboxResult:
    """Execute a hardened local ``docker compose`` run when not running via remote runner."""
    return cast(
        SandboxResult,
        await _run_compose_in_sandbox_impl(
            docker_bin=docker_bin,
            compose_file=compose_file,
            runner_service=runner_service,
            timeout_seconds=timeout_seconds,
            memory_mb=memory_mb,
            executor_url=sandbox_executor_url(),
            process_grace_seconds=_PROCESS_GRACE_SECONDS,
            result_cls=SandboxResult,
        ),
    )


async def check_docker_available(docker_bin: str = "docker") -> bool:
    """Return whether a usable Docker daemon is reachable."""
    remote = sandbox_executor_url()
    if remote:
        request = urllib.request.Request(
            f"{remote}/internal/sandbox/health",
            method="GET",
            headers=_sandbox_auth_headers(),
        )

        def _probe() -> bool:
            try:
                with urllib.request.urlopen(request, timeout=10.0) as response:  # nosec B310
                    return 200 <= int(response.status) < 300
            except (urllib.error.URLError, TimeoutError, OSError):
                return False

        return await asyncio.to_thread(_probe)
    proc: asyncio.subprocess.Process | None = None
    try:
        safe_bin = validate_docker_bin(docker_bin)
        proc = await asyncio.create_subprocess_exec(
            safe_bin,
            "version",
            "--format",
            "{{.Server.Version}}",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await asyncio.wait_for(proc.communicate(), timeout=10.0)
        return proc.returncode == 0
    except TimeoutError:
        if proc is not None:
            try:
                proc.kill()
            except Exception as exc:  # noqa: BLE001 - best effort cleanup only
                LOGGER.debug("docker version kill failed after timeout: %s", exc)
            try:
                await asyncio.wait_for(proc.wait(), timeout=5.0)
            except Exception as exc:  # noqa: BLE001 - best effort cleanup only
                LOGGER.debug("docker version wait failed after timeout: %s", exc)
        return False
    except Exception:  # noqa: BLE001 - any failure means "not available"
        return False


__all__ = [
    "ALLOWED_SANDBOX_RUNTIMES",
    "DEFAULT_ALLOWED_IMAGE_PREFIXES",
    "DEFAULT_SECCOMP_PROFILE_RELPATH",
    "MAX_MEMORY_MB",
    "MAX_TIMEOUT_SECONDS",
    "MIN_MEMORY_MB",
    "SANDBOX_BUILD_DIR",
    "SANDBOX_SECURITY_FLAGS",
    "SandboxResult",
    "_COMPOSE_MEM_RE",
    "_ENV_KEY_RE",
    "_FALSY_ENV_VALUES",
    "_FORBIDDEN_HOST_MOUNT_PREFIXES",
    "_PRESENT_IMAGES",
    "_SANDBOX_IMAGE_REF_RE",
    "_TRUTHY_ENV_VALUES",
    "_allowed_sandbox_image_prefixes",
    "_cleanup_sandbox_process_and_container",
    "_docker_quiet",
    "_make_workspace_readable",
    "_normalize_and_contain",
    "_parse_mem_limit_mb",
    "_validate_rqca_compose_file",
    "build_sandbox_args",
    "check_docker_available",
    "clamp_memory_mb",
    "clamp_timeout",
    "configured_sandbox_runtime",
    "configured_seccomp_profile",
    "daemon_deps_path",
    "daemon_workspace_path",
    "default_seccomp_profile_path",
    "ensure_sandbox_image",
    "result_from_payload",
    "run_compose_in_sandbox",
    "run_in_sandbox",
    "run_in_sandbox_local",
    "run_in_sandbox_remote",
    "sandbox_executor_url",
    "validate_docker_bin",
    "validate_sandbox_base_image",
    "validate_sandbox_runtime",
    "validate_seccomp_profile",
    "workspace_root",
]
