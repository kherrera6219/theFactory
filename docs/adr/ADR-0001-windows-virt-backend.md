# ADR-0001: Windows 11 Virtualization Backend Selection

Document version: 1.0.0
Last updated: 2027-01-01
Status: Provisional
Audience: Maintainers, platform owners, security reviewers, and v4.0 implementation agents

- **Decision ID:** `AD-1` (`Gate D0-Provisional`)
- **Approver:** Owner
- **Hardware-Matrix Supplier:** Platform Owner
- **Date:** 2027-01-01
- **Tracking Reference:** [theFactory v4.0 Master Execution Plan (`TF-26-007`)](../theFactory_v4_Master_Plan.md)

## Context

theFactory v4.0 removes Docker, Compose, Moby, and the superseded embedded WSL2/Docker proposal (`docs/EMBEDDED_ENGINE_PLAN.md`) from the shipped Windows 11 x64 product. Trusted services and disposable job execution must run inside hardware-isolated Linux guest VMs without requiring users to install Docker, WSL, Python, Node.js, or a compiler.

Microsoft excludes Windows 11 Home from the Hyper-V management role (`root\virtualization\v2` WMI v2). Initial planning assumed `WinHvPlatform.dll` (WHPX) requires `HypervisorPlatform` enabled explicitly; **live Phase 01 probing on Windows 11 Home `10.0.26300` (see below) showed `WinHvPlatform.dll` operated unprivileged with `VirtualMachinePlatform=enabled` and `HypervisorPlatform=disabled`**, so capability probing must invoke `WHvGetCapability` directly rather than gating strictly on `Win32_OptionalFeature`. ARM64 is out of scope for v4.0 RC (`AUD-31`).

Because Windows 11 Home availability for HCS (`computecore.dll`) and strictly unprivileged WHPX execution must be verified on real hardware in Phase `01.1`–`01.4`, Gate D0 is split into `D0-Provisional` (this ADR, authorizing Phase 01 experiments only) and `D0-Ratified` (`Status: Accepted`, signed post-`01.4` to lock Phases `02`, `03`, `04`, and `07`; `GAP-01`).

## Live Empirical Evidence (Phase 01 — 2027-01-01)

Full report: [phase01_windows_feasibility_2027-01-01.md](../evidence/phase01_windows_feasibility_2027-01-01.md) (`experiments/windows-runtime/results/host_probe_2027-01-01.json`, `vertical_slice_2027-01-01.json`).

- **Tested host:** Microsoft Windows 11 Home `10.0.26300` (`AMD64`), `65,254.2 MB` RAM (64 GB nominal), `198.6 GB` free disk, **VBS running (`2`) + HVCI ON**, Defender RTP ON, SAC OFF, `IsUserAnAdmin=false`, `bcdedit_invoked=false`.
- **3-way backend probe results:**
  - **Option B (`whpx` / `WinHvPlatform.dll`):** **`available`** (`HypervisorPresent=1`, `0x00000000`, `Features=0x2ff`, `ExtendedVmExits=0x7fff`, `ProcessorVendor=intel(1)`, live `WHvCreatePartition` + `WHvDeletePartition` both `0x00000000`).
  - **Option C (`hcs` / `computecore.dll`):** **`access_denied`** (`0x8037011b` via safe async `HcsEnumerateComputeSystems`).
  - **Option A (`hyperv_wmi_v2`):** **`excluded_on_edition`** (`0x80131500` / missing `root\virtualization\v2`).
- **Two probe-logic discoveries:**
  1. **VBS masking:** `IsProcessorFeaturePresent(21)` (`PF_VIRT_FIRMWARE_ENABLED`) reported **`false`** inside the VBS root partition while `WHvGetCapability(HypervisorPresent)` returned **`1`**. Probing must treat `WHvGetCapability(HypervisorPresent) == 1` as authoritative when VBS is active.
  2. **Build `26300` optional features:** `Win32_OptionalFeature` reported `VirtualMachinePlatform=enabled` and `HypervisorPlatform=disabled`, yet live WHPX capability and Tier 1 vCPU execution succeeded unprivileged. Live API probing must precede optional-feature enablement prompts.
- **Tier 1 native WHPX vertical slice (`passed`, `uac_prompts=0`, `downloads_bytes=0`, Defender RT ON):** `OK`+`HLT` (`5.102 ms`), `ERR`+`AX=0xDEAD`+`UD2` (`#UD` `exception_type=6`, `1.059 ms`, `host_impact="none"`), `JMP $` cancel (**`0.101 ms`** latency), and 5× cold-start/teardown (**`1.024 ms` median**, `min 1.015 ms`, `max 3.332 ms`, `+4.0 KiB` RSS delta, `20.45 MiB` peak working set, `5/5` clean teardowns).
- **Still pending before `Status: Accepted` (`D0-Ratified`):** Tier 2 full Linux `glibc` dual-guest benchmark (`blocked_portable_vmm_not_staged` — no portable zero-UAC VMM or SHA-256-pinned Debian 12 Bookworm kernel/initramfs/rootfs staged yet), Windows 11 Pro x64, Enterprise x64, SAC ON, and 16 GB RAM host (`>= 2.00 GB` free headroom per `GAP-23`).

## Options & Tradeoffs

| Option | Windows Editions Supported | Binary / Signing / CVE Burden | Isolation & Security | Key Tradeoffs |
|---|---|---|---|---|
| **A. Hyper-V WMI v2 only** | Pro, Enterprise, Education (Home excluded) | Low (OS-provided Hyper-V) | Strong OS-managed VM boundary | Leaves consumer Windows 11 Home buyers unsupported; requires elevated Windows broker service (`AD-2B`). |
| **B. WHPX (`WinHvPlatform.dll` + `HypervisorPlatform` + `VirtualMachinePlatform`) microVM** | **Home + Pro + Enterprise** (x64 with SLAT/VT-x/AMD-V) | Moderate-high (bundled signed user-mode VMM such as Cloud Hypervisor or QEMU-WHPX; ongoing VMM CVE patching) | Strong hypervisor-enforced guest isolation per VM (Trusted + disposable Job VM) | Requires enabling `HypervisorPlatform` (checking `VirtualMachinePlatform` + `bcdedit`) + 1 reboot if off. Avoids Pro-only lock-in and avoids permanent elevated runtime broker for routine VMs. |
| **C. HCS (`computecore.dll` / `HcsCreateComputeSystem` + Linux Utility VM)** | Pro, Enterprise, Education (verify Home SKU availability in `01.1`) | Low (OS-provided utility-VM API; signed guest kernel/rootfs only) | Strong OS-managed utility-VM boundary without WMI v2 complexity | Cleaner lifecycle API than WMI v2 with lower VMM signing/CVE burden than raw WHPX; compare Home SKU support, latency, and privilege needs side by side against Option B in `01.1`. |
| **D. Pure software emulation (QEMU TCG)** | All x64 (including nested-virt-blocked) | High (QEMU TCG) | Conceptually similar guest boundary; harder latency/timeout budgets | 5x–20x slower compilation; unacceptable default DX. Reserve strictly as diagnostic or last-resort degraded mode if HW virt is blocked. |

## Provisional Default

**Option B — WHPX microVM (`WinHvPlatform.dll` + `HypervisorPlatform` + `VirtualMachinePlatform`)** as the provisional consumer default across Windows 11 Home + Pro/Enterprise, benchmarked side by side in Phase `01.1`–`01.4` against **Option C (HCS `computecore.dll`)** and **Option A (Hyper-V WMI v2)**.

- **Guest OS & transport invariants (`GAP-12`–`GAP-14`):** `glibc` guest base OS only (Debian 12 Slim or Ubuntu 24.04 minimal; no Alpine/`musl`); non-TCP host-to-guest RPC (`AF_HYPERV` for HCS/WMI v2, `virtio-vsock`/virtio-serial for WHPX); bounded canonicalized tar-over-transport / staged read-only ext4 (no WinFsp/`virtio-fs` kernel driver required).
- **VM topology (`GAP-24`):** Strictly **sibling** VMs (Trusted VM and disposable Job VM spawned by the host broker; zero nested virtualization).

## Ratification / Tie-Breaker Criteria

To transition from `Provisional` (`D0-Provisional`) to `Accepted` (`D0-Ratified`) after Phase `01.4`, a candidate backend must clear every threshold below (from `theFactory_v4_Master_Plan.md`, `GAP-02`):

| Criterion | Pass Threshold (Disqualifies Candidate if Missed) | Measured In |
|---|---|---|
| Win 11 Home x64 SKU pass | Boots signed Linux guest + runs Python fixture on unprivileged Home token | `01.1`, `01.3` |
| Unprivileged token runtime | Start/exec/cancel/teardown run with zero routine UAC post-feature-enablement (otherwise escalate to `AD-2B`) | `01.3` |
| Trusted VM cold-start latency | Median **`<= 20 s`** (warm restart **`<= 8 s`**) across 5 runs | `01.4` |
| Job VM cold-start + cancel/teardown | Spawn-to-ready **`<= 5 s`**; cancel **`<= 10 s`**; teardown **`<= 15 s`** (`AUD-28`) | `01.2`, `01.4` |
| Idle RAM overhead on 16 GB host | Trusted VM + host hypervisor overhead leaves **`>= 2.00 GB`** free headroom (`GAP-23`) | `01.4` |

If `01.1`–`01.4` disqualifies Option B in favor of Option C or Option A, record a superseding ADR linked from `docs/document-register.json` before Phase `02` starts.

## Consequences

- **Positive:** Preserves Windows 11 Home support in v4.0 scope, eliminates Docker/WSL dependencies, enables per-user unprivileged runtime execution if `01.3` passes, and defines objective go/no-go metrics before locking Phase `02`–`04`.
- **Negative / Risks:** Option B requires bundling, signing, and patching a user-mode VMM; first-time enablement of `HypervisorPlatform`/`VirtualMachinePlatform` requires one UAC prompt and reboot (`3010`).
- **Scope:** Authorizes Phase `01.1`–`01.4` prototype and hardware matrix measurements only; does **not** yet authorize shipping backend code changes in Phases `02`, `03`, `04`, or `07`.

## Non-Conflict Check (`docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md`)

Confirmed **no conflict** with canonical decisions `D1–D3` in [ADR_DESIGN_RECONCILIATION_2026-08-01.md](../ADR_DESIGN_RECONCILIATION_2026-08-01.md):

- **`D1` (Single-specialist routing & contract-oracle behavioural equivalence):** Unchanged. VM backend selection only replaces the container execution host; mission routing remains single-pod, single-specialist.
- **`D2` (Binary/LLVM synthesis retired; source + cryptographic evidence chain):** Unchanged. Guest VMs run validation/test toolchains and `pod-worker/toolchains.py` syntax checks, never claiming LLVM/binary synthesis.
- **`D3` (EDCP bus-as-control-plane deferral):** Unchanged. Protocol bus topology and feature-flag gating are unaffected by the host virtualization backend.
