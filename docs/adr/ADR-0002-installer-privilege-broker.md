# ADR-0002: Installer Privilege Boundary and Broker Model

Document version: 1.0.0
Last updated: 2027-01-01
Status: Provisional
Audience: Maintainers, desktop/installer engineers, security reviewers, and v4.0 implementation agents

- **Decision ID:** `AD-2` (`Gate D0-Provisional`)
- **Approver:** Owner
- **Hardware-Matrix Supplier:** Platform Owner
- **Date:** 2027-01-01
- **Tracking Reference:** [theFactory v4.0 Master Execution Plan (`TF-26-007`)](../theFactory_v4_Master_Plan.md)

## Context

In `v3.1.1`, `apps/mission-control/package.json:89-90` configures NSIS with `"perMachine": false` (installing per-user under `%LOCALAPPDATA%` with no routine UAC prompt) while keeping `"allowElevation": true`. Meanwhile, `apps/mission-control/build/installer.nsh:244-263` only cleans `$APPDATA\theFactory Mission Control`, leaving `%LOCALAPPDATA%\theFactory\Engine` orphaned on purge.

An elevated Windows Service or Hyper-V/HCS broker **cannot** safely execute binaries stored in user-writable `%LOCALAPPDATA%`, because that introduces a direct local privilege escalation (LPE) vulnerability. Switching from `v3.1.1` `perMachine: false` (HKCU ARP) to `v4.0` `perMachine: true` (HKLM ARP) also creates colliding Add/Remove Programs entries unless `07.3` detects, migrates, and removes the superseded install after reconciliation (`AUD-30`).

## Options & Tradeoffs

| Option | Install Location & UAC | Security Posture | Tradeoffs |
|---|---|---|---|
| **A. Keep `perMachine: false` + elevated broker in `%LOCALAPPDATA%`** | `%LOCALAPPDATA%`, no install UAC | **UNSAFE — REJECT** | User-writable binary path executed by an elevated service is a direct LPE vector. Prohibited. |
| **B. `perMachine: true` (`%ProgramFiles%`) + elevated Hyper-V/HCS broker service** | `%ProgramFiles%`, **UAC required** at install/upgrade | Strong (admin-owned immutable binary dir, ACL'd named pipe, `SERVICE_SID_TYPE_RESTRICTED`, `FIRST_PIPE_INSTANCE`) | Matches Hyper-V WMI v2 (`AD-1A`) or elevated HCS (`AD-1C`). Triggers HKCU-to-HKLM upgrade migration (`07.3`); standard users require IT help to install/update. |
| **C. WHPX user-mode VMM + `perMachine: false`** | `%LOCALAPPDATA%`, **no routine UAC** (one-time UAC only if `HypervisorPlatform`/`VirtualMachinePlatform` is off) | Strong (no permanent elevated daemon; per-user ACL'd pipe + hypervisor isolation) | Preserves today's low-friction per-user installer model and shrinks the elevated attack surface. Requires verifying in `01.3` that WHPX runs strictly unprivileged post-enablement and reboot. |

## Provisional Default

**Option C — WHPX user-mode VMM + `perMachine: false`** paired provisionally with `AD-1B`.

- **Mandatory automatic escalation rule:** If Phase `01.1` / `01.3` disqualifies `AD-1B` or shows WHPX requires routine elevation, escalate immediately via a superseding ADR to **Option B (`perMachine: true` in `%ProgramFiles%`, or a separate signed per-machine broker MSI + per-user UI)**.
- **Hard security invariant regardless of option:** Never place an elevated service/broker binary in `%LOCALAPPDATA%` or any user-writable directory. Any named-pipe broker IPC must enforce `SDDL`, `FIRST_PIPE_INSTANCE`, and (for services) `SERVICE_SID_TYPE_RESTRICTED`.

## Ratification / Tie-Breaker Criteria

To transition from `Provisional` (`D0-Provisional`) to `Accepted` (`D0-Ratified`) after Phase `01.4` (from `theFactory_v4_Master_Plan.md`, `GAP-02`, `GAP-16`):

| Criterion | Pass Threshold | Measured In |
|---|---|---|
| Unprivileged token runtime | Start/exec/cancel/teardown run with **zero routine UAC** after one-time feature enablement + reboot | `01.3` |
| Split probing vs elevation (`GAP-16`) | Capability probing executes unprivileged; `bcdedit`/feature enablement isolates to an explicit one-time elevated helper with `PendingReboot` (`3010`) and BitLocker recovery disclosures | `01.1`, `01.3` |
| Win 11 Home x64 SKU pass | Unprivileged Home token boots signed guest and executes Python fixture | `01.1`, `01.3` |
| Anti-LPE boundary | No elevated executable in user-writable path; wrong-user pipe connection denied | `02.3`, `02.4` |

Failure on the unprivileged runtime threshold disqualifies Option C and requires Option B via superseding ADR prior to Phase `02.2`/`07.1` lock-in.

## Live Empirical Evidence (Phase 01 — 2027-01-01)

Full report: [phase01_windows_feasibility_2027-01-01.md](../evidence/phase01_windows_feasibility_2027-01-01.md) (`experiments/windows-runtime/results/host_probe_2027-01-01.json`, `vertical_slice_2027-01-01.json`).

- **Unprivileged WHPX confirmed on Win 11 Home `10.0.26300` (64 GB, VBS+HVCI ON, Defender RTP ON, SAC OFF):** With `IsUserAnAdmin=false` and `bcdedit_invoked=false`, live `WHvGetCapability`, `WHvCreatePartition`/`WHvDeletePartition`, and all Tier 1 vCPU tests (`OK`+`HLT`, `ERR`+`UD2`, `JMP $` cancel at `0.101 ms`, 5× cold-start/teardown median `1.024 ms`) succeeded with **`uac_prompts=0`** and zero OS modifications.
- **Contrast vs HCS & WMI v2:** On the same unprivileged Home token, HCS (`computecore.dll`) returned `0x8037011b` (`access_denied`) and Hyper-V WMI v2 (`root\virtualization\v2`) returned `0x80131500` (`excluded_on_edition`).
- **Split-probing rule validated (`GAP-16`):** Unprivileged probing cleanly detected `PendingReboot=false` and flagged BitLocker as `admin_required_unprivileged` without escalating. Additionally, `WinHvPlatform.dll` ran unprivileged despite `Win32_OptionalFeature(HypervisorPlatform)=disabled` (`VirtualMachinePlatform=enabled`), confirming live API probing should precede any elevated feature-enablement prompt.
- **Remaining before `Status: Accepted` (`D0-Ratified`):** Keep **`Status: Provisional`** until Tier 2 full Linux `glibc` guest execution (`blocked_portable_vmm_not_staged`) and remaining SKUs (Win 11 Pro x64, Enterprise x64, SAC ON, 16 GB host) confirm Option C (`perMachine: false`) end-to-end with zero routine UAC.

## Consequences

- **Positive:** Preserves per-user installation friction if `01.3` passes, removes Option A LPE risk unconditionally, and pre-defines the HKCU-to-HKLM collision-handling requirement if Option B is triggered.
- **Negative / Risks:** Option B (if escalated) adds enterprise UAC/IT-deployment friction and requires HKCU-to-HKLM migration verification plus `installer.nsh:150-152` custom-path ARP fix (`AUD-14`).
- **Scope:** Authorizes Phase `01.3` privilege-boundary measurement only; locks Phase `02.2`, `02.4`, `07.1`, and `07.4` only upon `D0-Ratified`.

## Non-Conflict Check (`docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md`)

Confirmed **no conflict** with canonical decisions `D1–D3` in [ADR_DESIGN_RECONCILIATION_2026-08-01.md](../ADR_DESIGN_RECONCILIATION_2026-08-01.md):

- **`D1` (Single-specialist routing & contract-oracle behavioural equivalence):** Unchanged. Host installer privilege and broker IPC do not alter mission routing or verification semantics.
- **`D2` (Binary/LLVM synthesis retired; source + cryptographic evidence chain):** Unchanged. Broker isolation governs runtime execution only; delivered artifacts remain source bundles plus signed evidence.
- **`D3` (EDCP bus-as-control-plane deferral):** Unchanged. Local Windows IPC broker is orthogonal to the internal six-lane protocol bus.
