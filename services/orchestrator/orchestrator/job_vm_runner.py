"""Bridge helpers between the Python orchestrator and the Rust Job VM supervisor.

Provides capability probing without requiring Docker (never silently falling back
to host execution), bounded ``4 MiB`` output stream truncation matching
``sandbox_exec.py``, and strict ``subprocess.run`` wrappers (list argv,
``shell=False``, bounded timeouts) for supervisor validation, quarantine
extraction, and orphan reconciliation.
"""

from __future__ import annotations

import ctypes
import json
import math
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .job_vm_contract import (
    MAX_JOB_OUTPUT_BYTES,
    JobDescriptor,
    validate_job_descriptor,
)

TRUNCATION_MARKER = b"\n[sandbox output truncated at 4 MiB]\n"
DEFAULT_BRIDGE_TIMEOUT_SECONDS = 30.0
DEFAULT_PROBE_TIMEOUT_SECONDS = 10.0
_DEFAULT_PROGRAM_FILES_QEMU = Path(r"C:\Program Files\qemu\qemu-system-x86_64.exe")
_GUEST_ASSET_FILES: tuple[str, ...] = (
    "vmlinuz-debian12-bookworm",
    "initramfs-debian12-bookworm.img",
    "debian12-bookworm-slim.squashfs",
    "SHA256SUMS",
)


class JobVmExecutionError(RuntimeError):
    """Raised when a supervisor bridge call or capability check fails closed."""


@dataclass(frozen=True, slots=True)
class RunnerCapabilities:
    """Measured local Job VM capability snapshot (no Docker required)."""

    supervisor_available: bool
    supervisor_path: str | None
    whpx_present: bool
    qemu_available: bool
    qemu_path: str | None
    guest_assets_ready: bool
    backend: str
    reason: str
    raw_probe: dict[str, Any] | None = None

    @property
    def ready(self) -> bool:
        """True only when a real hardware-isolated VM backend is available."""
        return self.supervisor_available or (
            self.whpx_present and self.qemu_available and self.guest_assets_ready
        )


def truncate_output_stream(
    data: bytes,
    max_bytes: int = MAX_JOB_OUTPUT_BYTES,
) -> tuple[bytes, bool]:
    """Bound stdout/stderr bytes to ``max_bytes`` with the standard truncation marker."""
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int):
        raise JobVmExecutionError(f"max_bytes must be an integer, got {max_bytes!r}")
    if not (1 <= max_bytes <= MAX_JOB_OUTPUT_BYTES):
        raise JobVmExecutionError(
            f"max_bytes must be within 1..{MAX_JOB_OUTPUT_BYTES}, got {max_bytes}"
        )
    if len(data) <= max_bytes:
        return data, False
    keep = max(0, max_bytes - len(TRUNCATION_MARKER))
    return data[:keep] + TRUNCATION_MARKER[: max_bytes - keep], True


def _locate_supervisor(explicit: str | Path | None) -> Path | None:
    if explicit is not None:
        candidate = Path(explicit)
        return candidate if candidate.is_file() else None
    env_bin = os.getenv("THEFACTORY_SUPERVISOR_BIN", "").strip()
    if env_bin:
        candidate = Path(env_bin)
        return candidate if candidate.is_file() else None
    found = shutil.which("thefactory-supervisor")
    return Path(found) if found else None


def _locate_qemu() -> Path | None:
    found = shutil.which("qemu-system-x86_64")
    if found:
        return Path(found)
    if _DEFAULT_PROGRAM_FILES_QEMU.is_file():
        return _DEFAULT_PROGRAM_FILES_QEMU
    return None


def _probe_whpx_present() -> bool:
    if os.name != "nt":
        return False
    win_dll = getattr(ctypes, "WinDLL", None)
    if win_dll is None:
        return False
    try:
        whv = win_dll("WinHvPlatform.dll")
        present = ctypes.c_int(0)
        written = ctypes.c_uint32(0)
        hr = whv.WHvGetCapability(
            0,  # WHvCapabilityCodeHypervisorPresent
            ctypes.byref(present),
            ctypes.sizeof(present),
            ctypes.byref(written),
        )
        return hr == 0 and bool(present.value)
    except (OSError, AttributeError):
        return False


def _default_guest_cache_dir() -> Path:
    return (
        Path(__file__).resolve().parents[3]
        / "experiments"
        / "windows-runtime"
        / ".cache"
        / "guest"
    )


def _check_guest_assets(guest_dir: Path | None) -> bool:
    root = guest_dir if guest_dir is not None else _default_guest_cache_dir()
    for name in _GUEST_ASSET_FILES:
        asset = root / name
        if asset.is_symlink() or not asset.is_file():
            return False
        try:
            if asset.stat().st_size <= 0:
                return False
        except OSError:
            return False
    return True


def _run_supervisor_json(
    argv: list[str],
    *,
    timeout_s: float,
    action: str,
) -> dict[str, Any]:
    if (
        isinstance(timeout_s, bool)
        or not isinstance(timeout_s, (int, float))
        or not math.isfinite(timeout_s)
        or timeout_s <= 0
    ):
        raise JobVmExecutionError(f"{action} timeout must be a finite number > 0, got {timeout_s!r}")
    try:
        completed = subprocess.run(  # noqa: S603 - strict list argv, shell=False
            argv,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise JobVmExecutionError(f"{action} timed out after {timeout_s}s") from exc
    except OSError as exc:
        raise JobVmExecutionError(f"{action} failed to launch supervisor: {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()[:400]
        raise JobVmExecutionError(
            f"{action} failed with exit code {completed.returncode}: {detail}"
        )
    raw = completed.stdout.strip()
    if not raw:
        raise JobVmExecutionError(f"{action} returned empty stdout")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise JobVmExecutionError(f"{action} returned invalid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise JobVmExecutionError(f"{action} returned non-object JSON payload")
    return parsed


def verify_runner_capabilities(
    *,
    supervisor_bin: str | Path | None = None,
    guest_cache_dir: Path | None = None,
    probe_timeout_s: float = DEFAULT_PROBE_TIMEOUT_SECONDS,
) -> RunnerCapabilities:
    """Probe local supervisor or WHPX+QEMU readiness without falling back to host exec."""
    sup_path = _locate_supervisor(supervisor_bin)
    raw_probe: dict[str, Any] | None = None
    sup_ok = False
    sup_err = ""
    if sup_path is not None:
        try:
            raw_probe = _run_supervisor_json(
                [str(sup_path), "--probe-json"],
                timeout_s=probe_timeout_s,
                action="supervisor probe",
            )
            if raw_probe.get("status") == "ok" and raw_probe.get("error_code") == "none":
                sup_ok = True
            else:
                sup_err = "supervisor probe did not report status == 'ok' and error_code == 'none'"
        except JobVmExecutionError as exc:
            sup_err = str(exc)

    probe_snapshot = raw_probe.get("probe_snapshot") if isinstance(raw_probe, dict) else None
    if isinstance(probe_snapshot, dict) and "whpx_available" in probe_snapshot:
        whpx_ok = probe_snapshot.get("whpx_available") is True
    else:
        whpx_ok = _probe_whpx_present()
    qemu_path = _locate_qemu()
    guest_ready = _check_guest_assets(guest_cache_dir)

    if sup_ok:
        backend, reason = "supervisor_vm", "thefactory-supervisor probe succeeded"
    elif whpx_ok and qemu_path is not None and guest_ready:
        backend, reason = "whpx_qemu_guest", "WHPX, QEMU, and pinned guest assets available"
    else:
        backend = "unavailable"
        reason = sup_err or (
            "No hardware-isolated Job VM backend available; host fallback is forbidden"
        )

    return RunnerCapabilities(
        supervisor_available=sup_ok,
        supervisor_path=str(sup_path) if sup_path else None,
        whpx_present=whpx_ok,
        qemu_available=qemu_path is not None,
        qemu_path=str(qemu_path) if qemu_path else None,
        guest_assets_ready=guest_ready,
        backend=backend,
        reason=reason,
        raw_probe=raw_probe,
    )


def _require_supervisor_bin(supervisor_bin: str | Path | None) -> Path:
    resolved = _locate_supervisor(supervisor_bin)
    if resolved is None:
        raise JobVmExecutionError(
            "thefactory-supervisor binary not found; refusing host execution fallback"
        )
    return resolved


def validate_job_via_supervisor(
    descriptor: JobDescriptor,
    *,
    supervisor_bin: str | Path | None = None,
    timeout_s: float = DEFAULT_BRIDGE_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Validate a descriptor locally and via ``thefactory-supervisor --validate-job``."""
    validate_job_descriptor(descriptor)
    sup_path = _require_supervisor_bin(supervisor_bin)
    fd, tmp_name = tempfile.mkstemp(prefix="tf-job-contract-", suffix=".json")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(descriptor.to_schema_dict(), handle, indent=2, sort_keys=True)
        return _run_supervisor_json(
            [str(sup_path), "--validate-job", str(tmp_path)],
            timeout_s=timeout_s,
            action="validate-job",
        )
    finally:
        tmp_path.unlink(missing_ok=True)


def extract_quarantine_via_supervisor(
    tar_path: str | Path,
    dest_dir: str | Path,
    *,
    supervisor_bin: str | Path | None = None,
    timeout_s: float = DEFAULT_BRIDGE_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Extract an output archive safely via ``thefactory-supervisor --extract-quarantine``."""
    sup_path = _require_supervisor_bin(supervisor_bin)
    tar_file = Path(tar_path)
    if tar_file.is_symlink() or not tar_file.is_file():
        raise JobVmExecutionError(f"Quarantine tar path is missing or a symlink: {tar_file}")
    dest_path = Path(dest_dir)
    if dest_path.is_symlink():
        raise JobVmExecutionError(f"Quarantine destination directory must not be a symlink: {dest_path}")
    return _run_supervisor_json(
        [str(sup_path), "--extract-quarantine", str(tar_file), str(dest_path)],
        timeout_s=timeout_s,
        action="extract-quarantine",
    )


def reconcile_orphans_via_supervisor(
    staging_dir: str | Path,
    *,
    supervisor_bin: str | Path | None = None,
    timeout_s: float = DEFAULT_BRIDGE_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Reap orphaned Job VM staging dirs via ``thefactory-supervisor --reconcile-orphans``."""
    sup_path = _require_supervisor_bin(supervisor_bin)
    root = Path(staging_dir)
    if root.is_symlink() or not root.is_dir():
        raise JobVmExecutionError(f"Staging directory is missing or a symlink: {root}")
    return _run_supervisor_json(
        [str(sup_path), "--reconcile-orphans", str(root)],
        timeout_s=timeout_s,
        action="reconcile-orphans",
    )


__all__ = [
    "DEFAULT_BRIDGE_TIMEOUT_SECONDS",
    "DEFAULT_PROBE_TIMEOUT_SECONDS",
    "JobVmExecutionError",
    "RunnerCapabilities",
    "TRUNCATION_MARKER",
    "extract_quarantine_via_supervisor",
    "reconcile_orphans_via_supervisor",
    "truncate_output_stream",
    "validate_job_via_supervisor",
    "verify_runner_capabilities",
]
