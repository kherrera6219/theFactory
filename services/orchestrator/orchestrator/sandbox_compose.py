"""Local ``docker compose`` execution helper for multi-container RQCA runs.

Separated from ``sandbox_exec.py`` to keep the core single-container sandbox
module focused and compact. Never invokes ``docker run``; all single-container
executions stay exclusively inside ``sandbox_exec.py``.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from .sandbox_validators import (
    _validate_rqca_compose_file,
    clamp_memory_mb,
    clamp_timeout,
    validate_docker_bin,
)

LOGGER = logging.getLogger(__name__)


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
    docker_args = [
        safe_bin,
        "compose",
        "-f",
        compose_path,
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
                LOGGER.debug(
                    "sandbox compose process kill failed on cancellation (%s): %s",
                    compose_path,
                    exc,
                )
            try:
                await asyncio.wait_for(proc.communicate(), timeout=5.0)
            except Exception as exc:  # noqa: BLE001 - best effort cleanup only
                LOGGER.debug(
                    "sandbox compose process reap failed on cancellation (%s): %s",
                    compose_path,
                    exc,
                )
            raise
        except TimeoutError:
            proc.kill()
            try:
                await asyncio.wait_for(proc.communicate(), timeout=5.0)
            except Exception as exc:  # noqa: BLE001 - best effort cleanup only
                LOGGER.debug(
                    "sandbox compose process reap failed after timeout (%s): %s",
                    compose_path,
                    exc,
                )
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
                safe_bin,
                "compose",
                "-f",
                compose_path,
                "down",
                "--remove-orphans",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                await asyncio.wait_for(teardown.wait(), timeout=30.0)
            except Exception as exc:  # noqa: BLE001 - best effort cleanup only
                LOGGER.debug(
                    "sandbox compose teardown wait failed (%s): %s",
                    compose_path,
                    exc,
                )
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
