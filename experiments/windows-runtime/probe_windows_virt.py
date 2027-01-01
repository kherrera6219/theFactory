"""Unprivileged Windows 11 virtualization and security-baseline host probe.

Zero external dependencies (Python 3.11+ standard library + Win32 ctypes +
read-only PowerShell/registry queries). Never elevates, never invokes bcdedit
when non-admin, never mutates OS features/registry/Defender settings, and
emits no hostnames, usernames, SIDs, or secrets.
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import json
import os
import platform
import shutil
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path
from typing import Any

# Win32 / WHPX constants
PF_VIRT_FIRMWARE_ENABLED = 21
WHV_CAP_HYPERVISOR_PRESENT = 0
WHV_CAP_FEATURES = 1
WHV_CAP_EXTENDED_VM_EXITS = 2
WHV_CAP_PROCESSOR_VENDOR = 0x1000

WHV_PROCESSOR_VENDORS = {
    0: "amd",
    1: "intel",
    2: "hygon",
}

# Known HRESULT classifications (unsigned 32-bit hex)
HCS_E_ACCESS_DENIED = 0x8037011B
E_ACCESSDENIED = 0x80070005
WBEM_E_INVALID_NAMESPACE = 0x8004100E

# Smart App Control VerifiedAndReputablePolicyState values
SAC_STATE_MAP = {
    0: "off",
    1: "on",
    2: "evaluation",
}

# Win32_DeviceGuard VirtualizationBasedSecurityStatus values
VBS_STATUS_MAP = {
    0: "not_enabled",
    1: "enabled_not_running",
    2: "running",
}

# Win32_DeviceGuard SecurityServices* IDs
DEVICE_GUARD_SERVICE_CREDENTIAL_GUARD = 1
DEVICE_GUARD_SERVICE_HVCI = 2

# Win32_OptionalFeature InstallState values
OPTIONAL_FEATURE_STATE_MAP = {
    1: "enabled",
    2: "disabled",
    3: "absent",
}

ARM64_ARCH_TOKENS = ("arm64", "aarch64")
DISALLOWED_PII_KEYS = frozenset(
    {
        "hostname",
        "computername",
        "computer_name",
        "username",
        "user_name",
        "user",
        "sid",
        "user_sid",
        "domain",
        "secret",
        "token",
        "api_key",
        "password",
    }
)

UNTESTED_SKUS: list[dict[str, str]] = [
    {
        "sku": "Windows 11 Pro x64",
        "status": "untested",
        "notes": "Pending hardware-matrix verification (Hyper-V WMI v2 and HCS expected available).",
    },
    {
        "sku": "Windows 11 Enterprise x64",
        "status": "untested",
        "notes": "Pending hardware-matrix verification including managed enterprise policy baselines.",
    },
    {
        "sku": "Windows 11 x64 with Smart App Control ON",
        "status": "untested",
        "notes": "Pending signed VMM/installer execution check with VerifiedAndReputablePolicyState=1.",
    },
    {
        "sku": "Windows 11 x64 16 GB RAM host",
        "status": "untested",
        "notes": "Pending GAP-23 idle RAM headroom measurement (>= 2.00 GB free headroom).",
    },
    {
        "sku": "Windows 11 ARM64",
        "status": "out_of_scope_rejected",
        "notes": "Hard-rejected pre-download per AUD-31 (windows_x64_required, retryable=False).",
    },
]

_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$result = [ordered]@{}

try {
    $os = Get-CimInstance -ClassName Win32_OperatingSystem |
        Select-Object Caption, Version, BuildNumber, OSArchitecture, TotalVisibleMemorySize, FreePhysicalMemory
    $result.os = [ordered]@{
        caption = [string]$os.Caption
        version = [string]$os.Version
        build_number = [string]$os.BuildNumber
        os_architecture = [string]$os.OSArchitecture
        total_ram_mb = [math]::Round(([double]$os.TotalVisibleMemorySize) / 1024.0, 1)
        free_ram_mb = [math]::Round(([double]$os.FreePhysicalMemory) / 1024.0, 1)
    }
} catch {
    $result.os = @{ error = 'query_failed' }
}

try {
    $dg = Get-CimInstance -Namespace root\Microsoft\Windows\DeviceGuard -ClassName Win32_DeviceGuard |
        Select-Object VirtualizationBasedSecurityStatus, SecurityServicesConfigured, SecurityServicesRunning
    $result.device_guard = [ordered]@{
        vbs_status = $dg.VirtualizationBasedSecurityStatus
        services_configured = @($dg.SecurityServicesConfigured)
        services_running = @($dg.SecurityServicesRunning)
    }
} catch {
    $result.device_guard = @{ error = [string]$_.Exception.Message }
}

try {
    $null = Get-CimInstance -Namespace root\virtualization\v2 -ClassName Msvm_ComputerSystem |
        Select-Object -First 1
    $result.hyperv_wmi_v2 = [ordered]@{
        accessible = $true
        error = $null
        hresult = '0x00000000'
    }
} catch {
    $result.hyperv_wmi_v2 = [ordered]@{
        accessible = $false
        error = [string]$_.Exception.Message
        hresult = ('0x{0:x8}' -f ($_.Exception.HResult -band 0xffffffff))
    }
}

try {
    $sac = Get-ItemPropertyValue -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy' -Name 'VerifiedAndReputablePolicyState'
    $result.smart_app_control = [ordered]@{ readable = $true; raw_state = [int]$sac }
} catch {
    $result.smart_app_control = [ordered]@{ readable = $false; raw_state = $null }
}

try {
    $mp = Get-MpComputerStatus |
        Select-Object RealTimeProtectionEnabled, AntivirusEnabled, AMRunningMode
    $result.defender = [ordered]@{
        readable = $true
        realtime_protection_enabled = [bool]$mp.RealTimeProtectionEnabled
        antivirus_enabled = [bool]$mp.AntivirusEnabled
        am_running_mode = [string]$mp.AMRunningMode
    }
} catch {
    $result.defender = [ordered]@{
        readable = $false
        error = [string]$_.Exception.Message
    }
}

$cbsPending = Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending'
$wuPending = Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
$result.pending_reboot = [ordered]@{
    cbs_reboot_pending = [bool]$cbsPending
    windows_update_reboot_required = [bool]$wuPending
}

try {
    $drive = if ($env:SystemDrive) { $env:SystemDrive } else { 'C:' }
    $bl = Get-BitLockerVolume -MountPoint $drive |
        Select-Object ProtectionStatus, VolumeStatus, EncryptionMethod
    $result.bitlocker = [ordered]@{
        readable = $true
        admin_required = $false
        protection_status = [string]$bl.ProtectionStatus
        volume_status = [string]$bl.VolumeStatus
        encryption_method = [string]$bl.EncryptionMethod
    }
} catch {
    $msg = [string]$_.Exception.Message
    $isDenied = ($msg -match 'Access denied|administrator|elevation|0x80070005')
    $result.bitlocker = [ordered]@{
        readable = $false
        admin_required = [bool]$isDenied
        status = if ($isDenied) { 'admin_required_unprivileged' } else { 'unavailable' }
    }
}

try {
    $feats = Get-CimInstance -ClassName Win32_OptionalFeature -Filter "Name='HypervisorPlatform' OR Name='VirtualMachinePlatform' OR Name='Microsoft-Hyper-V-All'" |
        Select-Object Name, InstallState
    $featList = @()
    foreach ($f in @($feats)) {
        if ($null -ne $f -and $null -ne $f.Name) {
            $featList += [ordered]@{ name = [string]$f.Name; install_state = [int]$f.InstallState }
        }
    }
    $result.optional_features = [ordered]@{ readable = $true; features = $featList }
} catch {
    $result.optional_features = [ordered]@{ readable = $false; features = @() }
}

$result | ConvertTo-Json -Depth 6 -Compress
"""


def _hr_hex(hr: int) -> str:
    return f"0x{hr & 0xFFFFFFFF:08x}"


def _is_arm64(arch_values: list[str]) -> bool:
    combined = " ".join(v.lower() for v in arch_values if v)
    return any(tok in combined for tok in ARM64_ARCH_TOKENS)


def _check_is_admin() -> bool:
    if sys.platform != "win32":
        return False
    try:
        shell32 = ctypes.WinDLL("shell32.dll")
        shell32.IsUserAnAdmin.argtypes = []
        shell32.IsUserAnAdmin.restype = wintypes.BOOL
        return bool(shell32.IsUserAnAdmin())
    except OSError:
        return False


def _check_pf_virt_firmware_enabled() -> bool | None:
    if sys.platform != "win32":
        return None
    try:
        kernel32 = ctypes.WinDLL("kernel32.dll")
        kernel32.IsProcessorFeaturePresent.argtypes = [wintypes.DWORD]
        kernel32.IsProcessorFeaturePresent.restype = wintypes.BOOL
        return bool(kernel32.IsProcessorFeaturePresent(PF_VIRT_FIRMWARE_ENABLED))
    except OSError:
        return None


def _get_system_drive_free_gb() -> float | None:
    system_drive = os.environ.get("SystemDrive", "C:") if sys.platform == "win32" else "/"
    target = f"{system_drive}\\" if sys.platform == "win32" and not system_drive.endswith("\\") else system_drive
    try:
        usage = shutil.disk_usage(target)
        return round(usage.free / (1024**3), 2)
    except OSError:
        return None


def _query_whv_capability(
    whv: Any, code: int, size: int
) -> tuple[int, int | None]:
    buf = ctypes.create_string_buffer(size)
    written = wintypes.UINT(0)
    hr = int(whv.WHvGetCapability(code, buf, size, ctypes.byref(written)))
    if hr != 0:
        return hr, None
    return hr, int.from_bytes(buf.raw[: written.value], "little")


def _probe_whpx_partition_lifecycle(whv: Any) -> dict[str, Any]:
    part = ctypes.c_void_p()
    hr_create = int(whv.WHvCreatePartition(ctypes.byref(part)))
    if hr_create != 0 or not part.value:
        return {
            "passed": False,
            "create_hresult": _hr_hex(hr_create),
            "delete_hresult": None,
        }
    hr_delete = int(whv.WHvDeletePartition(part))
    return {
        "passed": hr_delete == 0,
        "create_hresult": _hr_hex(hr_create),
        "delete_hresult": _hr_hex(hr_delete),
    }


def probe_whpx() -> dict[str, Any]:
    """Probe WinHvPlatform.dll capabilities and unprivileged partition lifecycle."""
    if sys.platform != "win32":
        return {
            "available": False,
            "status": "unsupported_platform",
            "dll_loaded": False,
            "capabilities": {},
            "partition_lifecycle_test": {"passed": False, "create_hresult": None, "delete_hresult": None},
        }
    try:
        whv = ctypes.WinDLL("WinHvPlatform.dll")
    except OSError:
        return {
            "available": False,
            "status": "dll_unavailable",
            "dll_loaded": False,
            "capabilities": {},
            "partition_lifecycle_test": {"passed": False, "create_hresult": None, "delete_hresult": None},
        }

    whv.WHvGetCapability.argtypes = [
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.UINT,
        ctypes.POINTER(wintypes.UINT),
    ]
    whv.WHvGetCapability.restype = ctypes.c_long
    whv.WHvCreatePartition.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    whv.WHvCreatePartition.restype = ctypes.c_long
    whv.WHvDeletePartition.argtypes = [ctypes.c_void_p]
    whv.WHvDeletePartition.restype = ctypes.c_long

    hr_present, val_present = _query_whv_capability(whv, WHV_CAP_HYPERVISOR_PRESENT, 4)
    hr_feat, val_feat = _query_whv_capability(whv, WHV_CAP_FEATURES, 8)
    hr_exits, val_exits = _query_whv_capability(whv, WHV_CAP_EXTENDED_VM_EXITS, 8)
    hr_vendor, val_vendor = _query_whv_capability(whv, WHV_CAP_PROCESSOR_VENDOR, 4)

    lifecycle = _probe_whpx_partition_lifecycle(whv)
    hypervisor_present = val_present == 1
    available = hypervisor_present and bool(lifecycle["passed"])

    return {
        "available": available,
        "status": "available" if available else "unavailable",
        "dll_loaded": True,
        "capabilities": {
            "hypervisor_present": hypervisor_present,
            "hypervisor_present_raw": val_present,
            "hypervisor_present_hresult": _hr_hex(hr_present),
            "features_hex": f"0x{val_feat:x}" if val_feat is not None else None,
            "features_hresult": _hr_hex(hr_feat),
            "extended_vm_exits_hex": f"0x{val_exits:x}" if val_exits is not None else None,
            "extended_vm_exits_hresult": _hr_hex(hr_exits),
            "processor_vendor": WHV_PROCESSOR_VENDORS.get(val_vendor, "unknown")
            if val_vendor is not None
            else None,
            "processor_vendor_raw": val_vendor,
            "processor_vendor_hresult": _hr_hex(hr_vendor),
        },
        "partition_lifecycle_test": lifecycle,
    }


def classify_hcs_result(hresult: int) -> dict[str, Any]:
    """Classify an HCS HRESULT without crashing or escalating privileges."""
    unsigned = hresult & 0xFFFFFFFF
    hex_code = _hr_hex(unsigned)
    if unsigned == 0:
        return {"available": True, "status": "available", "hresult": hex_code}
    if unsigned in (HCS_E_ACCESS_DENIED, E_ACCESSDENIED):
        return {"available": False, "status": "access_denied", "hresult": hex_code}
    return {"available": False, "status": "error", "hresult": hex_code}


def probe_hcs() -> dict[str, Any]:
    """Safe read-only HcsEnumerateComputeSystems check via computecore.dll."""
    if sys.platform != "win32":
        return {"available": False, "status": "unsupported_platform", "dll_loaded": False, "hresult": None}
    try:
        hcs = ctypes.WinDLL("computecore.dll")
        ole32 = ctypes.WinDLL("ole32.dll")
    except OSError:
        return {"available": False, "status": "dll_unavailable", "dll_loaded": False, "hresult": None}

    hcs.HcsCreateOperation.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    hcs.HcsCreateOperation.restype = ctypes.c_void_p
    hcs.HcsEnumerateComputeSystems.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p]
    hcs.HcsEnumerateComputeSystems.restype = ctypes.c_long
    hcs.HcsWaitForOperationResult.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    hcs.HcsWaitForOperationResult.restype = ctypes.c_long
    hcs.HcsCloseOperation.argtypes = [ctypes.c_void_p]
    hcs.HcsCloseOperation.restype = None
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole32.CoTaskMemFree.restype = None

    op = hcs.HcsCreateOperation(None, None)
    if not op:
        return {"available": False, "status": "operation_create_failed", "dll_loaded": True, "hresult": None}

    try:
        hr_enum = int(hcs.HcsEnumerateComputeSystems(None, op))
        if hr_enum != 0:
            classified = classify_hcs_result(hr_enum)
            classified["dll_loaded"] = True
            return classified
        doc = ctypes.c_void_p()
        hr_wait = int(hcs.HcsWaitForOperationResult(op, 5000, ctypes.byref(doc)))
        if doc.value:
            ole32.CoTaskMemFree(doc)
        classified = classify_hcs_result(hr_wait)
        classified["dll_loaded"] = True
        return classified
    finally:
        hcs.HcsCloseOperation(op)


def classify_hyperv_wmi_v2(raw_result: dict[str, Any] | None) -> dict[str, Any]:
    """Classify read-only root\\virtualization\\v2 namespace probe result."""
    if not raw_result:
        return {"available": False, "status": "not_probed", "hresult": None}
    if raw_result.get("accessible"):
        return {"available": True, "status": "available", "hresult": "0x00000000"}
    err = str(raw_result.get("error") or "")
    hresult = str(raw_result.get("hresult") or "").lower()
    if "invalid namespace" in err.lower() or hresult == _hr_hex(WBEM_E_INVALID_NAMESPACE):
        return {
            "available": False,
            "status": "excluded_on_edition",
            "hresult": hresult or _hr_hex(WBEM_E_INVALID_NAMESPACE),
            "note": "root\\virtualization\\v2 namespace missing (expected on Windows 11 Home).",
        }
    if "access denied" in err.lower() or hresult == _hr_hex(E_ACCESSDENIED):
        return {"available": False, "status": "access_denied", "hresult": hresult or _hr_hex(E_ACCESSDENIED)}
    return {"available": False, "status": "unavailable", "hresult": hresult or None}


def _run_powershell_probe() -> dict[str, Any]:
    if sys.platform != "win32":
        return {}
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _PS_SCRIPT],
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if proc.returncode != 0 or not proc.stdout.strip():
        return {}
    try:
        parsed = json.loads(proc.stdout.strip())
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _normalize_device_guard(raw_dg: dict[str, Any] | None) -> dict[str, Any]:
    if not raw_dg or "error" in raw_dg:
        return {
            "readable": False,
            "vbs_status": "unknown",
            "hvci_running": None,
            "credential_guard_running": None,
        }
    vbs_raw = raw_dg.get("vbs_status")
    running = [int(x) for x in (raw_dg.get("services_running") or []) if isinstance(x, int)]
    configured = [int(x) for x in (raw_dg.get("services_configured") or []) if isinstance(x, int)]
    return {
        "readable": True,
        "vbs_status": VBS_STATUS_MAP.get(vbs_raw, "unknown"),
        "vbs_status_raw": vbs_raw,
        "hvci_configured": DEVICE_GUARD_SERVICE_HVCI in configured,
        "hvci_running": DEVICE_GUARD_SERVICE_HVCI in running,
        "credential_guard_configured": DEVICE_GUARD_SERVICE_CREDENTIAL_GUARD in configured,
        "credential_guard_running": DEVICE_GUARD_SERVICE_CREDENTIAL_GUARD in running,
    }


def _normalize_optional_features(raw_of: dict[str, Any] | None) -> dict[str, Any]:
    if not raw_of or not raw_of.get("readable"):
        return {"readable": False, "features": {}}
    features: dict[str, str] = {}
    for item in raw_of.get("features") or []:
        if isinstance(item, dict) and item.get("name"):
            raw_state = item.get("install_state")
            features[str(item["name"])] = OPTIONAL_FEATURE_STATE_MAP.get(raw_state, "unknown")
    return {"readable": True, "features": features}


def _normalize_security_baselines(ps_data: dict[str, Any]) -> dict[str, Any]:
    sac_raw = ps_data.get("smart_app_control") or {}
    sac_state_num = sac_raw.get("raw_state")
    defender_raw = ps_data.get("defender") or {}
    reboot_raw = ps_data.get("pending_reboot") or {}
    bl_raw = ps_data.get("bitlocker") or {}

    cbs_pending = bool(reboot_raw.get("cbs_reboot_pending"))
    wu_pending = bool(reboot_raw.get("windows_update_reboot_required"))

    return {
        "device_guard": _normalize_device_guard(ps_data.get("device_guard")),
        "smart_app_control": {
            "readable": bool(sac_raw.get("readable")),
            "state": SAC_STATE_MAP.get(sac_state_num, "unknown") if sac_state_num is not None else "unknown",
            "raw_state": sac_state_num,
        },
        "defender": {
            "readable": bool(defender_raw.get("readable")),
            "realtime_protection_enabled": defender_raw.get("realtime_protection_enabled"),
            "antivirus_enabled": defender_raw.get("antivirus_enabled"),
            "am_running_mode": defender_raw.get("am_running_mode"),
        },
        "pending_reboot": {
            "pending": cbs_pending or wu_pending,
            "cbs_reboot_pending": cbs_pending,
            "windows_update_reboot_required": wu_pending,
        },
        "bitlocker": {
            "readable": bool(bl_raw.get("readable")),
            "admin_required": bool(bl_raw.get("admin_required")),
            "status": bl_raw.get("status") or bl_raw.get("protection_status") or "unknown",
            "volume_status": bl_raw.get("volume_status"),
            "encryption_method": bl_raw.get("encryption_method"),
        },
        "optional_features": _normalize_optional_features(ps_data.get("optional_features")),
    }


def _select_backend(backends: dict[str, dict[str, Any]]) -> str | None:
    for name in ("whpx", "hcs", "hyperv_wmi_v2"):
        if backends.get(name, {}).get("available"):
            return name
    return None


def _build_firmware_virt_info(
    pf_virt_enabled: bool | None, whpx: dict[str, Any], device_guard: dict[str, Any]
) -> dict[str, Any]:
    vbs_active = device_guard.get("vbs_status") == "running"
    hv_present = bool((whpx.get("capabilities") or {}).get("hypervisor_present"))
    masked_by_vbs = bool(pf_virt_enabled is False and vbs_active and hv_present)
    return {
        "pf_virt_firmware_enabled": pf_virt_enabled,
        "authoritative_hypervisor_present": hv_present,
        "masked_by_vbs_root_partition": masked_by_vbs,
        "caveat": (
            "IsProcessorFeaturePresent(21) (PF_VIRT_FIRMWARE_ENABLED) can report False "
            "inside the VBS root partition; WHvGetCapability(HypervisorPresent) == 1 is "
            "authoritative when VBS is active."
        ),
    }


def _compute_decision(
    os_info: dict[str, Any],
    backends: dict[str, dict[str, Any]],
    pending_reboot: bool,
) -> tuple[bool, str | None, str, bool, bool, list[str]]:
    arch_candidates = [
        str(os_info.get("architecture") or ""),
        str(os_info.get("os_architecture") or ""),
    ]
    if _is_arm64(arch_candidates):
        return (
            False,
            None,
            "windows_x64_required",
            False,
            True,
            ["Use a Windows 11 x64 (AMD64) host; ARM64 is unsupported for v4.0 RC (AUD-31)."],
        )

    recommended = _select_backend(backends)
    if recommended is not None:
        remediation: list[str] = []
        if pending_reboot:
            remediation.append(
                "A pending Windows reboot was detected; reboot before changing optional Windows features."
            )
        return True, recommended, "ok", False, pending_reboot, remediation

    if pending_reboot:
        return (
            False,
            None,
            "pending_reboot",
            True,
            True,
            [
                "Reboot Windows to clear PendingReboot (CBS/WindowsUpdate) before enabling virtualization features.",
                "Re-run the host probe after reboot.",
            ],
        )

    return (
        False,
        None,
        "virtualization_unavailable",
        True,
        False,
        [
            "Verify VT-x/AMD-V and SLAT are enabled in UEFI firmware.",
            "Enable Windows optional features HypervisorPlatform and/or VirtualMachinePlatform (single reboot).",
            "Re-run the host probe as a standard unprivileged user.",
        ],
    )


def evaluate_host_report(
    *,
    os_info: dict[str, Any],
    is_admin: bool,
    pf_virt_enabled: bool | None,
    free_disk_gb: float | None,
    whpx: dict[str, Any],
    hcs: dict[str, Any],
    hyperv_wmi_v2: dict[str, Any],
    security_baselines: dict[str, Any],
    timestamp_utc: str | None = None,
) -> dict[str, Any]:
    """Assemble a sanitized, structured probe report from collected sub-results."""
    backends = {
        "whpx": whpx,
        "hcs": hcs,
        "hyperv_wmi_v2": hyperv_wmi_v2,
    }
    pending_reboot = bool((security_baselines.get("pending_reboot") or {}).get("pending"))
    (
        eligible,
        recommended,
        reason,
        retryable,
        feature_enablement_blocked,
        remediation,
    ) = _compute_decision(os_info, backends, pending_reboot)

    device_guard = security_baselines.get("device_guard") or {}
    virt_fw = _build_firmware_virt_info(pf_virt_enabled, whpx, device_guard)

    caption = str(os_info.get("caption") or "unknown")
    version = str(os_info.get("version") or "unknown")
    build = str(os_info.get("build_number") or "unknown")
    arch = str(os_info.get("architecture") or os_info.get("os_architecture") or "unknown")

    host_matrix_row = {
        "os_caption": caption,
        "os_version": version,
        "os_build": build,
        "architecture": arch,
        "total_ram_mb": os_info.get("total_ram_mb"),
        "free_ram_mb": os_info.get("free_ram_mb"),
        "free_disk_gb": free_disk_gb,
        "is_admin": bool(is_admin),
        "vbs_status": device_guard.get("vbs_status"),
        "hvci_running": device_guard.get("hvci_running"),
        "smart_app_control": (security_baselines.get("smart_app_control") or {}).get("state"),
        "defender_rtp": (security_baselines.get("defender") or {}).get("realtime_protection_enabled"),
        "pf_virt_firmware_enabled": pf_virt_enabled,
        "whpx_status": whpx.get("status"),
        "hcs_status": hcs.get("status"),
        "hyperv_wmi_v2_status": hyperv_wmi_v2.get("status"),
        "recommended_backend": recommended,
        "eligible": eligible,
    }

    return {
        "schema_version": "1.0.0",
        "probe_timestamp_utc": timestamp_utc or dt.datetime.now(dt.UTC).isoformat(),
        "sanitized": True,
        "privilege_context": {
            "is_admin": bool(is_admin),
            "bcdedit_invoked": False,
            "note": "Unprivileged read-only probe; bcdedit intentionally skipped when non-admin.",
        },
        "os": {
            "caption": caption,
            "version": version,
            "build_number": build,
            "architecture": arch,
            "os_architecture": os_info.get("os_architecture"),
            "total_ram_mb": os_info.get("total_ram_mb"),
            "free_ram_mb": os_info.get("free_ram_mb"),
            "system_drive_free_gb": free_disk_gb,
        },
        "virtualization_firmware": virt_fw,
        "eligible": eligible,
        "recommended_backend": recommended,
        "reason": reason,
        "retryable": retryable,
        "feature_enablement_blocked": feature_enablement_blocked,
        "remediation": remediation,
        "backends": backends,
        "security_baselines": security_baselines,
        "host_matrix_row": host_matrix_row,
        "untested_skus": list(UNTESTED_SKUS),
    }


def collect_host_probe() -> dict[str, Any]:
    """Run live unprivileged virtualization and security-baseline probe."""
    ps_data = _run_powershell_probe()
    ps_os = ps_data.get("os") if isinstance(ps_data.get("os"), dict) else {}

    os_info: dict[str, Any] = {
        "caption": ps_os.get("caption") or platform.platform(),
        "version": ps_os.get("version") or platform.version(),
        "build_number": ps_os.get("build_number"),
        "architecture": platform.machine(),
        "os_architecture": ps_os.get("os_architecture"),
        "total_ram_mb": ps_os.get("total_ram_mb"),
        "free_ram_mb": ps_os.get("free_ram_mb"),
    }

    whpx = probe_whpx()
    hcs = probe_hcs()
    hyperv_wmi_v2 = classify_hyperv_wmi_v2(ps_data.get("hyperv_wmi_v2"))
    security_baselines = _normalize_security_baselines(ps_data)

    return evaluate_host_report(
        os_info=os_info,
        is_admin=_check_is_admin(),
        pf_virt_enabled=_check_pf_virt_firmware_enabled(),
        free_disk_gb=_get_system_drive_free_gb(),
        whpx=whpx,
        hcs=hcs,
        hyperv_wmi_v2=hyperv_wmi_v2,
        security_baselines=security_baselines,
    )


def _format_summary(report: dict[str, Any]) -> str:
    os_info = report["os"]
    backends = report["backends"]
    sb = report["security_baselines"]
    lines = [
        f"OS: {os_info['caption']} ({os_info['version']}, arch={os_info['architecture']})",
        f"RAM: {os_info['free_ram_mb']} / {os_info['total_ram_mb']} MB free | System disk free: {os_info['system_drive_free_gb']} GB",
        f"IsUserAnAdmin: {report['privilege_context']['is_admin']} | bcdedit invoked: {report['privilege_context']['bcdedit_invoked']}",
        f"PF_VIRT_FIRMWARE_ENABLED(21): {report['virtualization_firmware']['pf_virt_firmware_enabled']} "
        f"(VBS masked: {report['virtualization_firmware']['masked_by_vbs_root_partition']})",
        f"Backends: whpx={backends['whpx']['status']}, hcs={backends['hcs']['status']}, hyperv_wmi_v2={backends['hyperv_wmi_v2']['status']}",
        f"Security: VBS={sb['device_guard']['vbs_status']}, HVCI={sb['device_guard']['hvci_running']}, "
        f"SAC={sb['smart_app_control']['state']}, DefenderRTP={sb['defender']['realtime_protection_enabled']}, "
        f"PendingReboot={sb['pending_reboot']['pending']}",
        f"Decision: eligible={report['eligible']}, recommended_backend={report['recommended_backend']}, "
        f"reason={report['reason']}, retryable={report['retryable']}",
    ]
    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Unprivileged Windows 11 virtualization backend and security baseline probe."
    )
    parser.add_argument("--output", type=Path, help="Write sanitized JSON report to this path.")
    parser.add_argument("--json", action="store_true", help="Print JSON report to stdout.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    report = collect_host_probe()
    payload = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    if args.json:
        sys.stdout.write(payload)
    elif not args.output:
        sys.stdout.write(_format_summary(report) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
