"""Unit tests for experiments/windows-runtime/probe_windows_virt.py."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

_MODULE_PATH = Path(__file__).with_name("probe_windows_virt.py")
_SPEC = importlib.util.spec_from_file_location("probe_windows_virt", _MODULE_PATH)
assert _SPEC and _SPEC.loader
probe = importlib.util.module_from_spec(_SPEC)
sys.modules["probe_windows_virt"] = probe
_SPEC.loader.exec_module(probe)


def _base_security_baselines(*, pending_reboot: bool = False) -> dict[str, Any]:
    return {
        "device_guard": {
            "readable": True,
            "vbs_status": "running",
            "vbs_status_raw": 2,
            "hvci_configured": True,
            "hvci_running": True,
            "credential_guard_configured": False,
            "credential_guard_running": False,
        },
        "smart_app_control": {"readable": True, "state": "off", "raw_state": 0},
        "defender": {
            "readable": True,
            "realtime_protection_enabled": True,
            "antivirus_enabled": True,
            "am_running_mode": "Normal",
        },
        "pending_reboot": {
            "pending": pending_reboot,
            "cbs_reboot_pending": pending_reboot,
            "windows_update_reboot_required": False,
        },
        "bitlocker": {
            "readable": False,
            "admin_required": True,
            "status": "admin_required_unprivileged",
            "volume_status": None,
            "encryption_method": None,
        },
        "optional_features": {
            "readable": True,
            "features": {
                "VirtualMachinePlatform": "enabled",
                "HypervisorPlatform": "disabled",
            },
        },
    }


def _whpx_available() -> dict[str, Any]:
    return {
        "available": True,
        "status": "available",
        "dll_loaded": True,
        "capabilities": {
            "hypervisor_present": True,
            "hypervisor_present_raw": 1,
            "hypervisor_present_hresult": "0x00000000",
            "features_hex": "0x2ff",
            "features_hresult": "0x00000000",
            "extended_vm_exits_hex": "0x7fff",
            "extended_vm_exits_hresult": "0x00000000",
            "processor_vendor": "intel",
            "processor_vendor_raw": 1,
            "processor_vendor_hresult": "0x00000000",
        },
        "partition_lifecycle_test": {
            "passed": True,
            "create_hresult": "0x00000000",
            "delete_hresult": "0x00000000",
        },
    }


def _whpx_unavailable() -> dict[str, Any]:
    return {
        "available": False,
        "status": "unavailable",
        "dll_loaded": True,
        "capabilities": {
            "hypervisor_present": False,
            "hypervisor_present_raw": 0,
            "hypervisor_present_hresult": "0x00000000",
        },
        "partition_lifecycle_test": {
            "passed": False,
            "create_hresult": "0xc0351000",
            "delete_hresult": None,
        },
    }


def test_win11_home_whpx_pass_with_vbs_masked_pf_virt() -> None:
    hcs = probe.classify_hcs_result(0x8037011B)
    wmi = probe.classify_hyperv_wmi_v2(
        {"accessible": False, "error": "Invalid namespace ", "hresult": "0x80131500"}
    )
    report = probe.evaluate_host_report(
        os_info={
            "caption": "Microsoft Windows 11 Home",
            "version": "10.0.26300",
            "build_number": "26300",
            "architecture": "AMD64",
            "os_architecture": "64-bit",
            "total_ram_mb": 65254.2,
            "free_ram_mb": 30000.0,
        },
        is_admin=False,
        pf_virt_enabled=False,
        free_disk_gb=250.5,
        whpx=_whpx_available(),
        hcs=hcs,
        hyperv_wmi_v2=wmi,
        security_baselines=_base_security_baselines(pending_reboot=False),
        timestamp_utc="2027-01-01T00:00:00+00:00",
    )

    assert report["eligible"] is True
    assert report["recommended_backend"] == "whpx"
    assert report["reason"] == "ok"
    assert report["retryable"] is False
    assert report["privilege_context"]["is_admin"] is False
    assert report["privilege_context"]["bcdedit_invoked"] is False
    assert report["virtualization_firmware"]["pf_virt_firmware_enabled"] is False
    assert report["virtualization_firmware"]["authoritative_hypervisor_present"] is True
    assert report["virtualization_firmware"]["masked_by_vbs_root_partition"] is True
    assert report["backends"]["hcs"]["status"] == "access_denied"
    assert report["backends"]["hyperv_wmi_v2"]["status"] == "excluded_on_edition"
    assert report["sanitized"] is True
    assert len(report["untested_skus"]) >= 5


def test_arm64_hard_reject_pre_download() -> None:
    report = probe.evaluate_host_report(
        os_info={
            "caption": "Microsoft Windows 11 Home",
            "version": "10.0.26100",
            "build_number": "26100",
            "architecture": "ARM64",
            "os_architecture": "ARM 64-bit Processor",
            "total_ram_mb": 16384.0,
            "free_ram_mb": 8192.0,
        },
        is_admin=False,
        pf_virt_enabled=True,
        free_disk_gb=120.0,
        whpx=_whpx_available(),
        hcs=probe.classify_hcs_result(0),
        hyperv_wmi_v2=probe.classify_hyperv_wmi_v2({"accessible": True}),
        security_baselines=_base_security_baselines(pending_reboot=False),
        timestamp_utc="2027-01-01T00:00:00+00:00",
    )

    assert report["eligible"] is False
    assert report["recommended_backend"] is None
    assert report["reason"] == "windows_x64_required"
    assert report["retryable"] is False
    assert report["feature_enablement_blocked"] is True


def test_pending_reboot_blocks_feature_enablement() -> None:
    blocked_report = probe.evaluate_host_report(
        os_info={
            "caption": "Microsoft Windows 11 Home",
            "version": "10.0.26300",
            "build_number": "26300",
            "architecture": "AMD64",
            "os_architecture": "64-bit",
            "total_ram_mb": 16384.0,
            "free_ram_mb": 8000.0,
        },
        is_admin=False,
        pf_virt_enabled=True,
        free_disk_gb=100.0,
        whpx=_whpx_unavailable(),
        hcs=probe.classify_hcs_result(0x8037011B),
        hyperv_wmi_v2=probe.classify_hyperv_wmi_v2(
            {"accessible": False, "error": "Invalid namespace", "hresult": "0x8004100e"}
        ),
        security_baselines=_base_security_baselines(pending_reboot=True),
        timestamp_utc="2027-01-01T00:00:00+00:00",
    )

    assert blocked_report["eligible"] is False
    assert blocked_report["reason"] == "pending_reboot"
    assert blocked_report["retryable"] is True
    assert blocked_report["feature_enablement_blocked"] is True
    assert any("reboot" in step.lower() for step in blocked_report["remediation"])

    ready_report = probe.evaluate_host_report(
        os_info={
            "caption": "Microsoft Windows 11 Home",
            "version": "10.0.26300",
            "build_number": "26300",
            "architecture": "AMD64",
            "os_architecture": "64-bit",
            "total_ram_mb": 16384.0,
            "free_ram_mb": 8000.0,
        },
        is_admin=False,
        pf_virt_enabled=True,
        free_disk_gb=100.0,
        whpx=_whpx_available(),
        hcs=probe.classify_hcs_result(0x8037011B),
        hyperv_wmi_v2=probe.classify_hyperv_wmi_v2(
            {"accessible": False, "error": "Invalid namespace", "hresult": "0x8004100e"}
        ),
        security_baselines=_base_security_baselines(pending_reboot=True),
        timestamp_utc="2027-01-01T00:00:00+00:00",
    )

    assert ready_report["eligible"] is True
    assert ready_report["feature_enablement_blocked"] is True
    assert any("reboot" in step.lower() for step in ready_report["remediation"])


def test_hcs_access_denied_and_wmi_v2_invalid_namespace_classification() -> None:
    hcs_denied = probe.classify_hcs_result(0x8037011B)
    assert hcs_denied == {
        "available": False,
        "status": "access_denied",
        "hresult": "0x8037011b",
    }

    hcs_generic_denied = probe.classify_hcs_result(0x80070005)
    assert hcs_generic_denied["status"] == "access_denied"

    hcs_ok = probe.classify_hcs_result(0)
    assert hcs_ok["available"] is True
    assert hcs_ok["status"] == "available"

    wmi_excluded = probe.classify_hyperv_wmi_v2(
        {"accessible": False, "error": "Invalid namespace ", "hresult": "0x80131500"}
    )
    assert wmi_excluded["available"] is False
    assert wmi_excluded["status"] == "excluded_on_edition"

    wmi_excluded_hr = probe.classify_hyperv_wmi_v2(
        {"accessible": False, "error": "WMI failure", "hresult": "0x8004100e"}
    )
    assert wmi_excluded_hr["status"] == "excluded_on_edition"


def _collect_keys(obj: Any) -> set[str]:
    keys: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            keys.add(str(k).lower())
            keys.update(_collect_keys(v))
    elif isinstance(obj, list):
        for item in obj:
            keys.update(_collect_keys(item))
    return keys


def test_sanitization_no_pii_or_secrets_in_output() -> None:
    report = probe.evaluate_host_report(
        os_info={
            "caption": "Microsoft Windows 11 Home",
            "version": "10.0.26300",
            "build_number": "26300",
            "architecture": "AMD64",
            "os_architecture": "64-bit",
            "total_ram_mb": 65254.2,
            "free_ram_mb": 30000.0,
        },
        is_admin=False,
        pf_virt_enabled=False,
        free_disk_gb=250.5,
        whpx=_whpx_available(),
        hcs=probe.classify_hcs_result(0x8037011B),
        hyperv_wmi_v2=probe.classify_hyperv_wmi_v2(
            {"accessible": False, "error": "Invalid namespace ", "hresult": "0x80131500"}
        ),
        security_baselines=_base_security_baselines(pending_reboot=False),
        timestamp_utc="2027-01-01T00:00:00+00:00",
    )

    assert report["sanitized"] is True
    keys = _collect_keys(report)
    assert not (keys & probe.DISALLOWED_PII_KEYS)

    serialized = json.dumps(report)
    assert re.search(r"S-1-5-\d+", serialized) is None
    assert re.search(r"(sk-|AIza|ghp_|github_pat_|AKIA|BEGIN PRIVATE KEY)", serialized) is None

    for env_key in ("COMPUTERNAME", "USERNAME", "USERDOMAIN"):
        val = os.environ.get(env_key, "")
        if len(val) >= 4:
            assert val.lower() not in serialized.lower()
