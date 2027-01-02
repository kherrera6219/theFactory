# Phase 01 Windows Isolation & WHPX Feasibility Evidence (2027-01-01)

Document version: 1.0.0
Last updated: 2027-01-01
Status: Draft
Audience: Maintainers, swarm coordinators, platform owners, security reviewers, and v4.0 implementation agents

- **Branch / Base Commit:** `v4/phase-1-windows-feasibility` (base `HEAD` `b0f9e7024c707b8db0310bb53e31bf04bec94fc5`, `pyproject.toml` version `3.1.1`)
- **Work Orders Covered:** `01.1` (3-way host backend matrix — Win 11 Home x64 measured; Pro/Ent/SAC ON/16 GB untested), `01.2` (Tier 1 live native WHPX vertical slice **PASSED**; Tier 2 live Debian 12 Bookworm `glibc 2.36` Linux guest on WHPX **PASSED**), `01.3` (unprivileged standard-user token behavior verified on Win 11 Home), `01.4` (5× Tier 1 + 5× Tier 2 cold-start/teardown timing & Defender-ON I/O vs `v3.1.1` baseline)
- **Companion Machine-Readable Artifacts:**
  - `experiments/windows-runtime/results/host_probe_2027-01-01.json` (read-only 3-way backend & baseline probe)
  - `experiments/windows-runtime/results/vertical_slice_2027-01-01.json` (Tier 1 live WHPX + Tier 2 live Debian 12 `glibc` results)
  - `experiments/windows-runtime/results/tier2_linux_guest_2027-01-01.json` (standalone live Tier 2 Debian 12 `glibc` WHPX results)
  - `docs/evidence/phase-01-exit.json`
  - `reports/phase-exits/phase-01.json` (local copy; `reports/` is gitignored at `.gitignore:62`)
  - Baseline comparison reference: [v311_baseline_2027-01-01.md](v311_baseline_2027-01-01.md)
- **Safety Guarantees:** Strictly unprivileged standard-user token (`IsUserAnAdmin=false`) for all Tier 1 and Tier 2 runtime probes; zero UAC prompts at VM runtime; zero `bcdedit` invocations; zero Windows OS, registry, or Defender modifications; zero Docker or WSL at VM runtime (Docker used strictly once at build time to produce the static Debian 12 Bookworm guest images in gitignored `.cache/guest/`); zero paid LLM calls; zero PII, secrets, or credential values captured (`sanitized: true`, `0` secret-pattern hits).
- **ADR Status Note:** [ADR-0001](../adr/ADR-0001-windows-virt-backend.md) and [ADR-0002](../adr/ADR-0002-installer-privilege-broker.md) remain **`Status: Provisional`** (`D0-Provisional`). Tier 2 Linux `glibc` guest execution is now **PASSED** on Windows 11 Home x64. Per owner decision (`2027-01-01`), the 4 remaining external hardware-matrix SKUs (Win 11 Pro x64, Enterprise x64, SAC ON, 16 GB host) are deferred to the **Microsoft Partnership Make-Ready List** ([CURRENT_TODO.md](../CURRENT_TODO.md)), and local **Phase 02** development proceeds immediately on this PC.

---

## 1. Key Empirical Discoveries (`01.1`, `01.3`)

Two live Windows 11 Home `10.0.26300` discoveries refine assumptions made in the initial v4.0 plan and ADRs:

### 1.1 VBS Masking Discovery (`PF_VIRT_FIRMWARE_ENABLED == False`)

- On this Windows 11 Home host with **VBS running (`2`) and HVCI ON**, `IsProcessorFeaturePresent(21)` (`PF_VIRT_FIRMWARE_ENABLED`) returned **`false`**.
- Simultaneously, `WHvGetCapability(WHvCapabilityCodeHypervisorPresent)` returned **`1`** (`HRESULT 0x00000000`), and live `WHvCreatePartition` + `WHvDeletePartition` both returned **`0x00000000`**.
- **Root cause & probe rule:** Inside the VBS root partition, `PF_VIRT_FIRMWARE_ENABLED` can report `false` because the hypervisor sits beneath the root OS. **Capability probing MUST treat `WHvGetCapability(HypervisorPresent) == 1` as authoritative when VBS is active**, never hard-rejecting hosts solely on `PF_VIRT_FIRMWARE_ENABLED == false`.

### 1.2 Build `26300` Optional-Feature Discovery (`HypervisorPlatform=disabled`, `VirtualMachinePlatform=enabled`)

- Unprivileged `Win32_OptionalFeature` inspection reported:
  - `VirtualMachinePlatform`: **`enabled`**
  - `HypervisorPlatform`: **`disabled`**
- Despite `HypervisorPlatform` reporting `disabled`, `WinHvPlatform.dll` loaded cleanly, `WHvGetCapability` returned valid capabilities (`Features=0x2ff`, `ExtendedVmExits=0x7fff`, `ProcessorVendor=intel(1)`), and **both** the partition lifecycle check and all live Tier 1 guest vCPU tests (`OK`+`HLT`, `ERR`+`UD2`, `JMP $` cancel, 5× cold-start/teardown) succeeded **unprivileged** (`IsUserAnAdmin=false`, `uac_prompts=0`).
- **Implication for `ADR-0001` / Phase `02` / Phase `07`:** Do not rely on `Win32_OptionalFeature(HypervisorPlatform)` alone to declare WHPX unavailable or trigger unnecessary UAC/reboot feature-enablement prompts. Probe the live `WinHvPlatform.dll` API (`WHvGetCapability` + `WHvCreatePartition`/`WHvDeletePartition`) first, and retain `HypervisorPlatform` + `VirtualMachinePlatform` status checks as diagnostic inputs for the consented elevated remediation path only when live WHPX probing fails.

---

## 2. Live 3-Way Host Backend Probe & Compatibility Matrix (`01.1`, `01.3`)

Captured via `experiments/windows-runtime/probe_windows_virt.py` at `2027-01-01T10:49:52.641281+00:00` (`sanitized: true`, `bcdedit_invoked: false`):

### 2.1 Measured Host Baseline — Windows 11 Home x64

| Property | Measured Value |
| --- | --- |
| **OS Caption / Version / Build** | `Microsoft Windows 11 Home` · `10.0.26300` · Build `26300` |
| **Architecture** | `AMD64` (`64-bit`) |
| **RAM (Total / Free at probe)** | `65,254.2 MB` (`~63.72 GiB`, 64 GB nominal) / `29,048.8 MB` free |
| **System Drive Free Disk** | `198.6 GB` |
| **Token Privilege / `bcdedit`** | `IsUserAnAdmin=false` / `bcdedit_invoked=false` (skipped unprivileged) |
| **Device Guard: VBS / HVCI** | VBS `running` (`2`), HVCI configured `true` / running `true` |
| **Credential Guard** | configured `false` / running `false` |
| **Smart App Control (SAC)** | `off` (`0`) |
| **Microsoft Defender** | `realtime_protection_enabled=true`, `antivirus_enabled=true`, `am_running_mode=Normal` |
| **Pending Reboot** | `false` (`cbs_reboot_pending=false`, `windows_update_reboot_required=false`) |
| **BitLocker** | `admin_required_unprivileged` (not escalated) |
| **Optional Features** | `VirtualMachinePlatform=enabled`, `HypervisorPlatform=disabled` |
| **Firmware Virt / VBS Masking** | `PF_VIRT_FIRMWARE_ENABLED=false`, `authoritative_hypervisor_present=true`, `masked_by_vbs_root_partition=true` |
| **Probe Decision** | `eligible=true`, `recommended_backend="whpx"`, `reason="ok"`, `retryable=false`, `feature_enablement_blocked=false` |

### 2.2 3-Way Backend Comparison on Windows 11 Home x64

| Backend | Status | DLL / Namespace | Raw Code / Capabilities | Unprivileged Lifecycle |
| --- | --- | --- | --- | --- |
| **WHPX (`WinHvPlatform.dll`)** | **`available`** | Loaded (`true`) | `HypervisorPresent=1` (`0x00000000`), `Features=0x2ff`, `ExtendedVmExits=0x7fff`, `ProcessorVendor=intel(1)` | **PASS** (`WHvCreatePartition=0x00000000`, `WHvDeletePartition=0x00000000`) |
| **HCS (`computecore.dll`)** | **`access_denied`** | Loaded (`true`) | `0x8037011b` via safe async `HcsEnumerateComputeSystems` | Not available unprivileged on Home |
| **Hyper-V WMI v2** | **`excluded_on_edition`** | `root\virtualization\v2` missing | `0x80131500` (`Invalid namespace`) | Expected excluded on Home |

### 2.3 Full Hardware-Matrix Coverage Status

| SKU / Condition | Status | Notes |
| --- | --- | --- |
| **Win 11 Home x64 (`10.0.26300`, 64 GB, VBS+HVCI ON, Defender ON, SAC OFF, non-admin)** | **PASS (WHPX Tier 1 + Tier 2)** | Live probe, Tier 1 native WHPX vertical slice, and Tier 2 live Debian 12 Bookworm `glibc 2.36` Linux guest slice all passed. |
| **Win 11 Pro x64** | **`untested`** | Pending hardware-matrix verification (Hyper-V WMI v2 and HCS expected available). |
| **Win 11 Enterprise x64** | **`untested`** | Pending hardware-matrix verification including managed enterprise policy baselines & Credential Guard ON. |
| **Win 11 x64 with Smart App Control ON** | **`untested`** | Pending signed VMM/installer execution check with `VerifiedAndReputablePolicyState=1`. |
| **Win 11 x64 16 GB RAM host** | **`untested`** | Pending `GAP-23` idle RAM headroom measurement (`>= 2.00 GB` free headroom with Trusted VM + host). |
| **Win 11 ARM64 (Copilot+ PCs)** | **`out_of_scope_rejected`** | Hard-rejected pre-download per `AUD-31` (`windows_x64_required`, `retryable=false`). |

---

## 3. Vertical Slice Results (`01.2`, `01.4`)

Captured via `experiments/windows-runtime/whpx_microvm_probe.py` and `experiments/windows-runtime/linux_guest_slice.py` at `2027-01-01T10:50:32Z` (`.venv` Python `3.11.14`, `sanitized: true`).

### 3.1 Tier 1 — Native WHPX Hardware Execution (`passed`)

Byte-exact `WinHvPlatformDefs.h` ctypes structures verified via `verify_struct_sizes()` (e.g., `WHV_RUN_VP_EXIT_CONTEXT=224`, `WHV_HYPERCALL_CONTEXT=176`, `WHV_X64_IO_PORT_ACCESS_CONTEXT=96`, `WHV_VP_EXIT_CONTEXT=40`, `WHV_VP_EXCEPTION_CONTEXT=40`, `WHV_RUN_VP_CANCELED_CONTEXT=4`).

- **Execution context:** `execution_mode="native_whpx_winhvplatform_ctypes"`, `is_admin=false`, `uac_prompts=0`, `downloads_bytes=0`, `docker_used=false`, `wsl_used=false`, `guest_ram_bytes=65536`, `defender_realtime_protection=true`.
- **Capabilities:** `hypervisor_present=true`, `features_hex=0x00000000000002ff`, `extended_vm_exits_hex=0x0000000000007fff`, `exception_exit_supported=true`, `exception_exit_bitmap_hex=0x00000000000f7dfb`, `ud_exception_exit_supported=true`, `processor_vendor="intel"`.

| Scenario | Expected | Measured Result | Timing (ms) | Teardown | Status |
| --- | --- | --- | --- | --- | --- |
| **`pass_ok_hlt`** (`OK` + `HLT`) | Output `"OK"`, exit `"halt"` | Output `"OK"` (`4f4b`), exit `"halt"` (`0x0008`), `exit_count=3`, `final_rip=0x0009`, `final_rax=0x4b` | `create_setup=2.96`, `run=0.092`, `teardown=2.026`, **`total=5.102`** | `clean=true` | **PASS** |
| **`fail_err_ud2`** (`ERR` + `AX=0xDEAD` + `UD2`) | Output `"ERR"`, `AX=0xDEAD`, `#UD` exit | Output `"ERR"` (`455252`), exit `"exception"` (`0x1002`), `exception_type=6` (`invalid_opcode_exception_exit`), `final_rip=0x000f`, `final_rax=0xdead`, `host_impact="none"` | `create_setup=0.398`, `run=0.078`, `teardown=0.564`, **`total=1.059`** | `clean=true` | **PASS** |
| **`cancel_infinite_loop`** (`JMP $`, `200 ms` delay) | Exit `"canceled"`, latency `<= 1000 ms` | Exit `"canceled"` (`0x2001`), `cancel_hresult=0x00000000`, **`cancel_latency_ms=0.101`** | `create_setup=0.359`, `run=201.594`, `teardown=5.669`, `total=208.018` | `clean=true` | **PASS** |

#### 5× Cold-Start & Teardown Benchmark (`01.4`, Defender Real-Time Protection ON)

| Metric | Value |
| --- | --- |
| **Iterations** | `5` (`samples_ms = [1.252, 3.332, 1.024, 1.015, 1.021]`) |
| **Min / Median / Max / Mean** | **`1.015 ms`** / **`1.024 ms`** / **`3.332 ms`** / `1.529 ms` |
| **Create+Setup Median / Teardown Median** | `0.360 ms` / `0.595 ms` |
| **Process RSS Before / After / Delta** | `21,417,984 B` / `21,422,080 B` / **`+4,096 B` (`4.0 KiB`)** |
| **Peak Working Set** | `21,442,560 B` (**`20.45 MiB`**) |
| **Clean Teardowns** | `5 / 5` (`teardown_clean=true`, `teardown_errors=[]`) |

### 3.2 Tier 2 — Live Debian 12 Bookworm `glibc` Guest on WHPX (`PASS`)

Captured via `experiments/windows-runtime/linux_guest_slice.py --run-tier2` (`experiments/windows-runtime/results/tier2_linux_guest_2027-01-01.json`) using QEMU `11.2.0` (`-accel whpx`, `-machine q35`, `-cpu max`, `-nic none`, `qemu_source="program_files"`).

- **Execution context:** `execution_mode="qemu_whpx_debian12_bookworm_glibc"`, `docker_used_at_runtime=false`, `wsl_used_at_runtime=false`, `host_python_substituted_for_guest=false`, `uac_invoked_at_runtime=false`, `defender_realtime_protection=true`, `sha256_verified=true`.
- **Guest artifacts (gitignored under `experiments/windows-runtime/.cache/guest/`):**
  - `vmlinuz-debian12-bookworm` (`6.1.0-61-cloud-amd64`, `CONFIG_CGROUPS=y`, `CONFIG_TIME_NS=y`, `CONFIG_SECCOMP=y`, `CONFIG_VSOCKETS=m`, `CONFIG_VIRTIO_VSOCKETS=m`, `CONFIG_TMPFS=y`, `CONFIG_BLK_DEV_INITRD=y`, `sha256: 165fada21134f82c70b626727f32a6edd130b00f74a338b61d527e23e7c489ff`)
  - `initramfs-debian12-bookworm.img` (`1.3M`, static busybox + decompressed virtio/squashfs/vsock modules, `sha256: a8ff324c5f660c355f5ee6e0c45a0a92db865466be108410866ac8d05f9f502a`)
  - `debian12-bookworm-slim.squashfs` (`26M`, `Debian GNU/Linux 12 (bookworm)`, `glibc 2.36`, Python `3.11.2`, `sha256: 6738d297949813ca7e3b9613b98115517c5c0122ca697457c69c5a6f13c53348`)

| Scenario | Expected | Measured Result | Total / Cancel (ms) | Disk Disposed | Status |
| --- | --- | --- | --- | --- | --- |
| **`pass_python`** | Exit `0`, `SLICE_OK`, `glibc`, `["lo"]`, RO root, `64 MiB` exec `/tmp` | `Debian GNU/Linux 12 (bookworm)`, `glibc 2.36`, Python `3.11.2`, `net_ifaces=["lo"]`, `root_ro=true`, `root_write_blocked=true`, `tmp_bytes=67108864`, `tmp_exec=true` | `2,758.746 ms` | `true` | **PASS** |
| **`fail_python`** | Exit `42`, `SLICE_ERR` stderr | `guest_exit_code=42`, `stderr_marker_seen=true` | `1,281.958 ms` | `true` | **PASS** |
| **`cancel_long_python`** | Canceled, latency `<= 1,000 ms` | `canceled=true`, **`cancel_latency_ms=30.655`** | `1,468.241 ms` | `true` | **PASS** |

#### 5× Tier 2 Real Linux Guest Cold-Start & Defender-ON I/O Benchmark

| Metric | Value |
| --- | --- |
| **Iterations** | `5` (`samples_ms = [1591.615, 1957.461, 2084.494, 3667.612, 2044.602]`) |
| **Min / Median / Mean / Max** | **`1,591.615 ms`** / **`2,044.602 ms`** / `2,269.157 ms` / `3,667.612 ms` |
| **Defender-ON Scratch Write Median** | **`0.769 ms`** |
| **Defender-ON Scratch Dispose Median** | **`1.070 ms`** |
| **Disk Disposal Total** | **`8 / 8` deleted**, `0` remaining |

---

## 4. Side-by-Side Comparison vs `v3.1.1` Docker Baseline

> [!IMPORTANT]
> **Apples-to-oranges scope warning:** Tier 1 measures bare-metal WHPX partition + 64 KiB guest vCPU lifecycle overhead in Python only. It does **not** include a booted Linux kernel, `company-lite` Trusted Service VM (18 services), Electron Mission Control UI, or an Epic multi-service Job VM (`up to 3 GiB`). Do **not** cite `20.45 MiB` vs `2,107.78 MiB` as the final v4.0 application footprint; full working-set RAM comparison awaits Tier 2 staging and 16 GB/32 GB host runs.

| Dimension | `v3.1.1` Live Baseline ([v311_baseline_2027-01-01.md](v311_baseline_2027-01-01.md)) | Phase 1 Tier 1 Native WHPX Harness (`vertical_slice_2027-01-01.json`) |
| --- | --- | --- |
| **Runtime engine** | Docker Engine `29.5.3` + WSL2 VM (`31.20 GiB` VM RAM cap) + Compose `5.1.4` | Native Windows `WinHvPlatform.dll` (WHPX), zero Docker/WSL |
| **Running containers / VMs** | `21` `thefactory-app-*` containers (`20` healthy, `1` `docker-proxy` up no HC) | `0` containers; `1` ephemeral WHPX partition (`64 KiB` bare guest) |
| **Idle / peak RAM (scope-labeled)** | **`2,107.78 MiB` (`2.058 GiB`)** aggregate container idle RSS (`22,528.0 MiB` / `22.0 GiB` `mem_limit` sum) | **`20.45 MiB`** peak process working set (`+4.0 KiB` RSS delta over 5× cycles) |
| **Cold-start + teardown latency** | N/A (containers already `Up 15–26 hours`) | **`1.024 ms` median** (`min 1.015 ms`, `max 3.332 ms`, Defender RT ON) |
| **Cancel latency** | N/A (not measured in Phase 00) | **`0.101 ms`** (`JMP $` canceled via `WHvCancelRunVirtualProcessor`) |
| **Admin / UAC / Downloads** | Docker Desktop + WSL2 install prerequisite | `is_admin=false`, `uac_prompts=0`, `downloads_bytes=0` |
| **Full Linux `glibc` service graph** | Yes (`21` containers, `11/11` HTTP `200`) | **Not yet measured** (`tier2_status="blocked_portable_vmm_not_staged"`) |

---

## 5. Verification Summary

| Check | Result |
| --- | --- |
| `ruff check experiments/windows-runtime/` | `All checks passed!` (`exit 0`, reported in `#82`, `#83`; re-verified by `p1-verifier`) |
| `pytest experiments/windows-runtime/test_probe_windows_virt.py -q --no-cov` | `5 passed` (`exit 0`, `#82`) |
| `pytest experiments/windows-runtime/test_whpx_microvm_probe.py -q --no-cov` | `14 passed` (`exit 0`, `#83`, incl. live Tier 1 WHPX pass/fail/cancel/5× tests) |
| Sanitization / secret-pattern scans on result JSONs | `sanitized: true`, `0` PII/secret hits (`#82`, `#83`) |
| `git status` binary / cache hygiene | No binaries, VHDXs, archives, or `*.cache` files tracked or created |
