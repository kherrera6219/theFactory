"""Tier 2 Linux glibc dual-guest vertical slice contract harness (Phase 01.2).

Defines and validates the Phase 01.2 dual-guest contract:

- **Trusted Service VM** (signed Debian 12 Bookworm / Ubuntu 24.04 ``glibc``).
- **Disposable Job VM** (separate guest, ``-nic none`` zero-NIC isolation,
  read-only input mount, bounded ``64 MiB`` executable ``/tmp`` scratch,
  non-TCP framed RPC with ``4 MiB`` per-pipe cap, hard timeout ``1..60s``,
  and guaranteed disk disposal with bounded ``ERROR_SHARING_VIOLATION`` retry).

Read-only staging check: if a portable, zero-UAC Windows VMM (e.g. extracted
QEMU with ``-accel whpx``) and SHA-256-pinned Debian ``glibc`` kernel/initramfs
are not staged locally in ``experiments/windows-runtime/.cache/``, this module
honestly reports ``tier2_status = "blocked_portable_vmm_not_staged"`` and NEVER
runs installers, elevates via UAC, or fakes a Linux guest using Docker, WSL, or
host Python.
"""

from __future__ import annotations

import hashlib
import shutil
import struct
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Phase 01.2 / 04 parity constants
# ---------------------------------------------------------------------------

# Matches services/orchestrator/orchestrator/sandbox_exec.py:98
MAX_SANDBOX_OUTPUT_BYTES = 4 * 1024 * 1024  # 4 MiB per pipe
TRUNCATION_MARKER = b"\n[sandbox output truncated at 4 MiB]\n"

ALLOWED_GUEST_OS_FAMILIES: tuple[str, ...] = (
    "debian-12-bookworm-slim",
    "ubuntu-24.04-minimal",
)
DISALLOWED_GUEST_OS_TOKENS: tuple[str, ...] = ("alpine", "musl")

REQUIRED_KERNEL_CONFIGS: tuple[str, ...] = (
    "CONFIG_CGROUPS",
    "CONFIG_TIME_NS",
    "CONFIG_SECCOMP",
    "CONFIG_VSOCK",
)

# Non-TCP host<->guest RPC control transports (GAP-13)
ALLOWED_RPC_TRANSPORTS: tuple[str, ...] = (
    "virtio-serial",
    "virtio-vsock",
    "af_hyperv",
    "named-pipe",
)

ALLOWED_BASE_DISK_FORMATS: tuple[str, ...] = (
    "squashfs+dm-verity",
    "readonly_vhdx",
)

MAX_TMPFS_BYTES = 64 * 1024 * 1024  # 64 MiB bounded executable /tmp
MIN_JOB_TIMEOUT_SECONDS = 1
MAX_JOB_TIMEOUT_SECONDS = 60
ERROR_SHARING_VIOLATION = 32

# Framing header: 1-byte stream ID + 4-byte big-endian payload length
FRAME_HEADER_FORMAT = ">BI"
FRAME_HEADER_SIZE = struct.calcsize(FRAME_HEADER_FORMAT)

STREAM_CONTROL = 0x01
STREAM_STDOUT = 0x02
STREAM_STDERR = 0x03
STREAM_CANCEL = 0x04
STREAM_RESULT = 0x05
VALID_STREAMS: frozenset[int] = frozenset({
    STREAM_CONTROL,
    STREAM_STDOUT,
    STREAM_STDERR,
    STREAM_CANCEL,
    STREAM_RESULT,
})

OFFICIAL_QEMU_WIN64_URL = "https://qemu.weilnetz.de/w64/"
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent / ".cache"

EXPECTED_CACHE_ARTIFACTS: dict[str, str] = {
    "qemu_exe": "qemu/qemu-system-x86_64.exe",
    "kernel": "guest/vmlinuz-debian12-bookworm",
    "initramfs": "guest/initramfs-debian12-bookworm.img",
    "rootfs": "guest/debian12-bookworm-slim.squashfs",
    "sha256_manifest": "guest/SHA256SUMS",
}


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class ContractViolationError(ValueError):
    """Raised when a dual-guest security or parity contract is violated."""


class FrameTooLargeError(ValueError):
    """Raised when an RPC frame exceeds the 4 MiB hard cap."""


class FrameProtocolError(ValueError):
    """Raised when an RPC frame is malformed or truncated."""


# ---------------------------------------------------------------------------
# Framed non-TCP RPC helpers (4 MiB hard cap per pipe)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RpcFrame:
    stream_id: int
    payload: bytes


def encode_frame(
    stream_id: int,
    payload: bytes,
    *,
    max_bytes: int = MAX_SANDBOX_OUTPUT_BYTES,
) -> bytes:
    """Encode a non-TCP length-prefixed frame enforcing ``max_bytes``."""
    if stream_id not in VALID_STREAMS:
        raise FrameProtocolError(f"Unknown RPC stream id: {stream_id}")
    if max_bytes <= 0 or max_bytes > MAX_SANDBOX_OUTPUT_BYTES:
        raise ContractViolationError(
            f"max_bytes must be within 1..{MAX_SANDBOX_OUTPUT_BYTES}"
        )
    if len(payload) > max_bytes:
        raise FrameTooLargeError(
            f"Frame payload {len(payload)} bytes exceeds cap of {max_bytes} bytes"
        )
    return struct.pack(FRAME_HEADER_FORMAT, stream_id, len(payload)) + payload


def decode_frame(
    data: bytes,
    *,
    max_bytes: int = MAX_SANDBOX_OUTPUT_BYTES,
) -> RpcFrame:
    """Decode and validate a single length-prefixed frame."""
    if len(data) < FRAME_HEADER_SIZE:
        raise FrameProtocolError(
            f"Truncated frame header: got {len(data)} bytes, need {FRAME_HEADER_SIZE}"
        )
    stream_id, length = struct.unpack(FRAME_HEADER_FORMAT, data[:FRAME_HEADER_SIZE])
    if stream_id not in VALID_STREAMS:
        raise FrameProtocolError(f"Unknown RPC stream id: {stream_id}")
    if max_bytes <= 0 or max_bytes > MAX_SANDBOX_OUTPUT_BYTES:
        raise ContractViolationError(
            f"max_bytes must be within 1..{MAX_SANDBOX_OUTPUT_BYTES}"
        )
    if length > max_bytes:
        raise FrameTooLargeError(
            f"Declared frame length {length} bytes exceeds cap of {max_bytes} bytes"
        )
    expected_total = FRAME_HEADER_SIZE + length
    if len(data) != expected_total:
        raise FrameProtocolError(
            f"Frame length mismatch: header declares {length} bytes, got {len(data) - FRAME_HEADER_SIZE}"
        )
    return RpcFrame(stream_id=stream_id, payload=data[FRAME_HEADER_SIZE:])


def truncate_pipe_output(
    raw: bytes,
    *,
    max_bytes: int = MAX_SANDBOX_OUTPUT_BYTES,
) -> tuple[bytes, bool]:
    """Bound stdout/stderr bytes to ``max_bytes`` with truncation marker."""
    if max_bytes <= 0 or max_bytes > MAX_SANDBOX_OUTPUT_BYTES:
        raise ContractViolationError(
            f"max_bytes must be within 1..{MAX_SANDBOX_OUTPUT_BYTES}"
        )
    if len(raw) <= max_bytes:
        return raw, False
    keep = max(0, max_bytes - len(TRUNCATION_MARKER))
    return raw[:keep] + TRUNCATION_MARKER[: max_bytes - keep], True


# ---------------------------------------------------------------------------
# Dual-guest specifications (GAP-12, GAP-13, GAP-14, GAP-15)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GuestImageSpec:
    os_family: str = "debian-12-bookworm-slim"
    libc_abi: str = "glibc"
    boot_mode: str = "direct_kernel"
    base_disk_format: str = "squashfs+dm-verity"
    diff_disk_enabled: bool = True
    kernel_sha256: str = "PENDING_PIN"
    required_kernel_configs: tuple[str, ...] = REQUIRED_KERNEL_CONFIGS
    cve_patch_sla_days: int = 14
    gplv2_source_offer: str = "corresponding_source_tarball_or_3yr_written_offer"

    def validate(self) -> None:
        lower = self.os_family.lower()
        for bad in DISALLOWED_GUEST_OS_TOKENS:
            if bad in lower or bad in self.libc_abi.lower():
                raise ContractViolationError(
                    f"Disallowed musl/Alpine guest ({self.os_family}/{self.libc_abi}); "
                    "GAP-12 requires glibc (Debian 12 Slim or Ubuntu 24.04 minimal)."
                )
        if self.os_family not in ALLOWED_GUEST_OS_FAMILIES:
            raise ContractViolationError(
                f"Guest OS {self.os_family!r} not in {ALLOWED_GUEST_OS_FAMILIES}"
            )
        if self.libc_abi != "glibc":
            raise ContractViolationError(f"Guest libc must be 'glibc', got {self.libc_abi!r}")
        if self.boot_mode != "direct_kernel":
            raise ContractViolationError(
                f"Preferred boot mode is 'direct_kernel', got {self.boot_mode!r}"
            )
        if self.base_disk_format not in ALLOWED_BASE_DISK_FORMATS:
            raise ContractViolationError(
                f"Base disk format {self.base_disk_format!r} not in {ALLOWED_BASE_DISK_FORMATS}"
            )
        missing_cfgs = set(REQUIRED_KERNEL_CONFIGS) - set(self.required_kernel_configs)
        if missing_cfgs:
            raise ContractViolationError(f"Missing required kernel CONFIG_*: {sorted(missing_cfgs)}")


@dataclass(frozen=True)
class TrustedServiceVmSpec:
    role: str = "trusted_service_vm"
    guest_spec: GuestImageSpec = field(default_factory=GuestImageSpec)
    rpc_transport: str = "virtio-serial"
    signed_image_required: bool = True
    memory_mb: int = 4096
    max_output_bytes: int = MAX_SANDBOX_OUTPUT_BYTES
    profile: str = "company-lite"

    def validate(self) -> None:
        self.guest_spec.validate()
        if self.rpc_transport not in ALLOWED_RPC_TRANSPORTS:
            raise ContractViolationError(
                f"TCP/disallowed RPC transport {self.rpc_transport!r}; "
                f"must be one of {ALLOWED_RPC_TRANSPORTS}"
            )
        if not self.signed_image_required:
            raise ContractViolationError("Trusted Service VM image must require signing")
        if self.max_output_bytes <= 0 or self.max_output_bytes > MAX_SANDBOX_OUTPUT_BYTES:
            raise ContractViolationError(
                f"max_output_bytes must be within 1..{MAX_SANDBOX_OUTPUT_BYTES}"
            )


@dataclass(frozen=True)
class JobVmSpec:
    role: str = "disposable_job_vm"
    guest_spec: GuestImageSpec = field(default_factory=GuestImageSpec)
    nic_mode: str = "none"
    rpc_transport: str = "virtio-serial"
    input_mount_readonly: bool = True
    staging_mode: str = "bounded_tar_over_transport"
    tmpfs_size_bytes: int = MAX_TMPFS_BYTES
    tmpfs_exec: bool = True
    max_output_bytes: int = MAX_SANDBOX_OUTPUT_BYTES
    timeout_seconds: int = 30
    memory_mb: int = 512
    dispose_disk_on_exit: bool = True
    dispose_disk_on_cancel: bool = True

    def validate(self) -> None:
        self.guest_spec.validate()
        if self.nic_mode != "none":
            raise ContractViolationError(
                f"Job VM must enforce zero-NIC isolation (nic_mode='none'), got {self.nic_mode!r}"
            )
        if self.rpc_transport not in ALLOWED_RPC_TRANSPORTS:
            raise ContractViolationError(
                f"Job VM RPC transport {self.rpc_transport!r} must be non-TCP: {ALLOWED_RPC_TRANSPORTS}"
            )
        if not self.input_mount_readonly:
            raise ContractViolationError("Job VM input mount must be read-only")
        if self.tmpfs_size_bytes <= 0 or self.tmpfs_size_bytes > MAX_TMPFS_BYTES:
            raise ContractViolationError(
                f"Job VM /tmp size must be within 1..{MAX_TMPFS_BYTES} bytes"
            )
        if not self.tmpfs_exec:
            raise ContractViolationError("Job VM /tmp must allow exec for compiled languages")
        if self.max_output_bytes <= 0 or self.max_output_bytes > MAX_SANDBOX_OUTPUT_BYTES:
            raise ContractViolationError(
                f"Job VM max_output_bytes must be within 1..{MAX_SANDBOX_OUTPUT_BYTES}"
            )
        if not (MIN_JOB_TIMEOUT_SECONDS <= self.timeout_seconds <= MAX_JOB_TIMEOUT_SECONDS):
            raise ContractViolationError(
                f"Job VM timeout_seconds must be within "
                f"{MIN_JOB_TIMEOUT_SECONDS}..{MAX_JOB_TIMEOUT_SECONDS}"
            )
        if not self.dispose_disk_on_exit or not self.dispose_disk_on_cancel:
            raise ContractViolationError(
                "Job VM must guarantee full disk disposal on both exit and cancel"
            )


@dataclass(frozen=True)
class FixtureSpec:
    fixture_id: str
    code: str
    expected_exit: str
    expected_stdout_contains: str


DEFAULT_FIXTURES: tuple[FixtureSpec, ...] = (
    FixtureSpec(
        fixture_id="pass_python",
        code="print('SLICE_OK')",
        expected_exit="zero",
        expected_stdout_contains="SLICE_OK",
    ),
    FixtureSpec(
        fixture_id="fail_python",
        code="import sys; print('SLICE_ERR', file=sys.stderr); sys.exit(42)",
        expected_exit="nonzero",
        expected_stdout_contains="",
    ),
    FixtureSpec(
        fixture_id="cancel_long_python",
        code="import time\nwhile True:\n    time.sleep(0.1)\n",
        expected_exit="canceled",
        expected_stdout_contains="",
    ),
)


@dataclass(frozen=True)
class DualGuestSliceContract:
    service_vm: TrustedServiceVmSpec = field(default_factory=TrustedServiceVmSpec)
    job_vm: JobVmSpec = field(default_factory=JobVmSpec)
    fixtures: tuple[FixtureSpec, ...] = DEFAULT_FIXTURES
    host_docker_required: bool = False
    host_wsl_required: bool = False
    host_toolchain_required: bool = False
    defender_realtime_required_on: bool = True
    benchmark_iterations: int = 5

    def validate(self) -> None:
        self.service_vm.validate()
        self.job_vm.validate()
        if self.host_docker_required or self.host_wsl_required or self.host_toolchain_required:
            raise ContractViolationError(
                "Dual-guest slice must not require host Docker, WSL, or toolchain"
            )
        if self.benchmark_iterations < 5:
            raise ContractViolationError("Phase 01.4 requires at least 5 cold-start runs")
        if self.service_vm.role == self.job_vm.role:
            raise ContractViolationError("Service VM and Job VM must be separate guest roles")


def build_qemu_whpx_job_args(
    spec: JobVmSpec,
    *,
    kernel_path: str = "guest/vmlinuz-debian12-bookworm",
    initramfs_path: str = "guest/initramfs-debian12-bookworm.img",
    base_disk_path: str = "guest/debian12-bookworm-slim.squashfs",
    scratch_disk_path: str = "scratch/job-diff.qcow2",
    serial_pipe_name: str = "thefactory-job-rpc",
) -> list[str]:
    """Build hardened QEMU ``-accel whpx`` arguments for a disposable Job VM."""
    spec.validate()
    return [
        "qemu-system-x86_64.exe",
        "-accel",
        "whpx",
        "-machine",
        "q35",
        "-cpu",
        "host",
        "-m",
        str(spec.memory_mb),
        "-smp",
        "1",
        "-nographic",
        "-no-reboot",
        "-nic",
        "none",
        "-kernel",
        kernel_path,
        "-initrd",
        initramfs_path,
        "-append",
        "console=ttyS0 panic=-1 quiet",
        "-drive",
        f"file={base_disk_path},if=virtio,format=raw,readonly=on",
        "-drive",
        f"file={scratch_disk_path},if=virtio,format=qcow2",
        "-device",
        "virtio-serial-pci",
        "-chardev",
        f"pipe,id=rpc0,path={serial_pipe_name}",
        "-device",
        "virtserialport,chardev=rpc0,name=org.thefactory.jobrpc.v1",
    ]


# ---------------------------------------------------------------------------
# Disposable disk tracker with Defender ERROR_SHARING_VIOLATION retry (AUD-02)
# ---------------------------------------------------------------------------


class DisposableDiskTracker:
    """Tracks per-job diff disks and guarantees disposal on exit or cancel."""

    def __init__(self, scratch_root: Path) -> None:
        self.scratch_root = scratch_root.resolve()
        self._active: set[Path] = set()
        self._disposed: list[dict[str, Any]] = []

    def register(self, disk_path: Path) -> Path:
        resolved = disk_path.resolve()
        if not resolved.is_relative_to(self.scratch_root):
            raise ContractViolationError(
                "Disposable disk must reside inside the configured scratch directory"
            )
        self._active.add(resolved)
        return resolved

    def dispose(
        self,
        disk_path: Path,
        *,
        outcome: str,
        max_retries: int = 5,
        base_delay_s: float = 0.05,
    ) -> dict[str, Any]:
        """Delete a tracked job disk with bounded retry on sharing violation."""
        if outcome not in {"pass", "fail", "cancel"}:
            raise ContractViolationError(f"Invalid disposal outcome: {outcome!r}")
        resolved = disk_path.resolve()
        if resolved not in self._active:
            raise ContractViolationError("Attempted to dispose an untracked disk path")

        attempts = 0
        last_error: str | None = None
        deleted = False

        if not resolved.exists():
            deleted = True
            attempts = 1
        else:
            for attempt in range(1, max_retries + 1):
                attempts = attempt
                try:
                    resolved.unlink()
                    deleted = True
                    last_error = None
                    break
                except OSError as exc:
                    winerror = getattr(exc, "winerror", None)
                    last_error = f"errno={exc.errno},winerror={winerror}"
                    if winerror == ERROR_SHARING_VIOLATION and attempt < max_retries:
                        time.sleep(base_delay_s * (2 ** (attempt - 1)))
                        continue
                    break

        record = {
            "outcome": outcome,
            "deleted": deleted,
            "attempts": attempts,
            "exists_after": resolved.exists(),
            "last_error": last_error,
        }
        if deleted:
            self._active.discard(resolved)
        self._disposed.append(record)
        return record

    @property
    def active_count(self) -> int:
        return len(self._active)

    @property
    def history(self) -> list[dict[str, Any]]:
        return list(self._disposed)


# ---------------------------------------------------------------------------
# Read-only Tier 2 staging probe (zero installers, zero UAC, zero fakes)
# ---------------------------------------------------------------------------


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_local_tier2_assets(cache_dir: Path = DEFAULT_CACHE_DIR) -> dict[str, Any]:
    """Read-only check for locally staged portable QEMU and pinned guest images."""
    found: dict[str, bool] = {}
    missing: list[str] = []

    qemu_on_path = shutil.which("qemu-system-x86_64") is not None
    cached_qemu = (cache_dir / EXPECTED_CACHE_ARTIFACTS["qemu_exe"]).is_file()
    found["qemu_whpx_binary"] = qemu_on_path or cached_qemu
    if not found["qemu_whpx_binary"]:
        missing.append("qemu-system-x86_64.exe (portable, no installer)")

    for key in ("kernel", "initramfs", "rootfs", "sha256_manifest"):
        rel = EXPECTED_CACHE_ARTIFACTS[key]
        exists = (cache_dir / rel).is_file()
        found[key] = exists
        if not exists:
            missing.append(rel)

    sha256_verified = False
    if found["sha256_manifest"] and found["kernel"] and found["initramfs"] and found["rootfs"]:
        manifest_path = cache_dir / EXPECTED_CACHE_ARTIFACTS["sha256_manifest"]
        expected_map: dict[str, str] = {}
        for line in manifest_path.read_text(encoding="utf-8").splitlines():
            parts = line.strip().split()
            if len(parts) == 2:
                expected_map[parts[1].lstrip("*")] = parts[0].lower()
        checks = []
        for key in ("kernel", "initramfs", "rootfs"):
            name = Path(EXPECTED_CACHE_ARTIFACTS[key]).name
            target = cache_dir / EXPECTED_CACHE_ARTIFACTS[key]
            checks.append(
                name in expected_map and _sha256_file(target) == expected_map[name]
            )
        sha256_verified = all(checks)

    return {
        "cache_dir_relative": "experiments/windows-runtime/.cache",
        "qemu_on_path": qemu_on_path,
        "found": found,
        "missing": missing,
        "sha256_verified": sha256_verified,
        "all_ready": found["qemu_whpx_binary"] and not missing and sha256_verified,
    }


def evaluate_tier2_status(cache_dir: Path = DEFAULT_CACHE_DIR) -> dict[str, Any]:
    """Validate dual-guest contract and report honest Tier 2 readiness status."""
    contract = DualGuestSliceContract()
    contract.validate()
    assets = detect_local_tier2_assets(cache_dir)
    qemu_preview = build_qemu_whpx_job_args(contract.job_vm)

    if assets["all_ready"]:
        tier2_status = "ready_to_run"
        blocked_reason = None
    else:
        tier2_status = "blocked_portable_vmm_not_staged"
        blocked_reason = (
            "No portable zero-UAC Windows VMM (qemu-system-x86_64.exe with -accel whpx) "
            "or SHA-256-pinned Debian 12 Bookworm glibc kernel/initramfs/rootfs is staged "
            f"in {assets['cache_dir_relative']}/. Official Windows QEMU binaries at "
            f"{OFFICIAL_QEMU_WIN64_URL} are distributed as NSIS .exe installers with "
            ".sha512 checksums (not an official portable .zip with SHA-256). "
            "Per Phase 1 rules, no installer/UAC was run and no Docker/WSL/host-Python "
            "fake substitute was used."
        )

    return {
        "tier2_status": tier2_status,
        "blocked_reason": blocked_reason,
        "fake_substitute_used": False,
        "docker_used": False,
        "wsl_used": False,
        "host_python_substituted_for_guest": False,
        "uac_invoked": False,
        "installer_executed": False,
        "assets": assets,
        "contract_validation": {
            "passed": True,
            "service_vm_os": contract.service_vm.guest_spec.os_family,
            "service_vm_libc": contract.service_vm.guest_spec.libc_abi,
            "job_vm_os": contract.job_vm.guest_spec.os_family,
            "job_vm_libc": contract.job_vm.guest_spec.libc_abi,
            "job_vm_nic_mode": contract.job_vm.nic_mode,
            "rpc_transport": contract.job_vm.rpc_transport,
            "max_output_bytes": contract.job_vm.max_output_bytes,
            "tmpfs_size_bytes": contract.job_vm.tmpfs_size_bytes,
            "input_mount_readonly": contract.job_vm.input_mount_readonly,
            "dispose_disk_on_exit": contract.job_vm.dispose_disk_on_exit,
            "dispose_disk_on_cancel": contract.job_vm.dispose_disk_on_cancel,
            "fixture_ids": [f.fixture_id for f in contract.fixtures],
            "required_kernel_configs": list(REQUIRED_KERNEL_CONFIGS),
        },
        "qemu_command_preview": qemu_preview,
        "next_steps": [
            "Stage a verified portable VMM (either a signed Rust WHPX microVM binary or "
            "QEMU extracted offline without running the NSIS installer) under "
            "experiments/windows-runtime/.cache/qemu/.",
            "Build or fetch a SHA-256-pinned Debian 12 Bookworm glibc direct-boot kernel "
            "(CONFIG_CGROUPS, CONFIG_TIME_NS, CONFIG_SECCOMP, CONFIG_VSOCK), initramfs, "
            "and read-only squashfs rootfs into experiments/windows-runtime/.cache/guest/ "
            "with a verified SHA256SUMS manifest.",
            "Run pass_python, fail_python, cancel_long_python, disk disposal, and 5x "
            "cold-start + Defender-ON I/O benchmarks before moving ADR-0001 from "
            "Provisional to Accepted (D0-Ratified).",
        ],
        "fixtures_spec": [asdict(f) for f in contract.fixtures],
    }
