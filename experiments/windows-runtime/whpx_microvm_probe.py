"""Tier 1 native WHPX hardware execution vertical slice (Phase 01.2 & 01.4).

Exercises ``WinHvPlatform.dll`` directly via ``ctypes`` with zero downloads,
zero UAC elevation, zero installers, and zero Docker/WSL dependency:

1. Passing real-mode x86 guest: writes ``"OK"`` via ``OUT 0xE9, AL`` and halts.
2. Deliberately failing real-mode x86 guest: writes ``"ERR"`` via ``OUT 0xE9, AL``,
   sets ``AX=0xDEAD``, and executes ``UD2`` (captured as ``#UD`` exception exit
   when supported, or ``UnrecoverableException`` fallback).
3. Long-running cancellation test: executes ``JMP $`` (``EB FE``), controller
   thread invokes ``WHvCancelRunVirtualProcessor`` after 200 ms, verifies
   ``WHvRunVpExitReasonCanceled`` (``0x2001``) within ``<= 1.0 s``, and tears
   down cleanly.
4. 5x cold-start & teardown benchmark (Phase 01.4): measures independent
   ``Create -> Setup -> CreateVP -> MapGpa -> Run("OK"+HLT) -> DeleteVP ->
   Unmap -> DeletePartition`` cycles and process working-set RSS delta.

Output JSON is sanitized: no hostnames, usernames, SIDs, full user paths, or
secrets are emitted.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Win32 / WHPX constants (verified against Windows SDK 10.0.19041.0 headers)
# ---------------------------------------------------------------------------

MEM_COMMIT = 0x00001000
MEM_RESERVE = 0x00002000
MEM_RELEASE = 0x00008000
PAGE_READWRITE = 0x04

GUEST_RAM_SIZE = 64 * 1024  # 64 KiB (16 x 4 KiB pages)
DEBUG_PORT = 0xE9
MAX_EXITS_PER_RUN = 64
DEFAULT_CANCEL_DELAY_MS = 200
CANCEL_THRESHOLD_MS = 1000.0
BENCHMARK_ITERATIONS = 5

# WHV_CAPABILITY_CODE
WHvCapabilityCodeHypervisorPresent = 0x00000000
WHvCapabilityCodeFeatures = 0x00000001
WHvCapabilityCodeExtendedVmExits = 0x00000002
WHvCapabilityCodeExceptionExitBitmap = 0x00000003
WHvCapabilityCodeProcessorVendor = 0x00001000

# WHV_PARTITION_PROPERTY_CODE
WHvPartitionPropertyCodeExtendedVmExits = 0x00000001
WHvPartitionPropertyCodeExceptionExitBitmap = 0x00000002
WHvPartitionPropertyCodeProcessorCount = 0x00001FFF

# WHV_EXTENDED_VM_EXITS bit masks
WHV_EXTENDED_VM_EXIT_EXCEPTION = 1 << 2

# WHV_EXCEPTION_TYPE
WHvX64ExceptionTypeInvalidOpcodeFault = 0x6
WHV_EXCEPTION_BITMAP_UD = 1 << WHvX64ExceptionTypeInvalidOpcodeFault

# WHV_MAP_GPA_RANGE_FLAGS
WHvMapGpaRangeFlagRead = 0x00000001
WHvMapGpaRangeFlagWrite = 0x00000002
WHvMapGpaRangeFlagExecute = 0x00000004
WHV_MAP_GPA_RWX = (
    WHvMapGpaRangeFlagRead | WHvMapGpaRangeFlagWrite | WHvMapGpaRangeFlagExecute
)

# WHV_REGISTER_NAME
WHvX64RegisterRax = 0x00000000
WHvX64RegisterRip = 0x00000010
WHvX64RegisterRflags = 0x00000011
WHvX64RegisterEs = 0x00000012
WHvX64RegisterCs = 0x00000013
WHvX64RegisterSs = 0x00000014
WHvX64RegisterDs = 0x00000015

# WHV_RUN_VP_EXIT_REASON
WHvRunVpExitReasonNone = 0x00000000
WHvRunVpExitReasonMemoryAccess = 0x00000001
WHvRunVpExitReasonX64IoPortAccess = 0x00000002
WHvRunVpExitReasonUnrecoverableException = 0x00000004
WHvRunVpExitReasonInvalidVpRegisterValue = 0x00000005
WHvRunVpExitReasonUnsupportedFeature = 0x00000006
WHvRunVpExitReasonX64InterruptWindow = 0x00000007
WHvRunVpExitReasonX64Halt = 0x00000008
WHvRunVpExitReasonX64ApicEoi = 0x00000009
WHvRunVpExitReasonX64MsrAccess = 0x00001000
WHvRunVpExitReasonX64Cpuid = 0x00001001
WHvRunVpExitReasonException = 0x00001002
WHvRunVpExitReasonCanceled = 0x00002001

WHV_RUN_VP_CANCEL_REASON_USER = 0

# Real-mode segment attributes:
# Type=0xB (code, exec/read, accessed), S=1 (non-system), DPL=0, P=1 -> 0x009B
REAL_MODE_CS_ATTRS = 0x009B
# Type=0x3 (data, read/write, accessed), S=1 (non-system), DPL=0, P=1 -> 0x0093
REAL_MODE_DS_ATTRS = 0x0093

EXIT_REASON_NAMES: dict[int, str] = {
    WHvRunVpExitReasonNone: "none",
    WHvRunVpExitReasonMemoryAccess: "memory_access",
    WHvRunVpExitReasonX64IoPortAccess: "io_port_access",
    WHvRunVpExitReasonUnrecoverableException: "unrecoverable_exception",
    WHvRunVpExitReasonInvalidVpRegisterValue: "invalid_vp_register_value",
    WHvRunVpExitReasonUnsupportedFeature: "unsupported_feature",
    WHvRunVpExitReasonX64InterruptWindow: "interrupt_window",
    WHvRunVpExitReasonX64Halt: "halt",
    WHvRunVpExitReasonX64ApicEoi: "apic_eoi",
    WHvRunVpExitReasonX64MsrAccess: "msr_access",
    WHvRunVpExitReasonX64Cpuid: "cpuid",
    WHvRunVpExitReasonException: "exception",
    WHvRunVpExitReasonCanceled: "canceled",
}

PROCESSOR_VENDOR_NAMES: dict[int, str] = {
    0: "amd",
    1: "intel",
    2: "hygon",
}

# ---------------------------------------------------------------------------
# Guest machine-code payloads (16-bit x86 real mode, loaded at GPA 0x0000)
# ---------------------------------------------------------------------------

# mov al, 'O'; out 0xE9, al; mov al, 'K'; out 0xE9, al; hlt
PAYLOAD_PASS_OK = bytes([
    0xB0, 0x4F,  # mov al, 'O'
    0xE6, 0xE9,  # out 0xE9, al
    0xB0, 0x4B,  # mov al, 'K'
    0xE6, 0xE9,  # out 0xE9, al
    0xF4,        # hlt
])

# mov al, 'E'; out 0xE9, al; mov al, 'R'; out 0xE9, al; mov al, 'R'; out 0xE9, al;
# mov ax, 0xDEAD; ud2; hlt
PAYLOAD_FAIL_ERR_UD2 = bytes([
    0xB0, 0x45,        # mov al, 'E'
    0xE6, 0xE9,        # out 0xE9, al
    0xB0, 0x52,        # mov al, 'R'
    0xE6, 0xE9,        # out 0xE9, al
    0xB0, 0x52,        # mov al, 'R'
    0xE6, 0xE9,        # out 0xE9, al
    0xB8, 0xAD, 0xDE,  # mov ax, 0xDEAD
    0x0F, 0x0B,        # ud2
    0xF4,              # hlt (fallback unreachable under #UD / triple-fault exit)
])

# jmp short $ (infinite loop)
PAYLOAD_INFINITE_LOOP = bytes([0xEB, 0xFE])


# ---------------------------------------------------------------------------
# ctypes structures matching WinHvPlatformDefs.h (byte-exact on x64 Windows)
# ---------------------------------------------------------------------------


class WHV_UINT128(ctypes.Structure):
    _fields_ = [
        ("Low64", ctypes.c_uint64),
        ("High64", ctypes.c_uint64),
    ]


class WHV_X64_SEGMENT_REGISTER(ctypes.Structure):
    _fields_ = [
        ("Base", ctypes.c_uint64),
        ("Limit", ctypes.c_uint32),
        ("Selector", ctypes.c_uint16),
        ("Attributes", ctypes.c_uint16),
    ]


class WHV_REGISTER_VALUE(ctypes.Union):
    _fields_ = [
        ("Reg128", WHV_UINT128),
        ("Reg64", ctypes.c_uint64),
        ("Reg32", ctypes.c_uint32),
        ("Reg16", ctypes.c_uint16),
        ("Reg8", ctypes.c_uint8),
        ("Segment", WHV_X64_SEGMENT_REGISTER),
    ]


class WHV_CAPABILITY(ctypes.Union):
    _fields_ = [
        ("HypervisorPresent", wintypes.BOOL),
        ("Features", ctypes.c_uint64),
        ("ExtendedVmExits", ctypes.c_uint64),
        ("ProcessorVendor", ctypes.c_uint32),
        ("ExceptionExitBitmap", ctypes.c_uint64),
        ("Raw", ctypes.c_uint64 * 3),
    ]


class WHV_PARTITION_PROPERTY(ctypes.Union):
    _fields_ = [
        ("ExtendedVmExits", ctypes.c_uint64),
        ("ExceptionExitBitmap", ctypes.c_uint64),
        ("ProcessorCount", ctypes.c_uint32),
        ("Raw", ctypes.c_uint64 * 4),  # matches 32-byte C union (CpuidResultList[1])
    ]


class WHV_VP_EXIT_CONTEXT(ctypes.Structure):
    _fields_ = [
        ("ExecutionState", ctypes.c_uint16),
        ("InstructionLengthAndCr8", ctypes.c_uint8),
        ("Reserved", ctypes.c_uint8),
        ("Reserved2", ctypes.c_uint32),
        ("Cs", WHV_X64_SEGMENT_REGISTER),
        ("Rip", ctypes.c_uint64),
        ("Rflags", ctypes.c_uint64),
    ]

    @property
    def instruction_length(self) -> int:
        return int(self.InstructionLengthAndCr8 & 0x0F)


class WHV_X64_IO_PORT_ACCESS_CONTEXT(ctypes.Structure):
    _fields_ = [
        ("InstructionByteCount", ctypes.c_uint8),
        ("Reserved", ctypes.c_uint8 * 3),
        ("InstructionBytes", ctypes.c_uint8 * 16),
        ("AccessInfo", ctypes.c_uint32),
        ("PortNumber", ctypes.c_uint16),
        ("Reserved2", ctypes.c_uint16 * 3),
        ("Rax", ctypes.c_uint64),
        ("Rcx", ctypes.c_uint64),
        ("Rsi", ctypes.c_uint64),
        ("Rdi", ctypes.c_uint64),
        ("Ds", WHV_X64_SEGMENT_REGISTER),
        ("Es", WHV_X64_SEGMENT_REGISTER),
    ]

    @property
    def is_write(self) -> bool:
        return bool(self.AccessInfo & 0x1)

    @property
    def access_size(self) -> int:
        return int((self.AccessInfo >> 1) & 0x7)


class WHV_VP_EXCEPTION_CONTEXT(ctypes.Structure):
    _fields_ = [
        ("InstructionByteCount", ctypes.c_uint8),
        ("Reserved", ctypes.c_uint8 * 3),
        ("InstructionBytes", ctypes.c_uint8 * 16),
        ("ExceptionInfo", ctypes.c_uint32),
        ("ExceptionType", ctypes.c_uint8),
        ("Reserved2", ctypes.c_uint8 * 3),
        ("ErrorCode", ctypes.c_uint32),
        ("ExceptionParameter", ctypes.c_uint64),
    ]


class WHV_RUN_VP_CANCELED_CONTEXT(ctypes.Structure):
    _fields_ = [
        ("CancelReason", ctypes.c_uint32),
    ]


class WHV_HYPERCALL_CONTEXT(ctypes.Structure):
    _fields_ = [
        ("Rax", ctypes.c_uint64),
        ("Rbx", ctypes.c_uint64),
        ("Rcx", ctypes.c_uint64),
        ("Rdx", ctypes.c_uint64),
        ("R8", ctypes.c_uint64),
        ("Rsi", ctypes.c_uint64),
        ("Rdi", ctypes.c_uint64),
        ("Reserved0", ctypes.c_uint64),
        ("XmmRegisters", WHV_UINT128 * 6),
        ("Reserved1", ctypes.c_uint64 * 2),
    ]


class _WHV_RUN_VP_EXIT_UNION(ctypes.Union):
    _fields_ = [
        ("IoPortAccess", WHV_X64_IO_PORT_ACCESS_CONTEXT),
        ("VpException", WHV_VP_EXCEPTION_CONTEXT),
        ("CancelReason", WHV_RUN_VP_CANCELED_CONTEXT),
        ("Hypercall", WHV_HYPERCALL_CONTEXT),
    ]


class WHV_RUN_VP_EXIT_CONTEXT(ctypes.Structure):
    _fields_ = [
        ("ExitReason", ctypes.c_uint32),
        ("Reserved", ctypes.c_uint32),
        ("VpContext", WHV_VP_EXIT_CONTEXT),
        ("Detail", _WHV_RUN_VP_EXIT_UNION),
    ]


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def verify_struct_sizes() -> dict[str, int]:
    """Assert ctypes structure sizes match WinHvPlatformDefs.h."""
    sizes = {
        "WHV_UINT128": ctypes.sizeof(WHV_UINT128),
        "WHV_X64_SEGMENT_REGISTER": ctypes.sizeof(WHV_X64_SEGMENT_REGISTER),
        "WHV_REGISTER_VALUE": ctypes.sizeof(WHV_REGISTER_VALUE),
        "WHV_PARTITION_PROPERTY": ctypes.sizeof(WHV_PARTITION_PROPERTY),
        "WHV_VP_EXIT_CONTEXT": ctypes.sizeof(WHV_VP_EXIT_CONTEXT),
        "WHV_X64_IO_PORT_ACCESS_CONTEXT": ctypes.sizeof(WHV_X64_IO_PORT_ACCESS_CONTEXT),
        "WHV_VP_EXCEPTION_CONTEXT": ctypes.sizeof(WHV_VP_EXCEPTION_CONTEXT),
        "WHV_RUN_VP_CANCELED_CONTEXT": ctypes.sizeof(WHV_RUN_VP_CANCELED_CONTEXT),
        "WHV_HYPERCALL_CONTEXT": ctypes.sizeof(WHV_HYPERCALL_CONTEXT),
        "WHV_RUN_VP_EXIT_CONTEXT": ctypes.sizeof(WHV_RUN_VP_EXIT_CONTEXT),
    }
    expected = {
        "WHV_UINT128": 16,
        "WHV_X64_SEGMENT_REGISTER": 16,
        "WHV_REGISTER_VALUE": 16,
        "WHV_PARTITION_PROPERTY": 32,
        "WHV_VP_EXIT_CONTEXT": 40,
        "WHV_X64_IO_PORT_ACCESS_CONTEXT": 96,
        "WHV_VP_EXCEPTION_CONTEXT": 40,
        "WHV_RUN_VP_CANCELED_CONTEXT": 4,
        "WHV_HYPERCALL_CONTEXT": 176,
        "WHV_RUN_VP_EXIT_CONTEXT": 224,
    }
    mismatches = {k: (sizes[k], v) for k, v in expected.items() if sizes[k] != v}
    if mismatches:
        raise RuntimeError(f"WHPX struct size mismatch: {mismatches}")
    return sizes


# ---------------------------------------------------------------------------
# DLL loader & error helpers
# ---------------------------------------------------------------------------


class WhpxError(RuntimeError):
    """Raised when a WinHvPlatform API call returns a failing HRESULT."""

    def __init__(self, api_name: str, hresult: int) -> None:
        self.api_name = api_name
        self.hresult = hresult
        self.hresult_hex = f"0x{hresult & 0xFFFFFFFF:08x}"
        super().__init__(f"{api_name} failed with HRESULT {self.hresult_hex}")


def _check_hr(api_name: str, hr: int) -> None:
    if hr < 0:
        raise WhpxError(api_name, hr)


class WhpxApi:
    """Thin typed binding over ``WinHvPlatform.dll`` and ``kernel32.dll``."""

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise OSError("WHPX requires Windows")

        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.whpx = ctypes.WinDLL("WinHvPlatform", use_last_error=False)

        self.kernel32.VirtualAlloc.argtypes = [
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.c_uint32,
            ctypes.c_uint32,
        ]
        self.kernel32.VirtualAlloc.restype = ctypes.c_void_p

        self.kernel32.VirtualFree.argtypes = [
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.c_uint32,
        ]
        self.kernel32.VirtualFree.restype = wintypes.BOOL

        self.kernel32.GetCurrentProcess.argtypes = []
        self.kernel32.GetCurrentProcess.restype = wintypes.HANDLE

        self.kernel32.K32GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        self.kernel32.K32GetProcessMemoryInfo.restype = wintypes.BOOL

        self.whpx.WHvGetCapability.argtypes = [
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
        ]
        self.whpx.WHvGetCapability.restype = ctypes.c_int32

        self.whpx.WHvCreatePartition.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
        self.whpx.WHvCreatePartition.restype = ctypes.c_int32

        self.whpx.WHvSetupPartition.argtypes = [ctypes.c_void_p]
        self.whpx.WHvSetupPartition.restype = ctypes.c_int32

        self.whpx.WHvDeletePartition.argtypes = [ctypes.c_void_p]
        self.whpx.WHvDeletePartition.restype = ctypes.c_int32

        self.whpx.WHvSetPartitionProperty.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
        ]
        self.whpx.WHvSetPartitionProperty.restype = ctypes.c_int32

        self.whpx.WHvGetPartitionProperty.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
        ]
        self.whpx.WHvGetPartitionProperty.restype = ctypes.c_int32

        self.whpx.WHvMapGpaRange.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_uint64,
            ctypes.c_uint64,
            ctypes.c_uint32,
        ]
        self.whpx.WHvMapGpaRange.restype = ctypes.c_int32

        self.whpx.WHvUnmapGpaRange.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint64,
            ctypes.c_uint64,
        ]
        self.whpx.WHvUnmapGpaRange.restype = ctypes.c_int32

        self.whpx.WHvCreateVirtualProcessor.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
        ]
        self.whpx.WHvCreateVirtualProcessor.restype = ctypes.c_int32

        self.whpx.WHvDeleteVirtualProcessor.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
        ]
        self.whpx.WHvDeleteVirtualProcessor.restype = ctypes.c_int32

        self.whpx.WHvRunVirtualProcessor.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
        ]
        self.whpx.WHvRunVirtualProcessor.restype = ctypes.c_int32

        self.whpx.WHvCancelRunVirtualProcessor.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
        ]
        self.whpx.WHvCancelRunVirtualProcessor.restype = ctypes.c_int32

        self.whpx.WHvSetVirtualProcessorRegisters.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint32,
            ctypes.POINTER(WHV_REGISTER_VALUE),
        ]
        self.whpx.WHvSetVirtualProcessorRegisters.restype = ctypes.c_int32

        self.whpx.WHvGetVirtualProcessorRegisters.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint32,
            ctypes.POINTER(WHV_REGISTER_VALUE),
        ]
        self.whpx.WHvGetVirtualProcessorRegisters.restype = ctypes.c_int32

    def get_process_memory(self) -> dict[str, int]:
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        ok = self.kernel32.K32GetProcessMemoryInfo(
            self.kernel32.GetCurrentProcess(),
            ctypes.byref(counters),
            counters.cb,
        )
        if not ok:
            return {"working_set_bytes": 0, "peak_working_set_bytes": 0}
        return {
            "working_set_bytes": int(counters.WorkingSetSize),
            "peak_working_set_bytes": int(counters.PeakWorkingSetSize),
        }

    def query_capabilities(self) -> dict[str, Any]:
        cap = WHV_CAPABILITY()
        written = ctypes.c_uint32(0)

        hr = self.whpx.WHvGetCapability(
            WHvCapabilityCodeHypervisorPresent,
            ctypes.byref(cap),
            ctypes.sizeof(cap),
            ctypes.byref(written),
        )
        _check_hr("WHvGetCapability(HypervisorPresent)", hr)
        present = bool(cap.HypervisorPresent)

        result: dict[str, Any] = {
            "hypervisor_present": present,
            "features_hex": None,
            "extended_vm_exits_hex": None,
            "exception_exit_supported": False,
            "exception_exit_bitmap_hex": None,
            "ud_exception_exit_supported": False,
            "processor_vendor": "unknown",
        }
        if not present:
            return result

        cap = WHV_CAPABILITY()
        hr = self.whpx.WHvGetCapability(
            WHvCapabilityCodeFeatures,
            ctypes.byref(cap),
            ctypes.sizeof(cap),
            ctypes.byref(written),
        )
        if hr >= 0:
            result["features_hex"] = f"0x{cap.Features:016x}"

        cap = WHV_CAPABILITY()
        hr = self.whpx.WHvGetCapability(
            WHvCapabilityCodeExtendedVmExits,
            ctypes.byref(cap),
            ctypes.sizeof(cap),
            ctypes.byref(written),
        )
        if hr >= 0:
            result["extended_vm_exits_hex"] = f"0x{cap.ExtendedVmExits:016x}"
            result["exception_exit_supported"] = bool(
                cap.ExtendedVmExits & WHV_EXTENDED_VM_EXIT_EXCEPTION
            )

        cap = WHV_CAPABILITY()
        hr = self.whpx.WHvGetCapability(
            WHvCapabilityCodeExceptionExitBitmap,
            ctypes.byref(cap),
            ctypes.sizeof(cap),
            ctypes.byref(written),
        )
        if hr >= 0:
            result["exception_exit_bitmap_hex"] = f"0x{cap.ExceptionExitBitmap:016x}"
            result["ud_exception_exit_supported"] = bool(
                result["exception_exit_supported"]
                and (cap.ExceptionExitBitmap & WHV_EXCEPTION_BITMAP_UD)
            )

        cap = WHV_CAPABILITY()
        hr = self.whpx.WHvGetCapability(
            WHvCapabilityCodeProcessorVendor,
            ctypes.byref(cap),
            ctypes.sizeof(cap),
            ctypes.byref(written),
        )
        if hr >= 0:
            result["processor_vendor"] = PROCESSOR_VENDOR_NAMES.get(
                int(cap.ProcessorVendor), f"vendor_{cap.ProcessorVendor}"
            )

        return result


def is_whpx_present() -> bool:
    """Return True iff Windows WHPX reports HypervisorPresent == 1."""
    if sys.platform != "win32":
        return False
    try:
        api = WhpxApi()
        return bool(api.query_capabilities()["hypervisor_present"])
    except OSError:
        return False
    except WhpxError:
        return False


def _query_defender_realtime() -> bool | None:
    """Read-only check of Microsoft Defender Real-Time Protection status."""
    if sys.platform != "win32":
        return None
    try:
        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "(Get-MpComputerStatus).RealTimeProtectionEnabled",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    raw = proc.stdout.strip().lower()
    if raw == "true":
        return True
    if raw == "false":
        return False
    return None


def _make_segment(base: int, limit: int, selector: int, attrs: int) -> WHV_REGISTER_VALUE:
    val = WHV_REGISTER_VALUE()
    val.Segment.Base = base
    val.Segment.Limit = limit
    val.Segment.Selector = selector
    val.Segment.Attributes = attrs
    return val


def _make_reg64(value: int) -> WHV_REGISTER_VALUE:
    val = WHV_REGISTER_VALUE()
    val.Reg64 = value
    return val


def _set_real_mode_regs(api: WhpxApi, partition: ctypes.c_void_p) -> None:
    names = (ctypes.c_uint32 * 7)(
        WHvX64RegisterCs,
        WHvX64RegisterDs,
        WHvX64RegisterEs,
        WHvX64RegisterSs,
        WHvX64RegisterRip,
        WHvX64RegisterRflags,
        WHvX64RegisterRax,
    )
    values = (WHV_REGISTER_VALUE * 7)(
        _make_segment(0, 0xFFFF, 0, REAL_MODE_CS_ATTRS),
        _make_segment(0, 0xFFFF, 0, REAL_MODE_DS_ATTRS),
        _make_segment(0, 0xFFFF, 0, REAL_MODE_DS_ATTRS),
        _make_segment(0, 0xFFFF, 0, REAL_MODE_DS_ATTRS),
        _make_reg64(0x0000),
        _make_reg64(0x02),
        _make_reg64(0x00),
    )
    hr = api.whpx.WHvSetVirtualProcessorRegisters(partition, 0, names, 7, values)
    _check_hr("WHvSetVirtualProcessorRegisters(init)", hr)


def _get_rax(api: WhpxApi, partition: ctypes.c_void_p) -> int:
    name = (ctypes.c_uint32 * 1)(WHvX64RegisterRax)
    val = (WHV_REGISTER_VALUE * 1)()
    hr = api.whpx.WHvGetVirtualProcessorRegisters(partition, 0, name, 1, val)
    _check_hr("WHvGetVirtualProcessorRegisters(RAX)", hr)
    return int(val[0].Reg64)


def _set_rip(api: WhpxApi, partition: ctypes.c_void_p, rip: int) -> None:
    name = (ctypes.c_uint32 * 1)(WHvX64RegisterRip)
    val = (WHV_REGISTER_VALUE * 1)(_make_reg64(rip))
    hr = api.whpx.WHvSetVirtualProcessorRegisters(partition, 0, name, 1, val)
    _check_hr("WHvSetVirtualProcessorRegisters(RIP)", hr)


def _configure_ud_exit(api: WhpxApi, partition: ctypes.c_void_p) -> tuple[bool, str | None]:
    """Enable #UD (invalid opcode) exception VM exit before partition setup."""
    try:
        ext_prop = WHV_PARTITION_PROPERTY()
        ext_prop.ExtendedVmExits = WHV_EXTENDED_VM_EXIT_EXCEPTION
        hr = api.whpx.WHvSetPartitionProperty(
            partition,
            WHvPartitionPropertyCodeExtendedVmExits,
            ctypes.byref(ext_prop),
            ctypes.sizeof(ext_prop),
        )
        _check_hr("WHvSetPartitionProperty(ExtendedVmExits)", hr)

        bmp_prop = WHV_PARTITION_PROPERTY()
        bmp_prop.ExceptionExitBitmap = WHV_EXCEPTION_BITMAP_UD
        hr = api.whpx.WHvSetPartitionProperty(
            partition,
            WHvPartitionPropertyCodeExceptionExitBitmap,
            ctypes.byref(bmp_prop),
            ctypes.sizeof(bmp_prop),
        )
        _check_hr("WHvSetPartitionProperty(ExceptionExitBitmap)", hr)
        return True, None
    except WhpxError as exc:
        return False, str(exc)


def _start_cancel_thread(
    api: WhpxApi,
    partition_val: int | None,
    cancel_after_ms: int,
    started_event: threading.Event,
    stop_event: threading.Event,
    cancel_state: dict[str, Any],
) -> threading.Thread:
    """Spawn background thread calling WHvCancelRunVirtualProcessor after delay."""

    def _cancel_worker() -> None:
        if not started_event.wait(timeout=5.0):
            return
        if stop_event.wait(timeout=cancel_after_ms / 1000.0):
            return
        cancel_state["cancel_requested"] = True
        cancel_state["cancel_called_at"] = time.perf_counter()
        try:
            c_hr = api.whpx.WHvCancelRunVirtualProcessor(
                ctypes.c_void_p(partition_val), 0, 0
            )
            cancel_state["cancel_hresult"] = f"0x{c_hr & 0xFFFFFFFF:08x}"
        except Exception as exc:  # pragma: no cover - defensive
            cancel_state["cancel_error"] = type(exc).__name__

    thread = threading.Thread(
        target=_cancel_worker,
        name="whpx-cancel-controller",
        daemon=True,
    )
    thread.start()
    return thread


def _handle_io_port_exit(
    api: WhpxApi,
    partition: ctypes.c_void_p,
    exit_ctx: WHV_RUN_VP_EXIT_CONTEXT,
    captured_bytes: bytearray,
) -> None:
    """Capture OUT bytes written to DEBUG_PORT and advance guest RIP."""
    io = exit_ctx.Detail.IoPortAccess
    if io.is_write and io.PortNumber == DEBUG_PORT:
        width = max(1, min(io.access_size or 1, 4))
        val = int(io.Rax)
        for i in range(width):
            captured_bytes.append((val >> (8 * i)) & 0xFF)
    insn_len = exit_ctx.VpContext.instruction_length or int(io.InstructionByteCount)
    if insn_len == 0:
        raise RuntimeError("IoPortAccess exit had zero instruction length")
    _set_rip(api, partition, int(exit_ctx.VpContext.Rip) + insn_len)


def _run_vp_loop(
    api: WhpxApi,
    partition: ctypes.c_void_p,
    max_exits: int,
    started_event: threading.Event,
) -> dict[str, Any]:
    """Execute vCPU 0 until terminal exit or ``max_exits`` cap."""
    exit_ctx = WHV_RUN_VP_EXIT_CONTEXT()
    captured_bytes = bytearray()
    exit_count = 0
    final_exit_reason = WHvRunVpExitReasonNone
    final_rip: int | None = None
    exception_type: int | None = None
    exception_error_code: int | None = None
    cancel_reason: int | None = None

    t_run_start = time.perf_counter()
    exited_at = t_run_start
    started_event.set()

    for _ in range(max_exits):
        hr = api.whpx.WHvRunVirtualProcessor(
            partition,
            0,
            ctypes.byref(exit_ctx),
            ctypes.sizeof(exit_ctx),
        )
        exited_at = time.perf_counter()
        _check_hr("WHvRunVirtualProcessor", hr)
        exit_count += 1
        final_exit_reason = int(exit_ctx.ExitReason)
        final_rip = int(exit_ctx.VpContext.Rip)

        if final_exit_reason == WHvRunVpExitReasonX64IoPortAccess:
            _handle_io_port_exit(api, partition, exit_ctx, captured_bytes)
            continue
        if final_exit_reason == WHvRunVpExitReasonException:
            exc_ctx = exit_ctx.Detail.VpException
            exception_type = int(exc_ctx.ExceptionType)
            exception_error_code = int(exc_ctx.ErrorCode)
            break
        if final_exit_reason == WHvRunVpExitReasonCanceled:
            cancel_reason = int(exit_ctx.Detail.CancelReason.CancelReason)
            break
        break

    return {
        "captured_bytes": captured_bytes,
        "exit_count": exit_count,
        "final_exit_reason": final_exit_reason,
        "final_rip": final_rip,
        "exception_type": exception_type,
        "exception_error_code": exception_error_code,
        "cancel_reason": cancel_reason,
        "run_ms": (exited_at - t_run_start) * 1000.0,
        "exited_at": exited_at,
        "final_rax": _get_rax(api, partition),
    }


def _teardown_partition(
    api: WhpxApi,
    partition: ctypes.c_void_p,
    guest_ram: ctypes.c_void_p,
    *,
    vp_created: bool,
    gpa_mapped: bool,
) -> tuple[float, list[str]]:
    """Release vCPU, GPA mapping, partition handle, and guest RAM."""
    errors: list[str] = []
    t_start = time.perf_counter()
    if vp_created and partition.value:
        hr = api.whpx.WHvDeleteVirtualProcessor(partition, 0)
        if hr < 0:
            errors.append(f"WHvDeleteVirtualProcessor:0x{hr & 0xFFFFFFFF:08x}")
    if gpa_mapped and partition.value:
        hr = api.whpx.WHvUnmapGpaRange(partition, 0, GUEST_RAM_SIZE)
        if hr < 0:
            errors.append(f"WHvUnmapGpaRange:0x{hr & 0xFFFFFFFF:08x}")
    if partition.value:
        hr = api.whpx.WHvDeletePartition(partition)
        if hr < 0:
            errors.append(f"WHvDeletePartition:0x{hr & 0xFFFFFFFF:08x}")
    if guest_ram.value and not api.kernel32.VirtualFree(guest_ram, 0, MEM_RELEASE):
        errors.append(f"VirtualFree:{ctypes.get_last_error()}")
    return (time.perf_counter() - t_start) * 1000.0, errors


def _setup_partition_and_vp(
    api: WhpxApi,
    payload: bytes,
    *,
    enable_ud_exception_exit: bool,
) -> tuple[ctypes.c_void_p, ctypes.c_void_p, bool, bool, bool, str | None]:
    """Create, configure, map GPA RAM, and initialize real-mode vCPU 0."""
    partition = ctypes.c_void_p(None)
    guest_ram = ctypes.c_void_p(None)
    gpa_mapped = False
    vp_created = False
    ud_configured = False
    ud_error: str | None = None

    try:
        _check_hr("WHvCreatePartition", api.whpx.WHvCreatePartition(ctypes.byref(partition)))
        prop = WHV_PARTITION_PROPERTY()
        prop.ProcessorCount = 1
        _check_hr(
            "WHvSetPartitionProperty(ProcessorCount)",
            api.whpx.WHvSetPartitionProperty(
                partition,
                WHvPartitionPropertyCodeProcessorCount,
                ctypes.byref(prop),
                ctypes.sizeof(prop),
            ),
        )
        if enable_ud_exception_exit:
            ud_configured, ud_error = _configure_ud_exit(api, partition)

        _check_hr("WHvSetupPartition", api.whpx.WHvSetupPartition(partition))

        addr = api.kernel32.VirtualAlloc(
            None, GUEST_RAM_SIZE, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE
        )
        if not addr:
            raise RuntimeError(f"VirtualAlloc failed with Win32 error {ctypes.get_last_error()}")
        guest_ram = ctypes.c_void_p(addr)
        ctypes.memmove(guest_ram, payload, len(payload))

        _check_hr(
            "WHvMapGpaRange",
            api.whpx.WHvMapGpaRange(partition, guest_ram, 0, GUEST_RAM_SIZE, WHV_MAP_GPA_RWX),
        )
        gpa_mapped = True
        _check_hr("WHvCreateVirtualProcessor", api.whpx.WHvCreateVirtualProcessor(partition, 0, 0))
        vp_created = True
        _set_real_mode_regs(api, partition)
        return partition, guest_ram, gpa_mapped, vp_created, ud_configured, ud_error
    except Exception:
        _teardown_partition(api, partition, guest_ram, vp_created=vp_created, gpa_mapped=gpa_mapped)
        raise


def _run_payload(
    api: WhpxApi,
    payload: bytes,
    *,
    enable_ud_exception_exit: bool = False,
    cancel_after_ms: int | None = None,
    max_exits: int = MAX_EXITS_PER_RUN,
) -> dict[str, Any]:
    """Create a fresh WHPX partition, run ``payload``, and tear down completely."""
    if len(payload) > GUEST_RAM_SIZE:
        raise ValueError("Payload exceeds guest RAM size")

    t_total_start = time.perf_counter()
    partition, guest_ram, gpa_mapped, vp_created, ud_configured, ud_error = (
        _setup_partition_and_vp(
            api, payload, enable_ud_exception_exit=enable_ud_exception_exit
        )
    )
    create_setup_ms = (time.perf_counter() - t_total_start) * 1000.0

    started_event = threading.Event()
    stop_event = threading.Event()
    cancel_state: dict[str, Any] = {
        "cancel_requested": False,
        "cancel_called_at": None,
        "cancel_hresult": None,
        "cancel_error": None,
    }
    cancel_thread: threading.Thread | None = None

    try:
        if cancel_after_ms is not None:
            cancel_thread = _start_cancel_thread(
                api, partition.value, cancel_after_ms, started_event, stop_event, cancel_state
            )
        loop_res = _run_vp_loop(api, partition, max_exits, started_event)
    finally:
        stop_event.set()
        if cancel_thread is not None:
            cancel_thread.join(timeout=2.0)
        teardown_ms, teardown_errors = _teardown_partition(
            api, partition, guest_ram, vp_created=vp_created, gpa_mapped=gpa_mapped
        )

    total_ms = (time.perf_counter() - t_total_start) * 1000.0
    cancel_latency_ms: float | None = None
    if cancel_state["cancel_called_at"] is not None:
        cancel_latency_ms = round(
            max(0.0, (loop_res["exited_at"] - cancel_state["cancel_called_at"]) * 1000.0), 3
        )

    captured = loop_res["captured_bytes"]
    reason = loop_res["final_exit_reason"]
    final_rip = loop_res["final_rip"]
    final_rax = loop_res["final_rax"]

    return {
        "output_ascii": captured.decode("ascii", errors="replace"),
        "output_hex": captured.hex(),
        "exit_reason_code": f"0x{reason:04x}",
        "exit_reason": EXIT_REASON_NAMES.get(reason, "other"),
        "exit_count": loop_res["exit_count"],
        "final_rip": f"0x{final_rip:04x}" if final_rip is not None else None,
        "final_rax": f"0x{final_rax & 0xFFFFFFFFFFFFFFFF:016x}" if final_rax is not None else None,
        "exception_type": loop_res["exception_type"],
        "exception_error_code": loop_res["exception_error_code"],
        "ud_exit_configured": ud_configured,
        "ud_exit_config_error": ud_error,
        "cancel_requested": bool(cancel_state["cancel_requested"]),
        "cancel_reason": loop_res["cancel_reason"],
        "cancel_hresult": cancel_state["cancel_hresult"],
        "cancel_latency_ms": cancel_latency_ms,
        "create_setup_ms": round(create_setup_ms, 3),
        "run_ms": round(loop_res["run_ms"], 3),
        "teardown_ms": round(teardown_ms, 3),
        "total_ms": round(total_ms, 3),
        "teardown_clean": len(teardown_errors) == 0,
        "teardown_errors": teardown_errors,
    }


def run_pass_test(api: WhpxApi) -> dict[str, Any]:
    """Run real x86 payload writing 'OK' to port 0xE9 and executing HLT."""
    res = _run_payload(api, PAYLOAD_PASS_OK)
    passed = (
        res["output_ascii"] == "OK"
        and res["exit_reason"] == "halt"
        and res["teardown_clean"]
    )
    return {
        "name": "pass_ok_hlt",
        "passed": passed,
        "expected_output": "OK",
        "expected_exit": "halt",
        **res,
    }


def run_fail_test(api: WhpxApi, *, ud_supported: bool) -> dict[str, Any]:
    """Run deliberately failing payload ('ERR' + AX=0xDEAD + UD2)."""
    res = _run_payload(
        api,
        PAYLOAD_FAIL_ERR_UD2,
        enable_ud_exception_exit=ud_supported,
    )
    is_ud_exit = (
        res["exit_reason"] == "exception"
        and res["exception_type"] == WHvX64ExceptionTypeInvalidOpcodeFault
    )
    is_unrecoverable = res["exit_reason"] == "unrecoverable_exception"
    sentinel_set = res["final_rax"] is not None and (int(res["final_rax"], 16) & 0xFFFF) == 0xDEAD
    failure_classified = is_ud_exit or is_unrecoverable
    passed = (
        res["output_ascii"] == "ERR"
        and failure_classified
        and sentinel_set
        and res["teardown_clean"]
    )
    classification = (
        "invalid_opcode_exception_exit"
        if is_ud_exit
        else ("unrecoverable_exception_triple_fault" if is_unrecoverable else "unclassified")
    )
    return {
        "name": "fail_err_ud2",
        "passed": passed,
        "expected_output": "ERR",
        "expected_sentinel_ax": "0xdead",
        "sentinel_matched": sentinel_set,
        "failure_classification": classification,
        "guest_exit_nonzero": failure_classified,
        "host_impact": "none",
        **res,
    }


def run_cancel_test(
    api: WhpxApi,
    *,
    cancel_delay_ms: int = DEFAULT_CANCEL_DELAY_MS,
    threshold_ms: float = CANCEL_THRESHOLD_MS,
) -> dict[str, Any]:
    """Run infinite loop (EB FE) and cancel via WHvCancelRunVirtualProcessor."""
    res = _run_payload(api, PAYLOAD_INFINITE_LOOP, cancel_after_ms=cancel_delay_ms)
    latency_ok = (
        res["cancel_latency_ms"] is not None and res["cancel_latency_ms"] <= threshold_ms
    )
    passed = (
        res["cancel_requested"]
        and res["exit_reason"] == "canceled"
        and res["cancel_reason"] == WHV_RUN_VP_CANCEL_REASON_USER
        and latency_ok
        and res["teardown_clean"]
    )
    return {
        "name": "cancel_infinite_loop",
        "passed": passed,
        "cancel_delay_ms": cancel_delay_ms,
        "threshold_ms": threshold_ms,
        "latency_within_threshold": latency_ok,
        **res,
    }


def run_cold_start_benchmark(
    api: WhpxApi,
    *,
    iterations: int = BENCHMARK_ITERATIONS,
) -> dict[str, Any]:
    """Run N independent WHPX partition cold-start & teardown cycles."""
    rss_before = api.get_process_memory()
    samples: list[dict[str, Any]] = []
    totals_ms: list[float] = []
    create_setup_samples: list[float] = []
    teardown_samples: list[float] = []

    for idx in range(1, iterations + 1):
        res = _run_payload(api, PAYLOAD_PASS_OK)
        ok = (
            res["output_ascii"] == "OK"
            and res["exit_reason"] == "halt"
            and res["teardown_clean"]
        )
        samples.append({
            "iteration": idx,
            "ok": ok,
            "total_ms": res["total_ms"],
            "create_setup_ms": res["create_setup_ms"],
            "run_ms": res["run_ms"],
            "teardown_ms": res["teardown_ms"],
            "teardown_clean": res["teardown_clean"],
        })
        totals_ms.append(res["total_ms"])
        create_setup_samples.append(res["create_setup_ms"])
        teardown_samples.append(res["teardown_ms"])

    rss_after = api.get_process_memory()
    rss_delta = rss_after["working_set_bytes"] - rss_before["working_set_bytes"]
    all_ok = all(s["ok"] for s in samples)

    return {
        "name": "cold_start_teardown_5x",
        "passed": all_ok,
        "iterations": iterations,
        "samples_ms": totals_ms,
        "min_ms": round(min(totals_ms), 3),
        "median_ms": round(statistics.median(totals_ms), 3),
        "max_ms": round(max(totals_ms), 3),
        "mean_ms": round(statistics.mean(totals_ms), 3),
        "create_setup_median_ms": round(statistics.median(create_setup_samples), 3),
        "teardown_median_ms": round(statistics.median(teardown_samples), 3),
        "rss_before_bytes": rss_before["working_set_bytes"],
        "rss_after_bytes": rss_after["working_set_bytes"],
        "rss_delta_bytes": rss_delta,
        "rss_delta_kib": round(rss_delta / 1024.0, 2),
        "peak_working_set_bytes": rss_after["peak_working_set_bytes"],
        "peak_working_set_mib": round(rss_after["peak_working_set_bytes"] / (1024.0 * 1024.0), 2),
        "cycles": samples,
    }


def run_tier1_suite(*, iterations: int = BENCHMARK_ITERATIONS) -> dict[str, Any]:
    """Execute the complete Tier 1 native WHPX vertical slice suite."""
    struct_sizes = verify_struct_sizes()
    defender_rt = _query_defender_realtime()

    if not is_whpx_present():
        return {
            "tier1_status": "skipped_whpx_unavailable",
            "sanitized": True,
            "is_admin": False,
            "uac_prompts": 0,
            "docker_used": False,
            "wsl_used": False,
            "defender_realtime_protection": defender_rt,
            "struct_sizes": struct_sizes,
            "capabilities": {"hypervisor_present": False},
            "tests": {},
            "all_passed": False,
        }

    api = WhpxApi()
    caps = api.query_capabilities()
    pass_res = run_pass_test(api)
    fail_res = run_fail_test(api, ud_supported=bool(caps["ud_exception_exit_supported"]))
    cancel_res = run_cancel_test(api)
    bench_res = run_cold_start_benchmark(api, iterations=iterations)

    all_passed = (
        pass_res["passed"]
        and fail_res["passed"]
        and cancel_res["passed"]
        and bench_res["passed"]
    )

    is_admin: bool | None = None
    try:
        is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except OSError:
        is_admin = None

    return {
        "tier1_status": "passed" if all_passed else "failed",
        "sanitized": True,
        "execution_mode": "native_whpx_winhvplatform_ctypes",
        "is_admin": is_admin,
        "uac_prompts": 0,
        "downloads_bytes": 0,
        "docker_used": False,
        "wsl_used": False,
        "guest_ram_bytes": GUEST_RAM_SIZE,
        "defender_realtime_protection": defender_rt,
        "struct_sizes": struct_sizes,
        "capabilities": caps,
        "tests": {
            "pass_ok_hlt": pass_res,
            "fail_err_ud2": fail_res,
            "cancel_infinite_loop": cancel_res,
            "cold_start_teardown_5x": bench_res,
        },
        "all_passed": all_passed,
    }


def _build_combined_report(*, include_tier2: bool = True) -> dict[str, Any]:
    tier1 = run_tier1_suite()
    report: dict[str, Any] = {
        "schema_version": "1.0.0",
        "phase": "01.2_01.4",
        "captured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "sanitized": True,
        "tier1_status": tier1["tier1_status"],
        "tier1": tier1,
    }
    if include_tier2:
        script_dir = Path(__file__).resolve().parent
        if str(script_dir) not in sys.path:
            sys.path.insert(0, str(script_dir))
        from linux_guest_slice import evaluate_tier2_status

        tier2 = evaluate_tier2_status()
        report["tier2_status"] = tier2["tier2_status"]
        report["tier2"] = tier2
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run native WHPX Tier 1 vertical slice and optional Tier 2 check."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Write sanitized JSON results to this path.",
    )
    parser.add_argument(
        "--tier1-only",
        action="store_true",
        help="Skip Tier 2 Linux guest harness status check.",
    )
    args = parser.parse_args(argv)

    report = _build_combined_report(include_tier2=not args.tier1_only)
    text = json.dumps(report, indent=2)

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)

    if report["tier1_status"] == "failed":
        return 1
    return 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    raise SystemExit(main())
