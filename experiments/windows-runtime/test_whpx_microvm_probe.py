"""Tests for Phase 01.2 & 01.4 WHPX vertical slice and Linux guest harness."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

_DIR = Path(__file__).resolve().parent
if str(_DIR) not in sys.path:
    sys.path.insert(0, str(_DIR))

import linux_guest_slice as lgs  # noqa: E402
import whpx_microvm_probe as whpx  # noqa: E402

WHPX_AVAILABLE = whpx.is_whpx_present()


# ---------------------------------------------------------------------------
# Tier 1 live WHPX hardware execution tests
# ---------------------------------------------------------------------------


def test_whpx_struct_sizes_match_sdk_headers() -> None:
    sizes = whpx.verify_struct_sizes()
    assert sizes["WHV_X64_SEGMENT_REGISTER"] == 16
    assert sizes["WHV_REGISTER_VALUE"] == 16
    assert sizes["WHV_PARTITION_PROPERTY"] == 32
    assert sizes["WHV_VP_EXIT_CONTEXT"] == 40
    assert sizes["WHV_RUN_VP_EXIT_CONTEXT"] == 224


@pytest.mark.skipif(not WHPX_AVAILABLE, reason="WHvGetCapability(HypervisorPresent) != 1")
def test_whpx_live_pass_ok_hlt() -> None:
    api = whpx.WhpxApi()
    res = whpx.run_pass_test(api)
    assert res["passed"] is True, res
    assert res["output_ascii"] == "OK"
    assert res["exit_reason"] == "halt"
    assert res["exit_reason_code"] == "0x0008"
    assert res["teardown_clean"] is True


@pytest.mark.skipif(not WHPX_AVAILABLE, reason="WHvGetCapability(HypervisorPresent) != 1")
def test_whpx_live_fail_err_ud2() -> None:
    api = whpx.WhpxApi()
    caps = api.query_capabilities()
    res = whpx.run_fail_test(api, ud_supported=bool(caps["ud_exception_exit_supported"]))
    assert res["passed"] is True, res
    assert res["output_ascii"] == "ERR"
    assert res["sentinel_matched"] is True
    assert res["guest_exit_nonzero"] is True
    assert res["host_impact"] == "none"
    assert res["teardown_clean"] is True
    assert res["failure_classification"] in {
        "invalid_opcode_exception_exit",
        "unrecoverable_exception_triple_fault",
    }


@pytest.mark.skipif(not WHPX_AVAILABLE, reason="WHvGetCapability(HypervisorPresent) != 1")
def test_whpx_live_cancel_within_1s() -> None:
    api = whpx.WhpxApi()
    res = whpx.run_cancel_test(api, cancel_delay_ms=200, threshold_ms=1000.0)
    assert res["passed"] is True, res
    assert res["cancel_requested"] is True
    assert res["exit_reason"] == "canceled"
    assert res["exit_reason_code"] == "0x2001"
    assert res["cancel_latency_ms"] is not None
    assert res["cancel_latency_ms"] <= 1000.0
    assert res["teardown_clean"] is True


@pytest.mark.skipif(not WHPX_AVAILABLE, reason="WHvGetCapability(HypervisorPresent) != 1")
def test_whpx_live_cold_start_benchmark_5x() -> None:
    api = whpx.WhpxApi()
    res = whpx.run_cold_start_benchmark(api, iterations=5)
    assert res["passed"] is True, res
    assert res["iterations"] == 5
    assert len(res["samples_ms"]) == 5
    assert res["min_ms"] <= res["median_ms"] <= res["max_ms"]
    assert all(c["teardown_clean"] for c in res["cycles"])


# ---------------------------------------------------------------------------
# Tier 2 Linux glibc dual-guest contract unit tests
# ---------------------------------------------------------------------------


def test_dual_guest_contract_defaults_valid() -> None:
    contract = lgs.DualGuestSliceContract()
    contract.validate()
    assert contract.job_vm.nic_mode == "none"
    assert contract.job_vm.input_mount_readonly is True
    assert contract.job_vm.max_output_bytes == 4 * 1024 * 1024
    assert contract.host_docker_required is False
    assert contract.host_wsl_required is False


def test_job_vm_rejects_non_zero_nic() -> None:
    bad = lgs.JobVmSpec(nic_mode="user")
    with pytest.raises(lgs.ContractViolationError, match="zero-NIC"):
        bad.validate()


def test_job_vm_rejects_tcp_rpc_transport() -> None:
    bad = lgs.JobVmSpec(rpc_transport="tcp")
    with pytest.raises(lgs.ContractViolationError, match="non-TCP"):
        bad.validate()


def test_guest_spec_rejects_alpine_musl() -> None:
    bad_alpine = lgs.GuestImageSpec(os_family="alpine-3.20", libc_abi="musl")
    with pytest.raises(lgs.ContractViolationError, match="glibc"):
        bad_alpine.validate()


def test_job_vm_rejects_missing_disk_disposal() -> None:
    bad = lgs.JobVmSpec(dispose_disk_on_cancel=False)
    with pytest.raises(lgs.ContractViolationError, match="disk disposal"):
        bad.validate()


def test_rpc_frame_roundtrip_and_4mib_cap() -> None:
    encoded = lgs.encode_frame(lgs.STREAM_STDOUT, b"SLICE_OK")
    decoded = lgs.decode_frame(encoded)
    assert decoded.stream_id == lgs.STREAM_STDOUT
    assert decoded.payload == b"SLICE_OK"

    oversized = b"x" * (lgs.MAX_SANDBOX_OUTPUT_BYTES + 1)
    with pytest.raises(lgs.FrameTooLargeError):
        lgs.encode_frame(lgs.STREAM_STDOUT, oversized)

    # Crafted header declaring > 4 MiB must also be rejected
    bad_header = lgs.struct.pack(
        lgs.FRAME_HEADER_FORMAT, lgs.STREAM_STDERR, lgs.MAX_SANDBOX_OUTPUT_BYTES + 1
    )
    with pytest.raises(lgs.FrameTooLargeError):
        lgs.decode_frame(bad_header)

    truncated, was_truncated = lgs.truncate_pipe_output(oversized)
    assert was_truncated is True
    assert len(truncated) == lgs.MAX_SANDBOX_OUTPUT_BYTES
    assert truncated.endswith(lgs.TRUNCATION_MARKER)


def test_qemu_command_enforces_whpx_and_nic_none() -> None:
    spec = lgs.JobVmSpec()
    args = lgs.build_qemu_whpx_job_args(spec)
    assert "-accel" in args and args[args.index("-accel") + 1] == "whpx"
    assert "-nic" in args and args[args.index("-nic") + 1] == "none"
    assert "-no-reboot" in args
    assert "readonly=on" in " ".join(args)
    assert "virtserialport" in " ".join(args)


def test_disposable_disk_tracker_guarantees_disposal_and_retry(tmp_path: Path) -> None:
    tracker = lgs.DisposableDiskTracker(tmp_path)
    disk_pass = tmp_path / "job-pass.qcow2"
    disk_pass.write_bytes(b"diff-data")
    tracker.register(disk_pass)
    rec_pass = tracker.dispose(disk_pass, outcome="pass")
    assert rec_pass["deleted"] is True
    assert rec_pass["exists_after"] is False
    assert tracker.active_count == 0

    disk_cancel = tmp_path / "job-cancel.qcow2"
    disk_cancel.write_bytes(b"diff-data")
    tracker.register(disk_cancel)

    # Simulate transient Defender ERROR_SHARING_VIOLATION (winerror=32) on first unlink
    real_unlink = Path.unlink
    calls = {"n": 0}

    def flaky_unlink(self: Path, missing_ok: bool = False) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            err = PermissionError("sharing violation")
            err.winerror = lgs.ERROR_SHARING_VIOLATION  # type: ignore[attr-defined]
            raise err
        real_unlink(self, missing_ok=missing_ok)

    with patch.object(Path, "unlink", flaky_unlink):
        rec_cancel = tracker.dispose(disk_cancel, outcome="cancel", base_delay_s=0.001)
    assert rec_cancel["deleted"] is True
    assert rec_cancel["attempts"] == 2
    assert tracker.active_count == 0


def test_tier2_status_honestly_blocked_when_assets_missing(tmp_path: Path) -> None:
    with (
        patch.object(lgs.shutil, "which", return_value=None),
        patch.object(lgs, "DEFAULT_PROGRAM_FILES_QEMU", tmp_path / "missing-qemu.exe"),
    ):
        status = lgs.evaluate_tier2_status(cache_dir=tmp_path / "empty-cache")
    assert status["tier2_status"] == "blocked_portable_vmm_not_staged"
    assert status["fake_substitute_used"] is False
    assert status["docker_used"] is False
    assert status["wsl_used"] is False
    assert status["host_python_substituted_for_guest"] is False
    assert status["uac_invoked"] is False
    assert status["installer_executed"] is False
    assert status["contract_validation"]["passed"] is True
    assert status["blocked_reason"]


def test_tier2_pack_job_disk_and_parse_exit_code(tmp_path: Path) -> None:
    disk = tmp_path / "job.raw"
    lgs._pack_job_disk("print('HI')\n", disk)
    raw = disk.read_bytes()
    assert len(raw) >= 65536
    assert len(raw) % 512 == 0
    assert raw.startswith(b"0000000012\nprint('HI')\n")
    assert lgs._parse_guest_exit_code("hello\n__TF_GUEST_EXIT__=42\n") == 42
    assert lgs._parse_guest_exit_code("hello\n__TF_GUEST_EXIT__=0\n") == 0
    assert lgs._parse_guest_exit_code("no footer here") is None


def test_tier2_live_qemu_args_enforce_whpx_and_zero_nic(tmp_path: Path) -> None:
    args = lgs._build_live_qemu_args(
        tmp_path / "qemu-system-x86_64.exe",
        kernel_path=tmp_path / "vmlinuz",
        initramfs_path=tmp_path / "initrd.img",
        rootfs_path=tmp_path / "rootfs.squashfs",
        job_disk_path=tmp_path / "job.raw",
        cpu_model="max",
    )
    assert "-accel" in args and args[args.index("-accel") + 1] == "whpx"
    assert "-nic" in args and args[args.index("-nic") + 1] == "none"
    assert "-no-reboot" in args
    assert "readonly=on" in " ".join(args)


@pytest.mark.skipif(
    not lgs.detect_local_tier2_assets()["all_ready"],
    reason="Local QEMU + pinned Debian 12 guest assets not staged in .cache/",
)
def test_tier2_live_debian12_whpx_slice() -> None:
    result = lgs.run_tier2_whpx_slice(iterations=5)
    assert result["tier2_status"] == "PASS", result
    assert result["docker_used_at_runtime"] is False
    assert result["wsl_used_at_runtime"] is False
    assert result["fixtures"]["pass_python"]["guest_probe"]["libc"][0] == "glibc"
    assert result["fixtures"]["pass_python"]["guest_probe"]["net_ifaces"] == ["lo"]
    assert result["fixtures"]["fail_python"]["guest_exit_code"] == 42
    assert result["fixtures"]["cancel_long_python"]["canceled"] is True
    assert result["fixtures"]["cancel_long_python"]["cancel_latency_ms"] < 1000.0
    assert result["disk_disposal"]["active_remaining"] == 0
