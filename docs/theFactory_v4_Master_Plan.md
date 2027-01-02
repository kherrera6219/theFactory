# theFactory v4.0 — Master Execution Plan (Docker Removal, Rust Control & Windows-First Delivery)

Document version: 1.0.0
Last updated: 2027-01-01
Status: Draft
Audience: Maintainers, swarm coordinators, implementation agents and reviewers

[Document ID TF-26-007](MASTER_INDEX.md#section-26) · [Current TODO](CURRENT_TODO.md)

**Windows 11 x64 first** · **Baseline:** `v3.1.1` (`main` `0fe81d3e`, 2 behind `origin/main` `768027d2`) · **Edition:** Unified Master Plan v4.2 (Code-Validated, Standards-Hardened & Gap-Closed, 1 January 2027)

> **Core Product Promise.** The customer installs one signed Windows application, selects an AI provider, approves a spending limit, and completes a verified change. They can open the delivered code outside theFactory. They never install Docker, a database, Python, Node.js, or a compiler themselves.

> **Release Decision.** Remove Docker completely from the shipped Windows product, installer, runtime maintenance, and generated default project templates. Skip the embedded WSL2/Moby rollout proposed in the superseded December 2026 draft (`docs/EMBEDDED_ENGINE_PLAN.md`). Keep a frozen v3 reference strictly outside the v4 distribution for comparison and migration recovery.

> **GitHub Backup Branch Preservation (Original v3 Code).** The existing GitHub backup branch **`origin/backup/main`** (`d701c8c9`, alongside existing tag `v3.0.0`) will be kept intact permanently — never deleted or force-pushed. Before any v4.0 Docker-removal or Rust-conversion edits start in Phase 00 (`00.1`), also cut and push a frozen **`v3.1.1` original-code backup branch/tag on GitHub** (e.g., `backup/v3.1.1-docker` / annotated tag `v3.1.1` at the synced `origin/main` SHA) so the complete original Docker-based codebase stays preserved for comparison, rollback, and Phase 05 migration recovery.

> **Standards Hardening Summary (`v4.1` · `AUD-01`–`AUD-46`).** This edition integrates all **46 deduplicated industry-standards amendments** (`10 Critical`, `19 High`, `11 Medium`, `6 Low`) covering: Windows virtualization & security baselines (`HypervisorPlatform` + `VirtualMachinePlatform` + HCS `computecore.dll`, VBS/HVCI/SAC/Defender, ARM64 rejection), named-pipe/broker anti-LPE (`SDDL`, `FIRST_PIPE_INSTANCE`, `SERVICE_SID_TYPE_RESTRICTED`), NTFS/archive quarantine, cloud IMDS/DNS egress denial, cgroups v2/`rlimit`/`CLONE_NEWTIME`, HSM/Azure Trusted Signing + RFC 3161 + fail-closed SLSA L2/L3 + dual SPDX/CycloneDX SBOMs/VEX, `company-lite` WORM limits vs SeaweedFS Object Lock `COMPLIANCE`, GPLv2/LGPLv2.1+/GPLv3 compliance (incl. Neo4j 5.26), streaming AEAD backup encryption & tiered RPO/RTO (`15m`/`30m`/`60m`), formal `docs/adr/ADR-0001..0004` `(proposed)` governance, Rust production/lint/IPC/ownership/Strangler-Fig contracts, WCAG 2.1 AA / EN 301 549 / RTL (`en`/`es`/`fr`/`ar`), Intune/SCCM/`winget` + `3010`/Restart Manager + `installer.nsh:150-152` fix, `--ephemeral` self-hosted Hyper-V runners, `v3.1.1` quantitative QA/security non-regression floors, and objective 72-hour soak & `Q01`–`Q10` pass/fail thresholds.

> **Gap-Closure Summary (`v4.2` · `GAP-01`–`GAP-40`).** Closes **40 code-validated operational, topology, bridge, lifecycle, packaging, and governance gaps** outside `AUD-01`–`AUD-46` discovered in the three phase-by-phase gap audits (Gate D0 through Governance/`Q01`–`Q10`), embedding every concrete resolution directly inside its target phase and indexing all 40 in the [Phase-by-Phase Gap Analysis Closure Log (`GAP-01`–`GAP-40`)](#phase-by-phase-gap-analysis-closure-log-gap-01gap-40).

---

## Table of Contents

- [Executive Summary & How to Use This Master Plan](#executive-summary--how-to-use-this-master-plan)
- [Phase-by-Phase Gap Analysis Closure Log (`GAP-01`–`GAP-40`)](#phase-by-phase-gap-analysis-closure-log-gap-01gap-40)
- [Gate D0 — Four Mandatory Owner Architecture Decisions (`AD-1`..`AD-4`)](#gate-d0--four-mandatory-owner-architecture-decisions-ad-1ad-4)
- [Phase 00 — Release Baseline, Git Sync & CI Repair](#phase-00--release-baseline-git-sync--ci-repair)
- [Phase 00.5 — Pre-v4 Code-Audit Bug & Hardening Remediation](#phase-005--pre-v4-code-audit-bug--hardening-remediation)
- [Phase 01 — Windows Isolation & Installation Feasibility](#phase-01--windows-isolation--installation-feasibility)
- [Phase 02 — Rust Runtime Control & Authenticated Local IPC](#phase-02--rust-runtime-control--authenticated-local-ipc)
- [Phase 03 — Supervised Trusted Services Without Compose](#phase-03--supervised-trusted-services-without-compose)
- [Phase 04 — Disposable Job VM & Dependency Intake Isolation](#phase-04--disposable-job-vm--dependency-intake-isolation)
- [Phase 05 — Reversible State Migration & Recovery](#phase-05--reversible-state-migration--recovery)
- [Phase 06 — 20 Language Targets, Browser Pack & Live Quality Evidence](#phase-06--20-language-targets-browser-pack--live-quality-evidence)
- [Phase 07 — Single Signed Windows Installer, Upgrades & Maintenance](#phase-07--single-signed-windows-installer-upgrades--maintenance)
- [Phase 08 — Docker Retirement Split into `08A` (Shipped Product) & `08B` (CI/OCI/Helm)](#phase-08--docker-retirement-split-into-08a-shipped-product--08b-ciocihelm)
- [Phase 09 — Qualification, Controlled Docs & Microsoft Partner Demo](#phase-09--qualification-controlled-docs--microsoft-partner-demo)
- [Appendix A — Code-Validated Service & Data Map](#appendix-a--code-validated-service--data-map)
- [Master Execution Governance](#master-execution-governance)
  - [Wave 0 → Wave 9 PR & Milestone Roadmap](#wave-0--wave-9-pr--milestone-roadmap)
  - [Appendix B — Release Acceptance Matrix (`Q01`–`Q10`)](#appendix-b--release-acceptance-matrix-q01q10)
  - [Autonomous Swarm vs. Human-Provided Infrastructure Matrix](#autonomous-swarm-vs-human-provided-infrastructure-matrix)
  - [First 5 Immediate Actions Checklist (Day 1 After Gate D0 Approval)](#first-5-immediate-actions-checklist-day-1-after-gate-d0-approval)

---

## Executive Summary & How to Use This Master Plan

This document is the **single authoritative execution plan** for transitioning theFactory from its current `v3.1.1` Docker/Compose/WSL architecture to a Docker-free, Windows-first `v4.0` release with a Rust runtime control layer and VM-isolated execution. It supersedes the split planning artifacts by reconciling every requirement, code anchor, bug finding, and swarm handoff rule against the live repository at `c:\software\Holygrail\theFactory`.

### Document Lineage & Artifact Reconciliation

| Artifact / Revision | Location / Ref | Role & Status in Master Plan | Key Reconciliation Notes |
|---|---|---|---|
| **Live Checkout (`v3.1.1`)** | `main` `0fe81d3e` (`pyproject.toml:3`) | **Code truth** (local working tree) | **0 ahead / 2 behind** `origin/main` (`768027d2`, commits `8928153f` + PR #851 merge `768027d2`, doc release `2026.12.30.2` → `2026.12.31.1`). Dirty working tree: `M apps/mission-control/next-env.d.ts` (`+2/-2`) plus untracked root files and `docs/EMBEDDED_ENGINE_PLAN.md`. |
| **GitHub `origin/main`** | `768027d2` | Target base commit after fast-forward | Diff vs `0fe81d3e` is PR #851 docs only (`docs/DOCUMENTATION_CHANGELOG.md`, `docs/MASTER_INDEX.md`, `docs/document-register.json`, `docs/engineering-drafts/ENVIRONMENT.md`). Zero code diff under `apps/mission-control/` or `services/`. |
| **Astra Plan 2.1** | `theFactory_Docker_Removal_and_Code_Conversion.md` (and `.pdf` companion) | Source of all **39 work orders** (`00.1`–`09.4`), architecture boundaries, service map, and Q01–Q10 matrix | All 39 work orders remain **proposed and unchecked**; preserved verbatim by ID throughout this Master Plan with code-audit enrichments. |
| **Swarm Handoff 2.2** | `theFactory_Gemini_Neon_Swarm_Handoff.md` | Source of **multi-agent execution model**, Groups `A`–`W`, ownership boundaries, write allowlists, and cost/safety rules | Same 39 work orders plus dispatch schedule and task-record template. Note: PR #853 places this file under `docs/`, whereas the untracked copy sits at repo root. |
| **PR #853 Patch** | `theFactory-PR853.patch` | Doc-registration patch (`TF-26-007`, doc release `2026.12.31.2`) | **Fails clean apply locally** on `0fe81d3e` because it was generated against `origin/main` (`768027d2`): 3 of 4 modified doc preimages (`docs/DOCUMENTATION_CHANGELOG.md`, `docs/MASTER_INDEX.md`, `docs/document-register.json`) conflict until `main` fast-forwards to `768027d2`. |
| **Embedded Engine Draft** | `docs/EMBEDDED_ENGINE_PLAN.md` (untracked) | **SUPERSEDED** (dated `2026.12.19`, Baseline `v2.2.0`) | Proposed per-user WSL2 + Moby/Docker Engine + Compose inside Linux. Rejected in favor of Docker-free v4.0. Also carries a **stale `"43-agent registry"` count at `L20`** vs **70 actual registered agents** (`blocked: 0`, `lifecycles: {'stable': 70}`). |
| **Operational Backlogs** | `docs/CURRENT_TODO.md`, `docs/WORK_QUEUE.md` | Active `v3.1.x` backlog (note doc date `2026-12-23` lags `pyproject.toml:3` `3.1.1`) | Open security/verification items are triaged into **Phase 00.5** as either `Fix Now (v3.1.x)` or `Fix During Port (v4.0)`. |

### Exact Phase Execution Sequence

Execute phases strictly in this order. Parallel execution is allowed only where explicitly connected (e.g., `Phase 03` with `Phase 04`, and `Phase 05` with `Phase 06`), provided path reservations, test environments, and data roots are disjoint.

```mermaid
flowchart LR
    D0P["Gate D0-Provisional<br/>Owner Draft (AD-1..AD-4)"] --> P00A["Phase 00 (00.1–00.3)<br/>Git Sync & CI Repair"]
    P00A --> P005["Phase 00.5 (00.5a–e)<br/>Fix Now & Pillar Sanity"]
    P005 --> P004["Phase 00.4<br/>Baseline Capture (LIVE=1)"]
    P004 --> P01["Phase 01<br/>Windows Isolation & Matrix"]
    P01 --> D0R["Gate D0-Ratified<br/>Accepted ADRs"]
    D0R --> P02["Phase 02<br/>Rust Runtime Control"]
    P02 --> P03["Phase 03<br/>Supervised Services (No Compose)"]
    P02 --> P04["Phase 04<br/>Isolated Job VM & Provisioning"]
    P03 --> P05["Phase 05<br/>Data Migration & Recovery"]
    P03 --> P06["Phase 06<br/>20 Targets, Previews & Evidence"]
    P04 --> P06
    P05 --> P07["Phase 07<br/>Installer, Upgrades & Removal"]
    P06 --> P07
    P07 --> P08["Phase 08 (08A / 08B)<br/>Docker Removal & CI Replacement"]
    P08 --> P09["Phase 09<br/>Qualification & Partner Demo"]
```

| Stage | Primary Deliverable | Prerequisite | Provisional Effort* | Key Gate |
|---|---|---|---|---|
| **Gate D0** | Two-stage owner ADRs: `D0-Provisional` (`AD-1`..`AD-4`) → `D0-Ratified` post-`01.4` | Audit evidence (`#5`–`#8`) | < 1 day (owner decision) | `D0-Provisional` unlocks `01.1–01.4`; `D0-Ratified` locks `02/03/04/07` |
| **Phase 00 (`00.1–00.3`)** | Reconciled checkout, green standalone export & CI handoff, frozen `backup/v3.1.1-docker` + `v3.1.1` tag | Gate `D0-Provisional` (or parallel start) | 2–3 days | Clean `70/70` inventory artifact + ruleset-protected backup refs |
| **Phase 00.5 (`00.5a–e`)** | Triage & fix pre-v4 audit bugs (`Fix Now` vs `Fix During Port`) + `00.5e` Pillar 1–7 sanity gate | Phase `00.1` | 3–6 days (now subset) | No broken `v3.1.x` gates, silent security bypasses, or `V018`–`V021` regressions |
| **Phase 00 (`00.4`)** | Honest `v3.1.1` baseline capture with `LIVE_STACK_REQUIRED=1` *(ordered **after** `00.5` Fix Now — `GAP-08`)* | Phase `00.1–00.3` + `00.5` Fix Now | 1 day | Reproducible baseline fixtures (zero false-green silent skips) |
| **Phase 01** | Clean-machine Windows matrix, vertical slice, UAC & RAM measurements, `D0-Ratified` | Phase `00.4`, Gate `D0-Provisional` | 4–8 days | Proven isolation backend + Home/Pro support matrix + tie-breaker pass |
| **Phase 02** | Private lifecycle contract & Rust workspace (`supervisor`, `broker`, `runtime-windows`) | Phase 01 | 6–12 days | Single owner, ACL'd named pipe, fault-injection tests |
| **Phase 03** | Supervised trusted services (no Compose, resolved paths/DNS, durable spend ledger) | Phase 02, `AD-3` | 8–16 days | Build + repair flow on real service graph |
| **Phase 04** | Disposable Job VM contract, separated dependency intake, enforced isolation | Phases 01, 02 | 10–20 days | Blocked host writes/secrets/egress + orphan cleanup |
| **Phase 05** | Portable encrypted v3 export → v4 import, reconciliation & switch | Phase 03 | 6–12 days | Full record/hash/hold/spend parity + idempotent retry |
| **Phase 06** | Signed packs across 20 languages + browser runner, evidence updates (`vm_live`) | Phases 03, 04 | 10–20 days | 40+ live cases (pass + fail per target) |
| **Phase 07** | Signed NSIS Windows installer, reboot-safe onboarding, updates, uninstall | Phases 05, 06, `AD-2` | 5–10 days | Clean offline/online/silent/upgrade/uninstall matrix |
| **Phase 08** | `08A` mandatory Windows Docker removal; `08B` CI/OCI/Helm per `AD-4` | Phase 07, `AD-4` | 5–10 days | Zero Docker/WSL/Compose runtime or socket deps |
| **Phase 09** | 72-hour soak, independent security review, controlled docs, 8-min partner demo | Phase 08 | 4–8 days (+ ext. review) | Go/No-Go pilot record |

*\*Provisional focused engineering days for a solo maintainer (60–120 core days excluding Phase 00.5 `Fix Now` items, external security/legal review, signing certificate procurement, hardware/runner provisioning, and non-Windows OS ports). Re-estimate after Phase 01 and after the first end-to-end mission.*

### How to Use This Plan

1. **Owner first:** Resolve **Gate D0 (`AD-1`–`AD-4`)** before provisioning Phase 01 VMs or scheduling Phase 08B CI work. Autonomous work on `Phase 00` (`00.1`–`00.3`) and `Phase 00.5` `Fix Now` bugs can proceed immediately without waiting on Windows test hardware.
2. **Track work strictly by ID:** Every original work order (`00.1`–`09.4`) keeps its exact Astra/Handoff ID and checkbox (`- [ ]`). Do **not** check off any item based on generated code, dry runs, or self-review — an independent verifier must reproduce the result on the integrated commit.
3. **Follow the `Fix Now` vs `Fix During Port` boundary:** In **Phase 00.5**, execute only `Fix Now (v3.1.x)` items before Phase 01 to avoid wasting effort patching WSL2/Docker code that v4 replaces. Carry `Fix During Port (v4.0)` items as mandatory regression tests and parity invariants into Phases 02–06.
4. **Keep repository rules authoritative:** When any plan note conflicts with live code, **code is truth**. Before editing tracked files, follow `AGENTS.md` (especially `L65-L79` repository decisions and `L182-L190` definition of done) and `docs/DOCUMENTATION_STANDARDS.md` (`L123-L144`).

---

## Phase-by-Phase Gap Analysis Closure Log (`GAP-01`–`GAP-40`)

All 40 non-`AUD` gaps surfaced by the three read-only gap audits (`G-EARLY-01..16`, `G-CORE-01..12`, `G-DELIV-01..12`) are deduplicated, assigned stable IDs, and **concretely resolved inside their target phase sections** below (not merely tracked here).

| GAP ID | Phase | Source Gap(s) | Gap Closed | Section |
|---|---|---|---|---|
| **`GAP-01`** | Gate D0 | `G-EARLY-01` | Split circular Gate D0 into `D0-Provisional` (unlocks `01.1`–`01.4`) → `D0-Ratified` (post-`01.4` `Accepted` ADRs) | [Gate D0](#gate-d0--four-mandatory-owner-architecture-decisions-ad-1ad-4) |
| **`GAP-02`** | Gate D0 | `G-EARLY-02` | Objective backend Tie-Breaker Table + explicit hardware-matrix (`Platform Owner`) & ratification (`Owner`) ownership | [Gate D0](#gate-d0--four-mandatory-owner-architecture-decisions-ad-1ad-4) |
| **`GAP-03`** | Phase 00 | `G-EARLY-03` | `theFactory-PR853.patch` omits 4th doc (`docs/CURRENT_TODO.md`) & creates split-brain handoff; supersede with single `TF-26-007` doc-control PR | [Phase 00 (`00.1`)](#phase-00--release-baseline-git-sync--ci-repair) |
| **`GAP-04`** | Phase 00 | `G-EARLY-04` | Exact git sequence, `next-env.d.ts` restore, creating `backup/v3.1.1-docker` + annotated `v3.1.1` tag, and GitHub branch/tag protection ruleset | [Phase 00 (`00.1`)](#phase-00--release-baseline-git-sync--ci-repair) |
| **`GAP-05`** | Phase 00 | `G-EARLY-05` | `00.2` `--require-hashes` fails against unhashed live requirements; generate hashed `requirements/export-inventory.lock` `(proposed)` | [Phase 00 (`00.2`)](#phase-00--release-baseline-git-sync--ci-repair) |
| **`GAP-06`** | Phase 00 / 03 | `G-EARLY-06` | `pyproject.toml` lacks `[build-system]`/`packages`; keep minimal `sys.path` in `00.2` and make wheel packaging mandatory `03.2` exit | [Phase 00 (`00.2`)](#phase-00--release-baseline-git-sync--ci-repair), [Phase 03 (`03.2`)](#phase-03--supervised-trusted-services-without-compose) |
| **`GAP-07`** | Phase 00 | `G-EARLY-07` | Add `docs/HANDOFF_CURRENT.md` (`2026-12-30`, `v3.1.1`) to `00.1` reconciliation and verify `L32` `"Phase 5 (pending commit)"` | [Phase 00 (`00.1`)](#phase-00--release-baseline-git-sync--ci-repair) |
| **`GAP-08`** | Phase 00 / 00.5 | `G-EARLY-08` | Resolve `00.4` vs `00.5` dependency inversion: execute `00.1–00.3` → `00.5 Fix Now` → `00.4 Baseline (LIVE_STACK_REQUIRED=1)` → `01.1` | [Executive Summary](#exact-phase-execution-sequence), [Phase 00](#phase-00--release-baseline-git-sync--ci-repair) |
| **`GAP-09`** | Phase 00.5 | `G-EARLY-09` | Fix stale `00.5d-4` defect claims (`LIVE_HTTP_TIMEOUT_SECONDS` already `30.0`, `ocaml`/`scala` already pinned) & drifted `00.5a-5` line refs | [Phase 00.5 (`00.5a-5`, `00.5d-4`)](#phase-005--pre-v4-code-audit-bug--hardening-remediation) |
| **`GAP-10`** | Phase 00.5 | `G-EARLY-10` | Add executable `Verification Command / Test Target` table for `Fix Now` items & flag `runtime-provider.test.ts:84` / `ipc-handlers.test.ts` impacts | [Phase 00.5](#fix-now-verification-commands-gap-10) |
| **`GAP-11`** | Phase 00.5 | `G-EARLY-11` | Add `00.5e` — `v3.1.1` Pillar 1–7 (`V018`–`V021`) Sanity Gate before `00.4` baseline capture | [Phase 00.5 (`00.5e`)](#005e--v311-pillar-17-v018v021-sanity-gate-gap-11) |
| **`GAP-12`** | Phase 01 / 09 | `G-EARLY-12` | Lock `glibc` guest base OS (Debian 12 Slim / Ubuntu 24.04 minimal), prohibit Alpine/`musl` for Python/Playwright/Node/`tree-sitter`, align Redis | [Phase 01 (`01.2`)](#phase-01--windows-isolation--installation-feasibility), [Phase 09](#licensing-gpllgpl-source-offer--commercial-rights-review-093--aud-07-aud-44) |
| **`GAP-13`** | Phase 01 | `G-EARLY-13` | Lock non-TCP host↔guest RPC control transport (`AF_HYPERV` for HCS/WMI v2; `virtio-vsock`/virtio-serial for WHPX) | [Phase 01 (`01.2`)](#phase-01--windows-isolation--installation-feasibility) |
| **`GAP-14`** | Phase 01 | `G-EARLY-14` | Default Job VM file staging to bounded canonicalized tar-over-transport / staged read-only ext4 (no WinFsp/`virtio-fs` kernel driver required) | [Phase 01 (`01.2`)](#phase-01--windows-isolation--installation-feasibility) |
| **`GAP-15`** | Phase 01 | `G-EARLY-15` | Add `Guest Image & Kernel Spec` table (base disk format, direct boot, pinned `CONFIG_*`, CVE SLA, GPLv2 source-offer URL) | [Phase 01 (`01.2`)](#phase-01--windows-isolation--installation-feasibility) |
| **`GAP-16`** | Phase 01 | `G-EARLY-16` | Split unprivileged probing from elevated `bcdedit`/feature enablement; add `PendingReboot` & BitLocker recovery disclosures to `01.1` matrix | [Phase 01 (`01.1`, `01.3`)](#phase-01--windows-isolation--installation-feasibility) |
| **`GAP-17`** | Phase 02 | `G-CORE-01` | Run Rust `supervisor` as detached per-user daemon (persisting missions/Night Shift on tray quit, bounded crash-restart backoff, explicit stop drain) | [Phase 02 (`02.2`, `02.4`)](#phase-02--rust-runtime-control--authenticated-local-ipc) |
| **`GAP-18`** | Phase 02 | `G-CORE-02` | Supervisor port-collision detection (`127.0.0.1`, Hyper-V excluded ranges) & atomic `runtime-endpoints.json` `(proposed)` propagation | [Phase 02 (`02.1`, `02.4`)](#phase-02--rust-runtime-control--authenticated-local-ipc) |
| **`GAP-19`** | Phase 02 | `G-CORE-03` | Add `open-vscode/route.ts`, `open-output-folder/route.ts`, and `app/api/local/_lib/output-folders.ts` to Electron/UI refactor table | [Phase 02 Refactor Table](#electron--ui-files-to-replace-or-refactor) |
| **`GAP-20`** | Phase 03 | `G-CORE-04` | Select `s6-overlay` (or minimal Rust `init` + cgroups v2 slice manager) as Trusted VM PID 1 (zombie reaping, log streaming, drain order) | [Phase 03 (`03.1`)](#phase-03--supervised-trusted-services-without-compose) |
| **`GAP-21`** | Phase 03 | `G-CORE-05` | Replace `tls-certs.ts` with Rust/guest PKI bootstrapper (retained encrypted Root CA, CSPRNG serials, `serverAuth`+`clientAuth`, full SANs, `< 30d` auto-rotate) | [Phase 03 (`03.2`)](#phase-03--supervised-trusted-services-without-compose) |
| **`GAP-22`** | Phase 03 | `G-CORE-06` | Host ↔ Trusted VM typed bridge (`vsock`/`hvsocket`): Git bare-hub bundle sync (`V018`), VS Code/export RPC, and opt-in host Ollama proxy (`TIER_3_REGULATED`) | [Phase 03 (`03.2`)](#host--trusted-vm-typed-bridge-vsock--hvsocket-gap-22) |
| **`GAP-23`** | Phase 03 / App A | `G-CORE-07` | Concrete per-service 16 GB tuned memory target table (`5,888 MB = 5.75 GB` Trusted VM cap; `16.00 GB` total host budget reconciled to `14.75 GB` baseline) | [Phase 03 (`03.2`)](#concrete-16-gb-company-lite-tuning-budget-gap-23), [Appendix A](#16-gb-vs-32-gb-memory-limit-comparison-table) |
| **`GAP-24`** | Phase 04 | `G-CORE-08` | Mandate strictly **SIBLING** VM topology (Trusted VM & Job VM(s) spawned by host broker; zero nested virtualization) | [Phase 04](#phase-04--disposable-job-vm--dependency-intake-isolation) |
| **`GAP-25`** | Phase 04 | `G-CORE-09` | Concrete 4-step sibling-VM data-transfer pipeline (commit-pinned snapshot → RO attach → bounded `vsock` output → `AUD-04` quarantine → destroy) | [Phase 04 (`04.3`, `04.4`)](#sibling-vm-data-transfer-pipeline--interactive-live-preview-gap-25-gap-26) |
| **`GAP-26`** | Phase 04 | `G-CORE-10` | Interactive Live Preview loopback proxy for running Job VM apps + fix `preview-inspector-bridge.ts:203` wildcard `postMessage(..., "*")` | [Phase 04 (`04.3`)](#sibling-vm-data-transfer-pipeline--interactive-live-preview-gap-25-gap-26) |
| **`GAP-27`** | Phase 05 | `G-CORE-11` | `v3.1.0` Pillar 1–7 (`V018`–`V021`) PG table, `%APPDATA%` DPAPI vault/`bound-repos.json` (`backup_full_stack.py:184`), and Git worktree re-materialization checklist | [Phase 05 (`05.1`, `05.3`)](#v310-state-checklist-gap-27) |
| **`GAP-28`** | Phase 05 | `G-CORE-12` | Cold/offline recovery workflow (`crash_consistent`) when v3 Docker Desktop is broken or uninstalled | [Phase 05 (`05.2`)](#coldoffline-recovery-mode-fallback-when-v3-docker-is-unavailable-gap-28) |
| **`GAP-29`** | Phase 06 | `G-DELIV-01` | Pack hosting on immutable HTTPS CDN (GitHub 2 GiB limit), HTTP Range resume, chunked deltas, `compressed_bytes`/`expanded_bytes`, 15 GiB LRU GC | [Phase 06 (`06.1`)](#phase-06--20-language-targets-browser-pack--live-quality-evidence) |
| **`GAP-30`** | Phase 06 | `G-DELIV-02` | Tag compiled artifacts with `target_os`/`target_arch` (`linux/x86_64 ELF`); portable source + build instructions as primary Windows export | [Phase 06 (`06.3`, Wave C)](#phase-06--20-language-targets-browser-pack--live-quality-evidence) |
| **`GAP-31`** | Phase 06 | `G-DELIV-03` | Pillar 5 alignment: pin `tree-sitter` wheel, document `mathematica` regex-only, regenerate `docs/LANGUAGE_MATURITY.md`, handle 6 `noop` diagnostics langs | [Phase 06 (`Runtime Pinning`)](#runtime-pinning--dual-runtime-resolutions) |
| **`GAP-32`** | Phase 07 | `G-DELIV-04` | NSIS 2 GiB ceiling payload budget table (Core EXE `≤ 1.55 GiB` target, hard gate `≤ 1.80 GiB`) + Online vs Enterprise Offline Sidecar delivery modes | [Phase 07 (`07.1`)](#nsis-payload-budget--delivery-modes-gap-32) |
| **`GAP-33`** | Phase 07 / 01 | `G-DELIV-05` | VHDX sparse-disk caps (40 GiB data / 10–20 GiB scratch), `fstrim` + `Optimize-VHD`, 10/5/2 GiB free-space guards & move off `C:` | [Phase 07 (`07.4`)](#phase-07--single-signed-windows-installer-upgrades--maintenance), [Phase 01 (`01.4`)](#phase-01--windows-isolation--installation-feasibility) |
| **`GAP-34`** | Phase 07 | `G-DELIV-06` | Corporate proxy (WinHTTP/PAC/`HTTPS_PROXY`/`NO_PROXY`) & custom root CA trust (`rustls-platform-verifier`; opt-in Trusted VM PEM, never Job VM) | [Phase 07 (`07.2`, `07.3`)](#phase-07--single-signed-windows-installer-upgrades--maintenance) |
| **`GAP-35`** | Phase 07 | `G-DELIV-07` | Air-gapped offline bundle schema, UI/CLI `--import-offline-bundle`, bundled timestamped CRL & staleness policy | [Phase 07](#air-gapped-offline-bundle--import-contract-gap-35) |
| **`GAP-36`** | Phase 08 | `G-DELIV-08` | Contributor local dev continuity contract (`make validate`/`test`/`lint` zero-Docker; `make dev-up-v4`; legacy `make up-compose-*` aliases; `CONTRIBUTING.md`) | [Phase 08 (`08.2`)](#phase-08--docker-retirement-split-into-08a-shipped-product--08b-ciocihelm) |
| **`GAP-37`** | Phase 08 / App A | `G-DELIV-09` | Explicit disposition: retire `full-dedicated-agents` (37 `agent-*` containers) from `08A`; 4 dedicated managers (`+2.00 GB`) optional `32 GB+` profile | [Phase 08 (`08A`/`08B` gate)](#phase-08--docker-retirement-split-into-08a-shipped-product--08b-ciocihelm), [Appendix A](#appendix-a--code-validated-service--data-map) |
| **`GAP-38`** | Governance | `G-DELIV-10` | Program cost & external-dependency budget table (Hyper-V runners, test VMs, signing cert, CDN, security & legal review) for Gate D0 approval | [Governance](#program-cost--external-dependency-budget-gap-38) |
| **`GAP-39`** | Governance | `G-DELIV-11` | Standardized verifier-signed per-phase exit artifact manifest (`reports/phase-exits/phase-<NN>.json` `(proposed)`) | [Governance](#standardized-per-phase-exit-artifact-manifest-gap-39) |
| **`GAP-40`** | Phase 09 | `G-DELIV-12` | `v3.1.1` deprecation & support-window policy (90-day security-only post-GA, RC/GA EoS notice, 2-minor / 12-mo migration tool support) | [Phase 09](#v311-deprecation--support-window-policy-gap-40) |

---

## Gate D0 — Four Mandatory Owner Architecture Decisions (`AD-1`..`AD-4`)

These four decisions govern VM backend selection, installer privilege boundaries, host RAM viability, and CI scope. All downstream phases inherit these choices. Recommended defaults are marked **[RECOMMENDED]** and grounded in the read-only code audits (`#5`, `#6`, `#7`, `#8`).

### Decision Summary Table

| ID | Topic | Options | Recommended Default | Blocks |
|---|---|---|---|---|
| **AD-1** | Windows 11 Home Virtualization | (A) Hyper-V WMI v2 only (Pro/Ent)<br/>(B) **WHPX (`WinHvPlatform.dll` + `HypervisorPlatform` + `VirtualMachinePlatform`)** microVM<br/>(C) **HCS (`computecore.dll` / `HcsCreateComputeSystem`)** Utility VM<br/>(D) Software emulation fallback | **(B) WHPX microVM** for Home + Pro/Ent, evaluated side by side in `01.1` against **(C) HCS (`computecore.dll`)** and (A) Hyper-V WMI v2; (D) only as last-resort degraded mode if HW virt blocked | Phase 01, 02, 04, 07 |
| **AD-2** | Installer Privilege & Broker Model | (A) `perMachine: false` (`%LOCALAPPDATA%`, no UAC)<br/>(B) `perMachine: true` (`%ProgramFiles%`) + elevated Hyper-V/HCS broker service<br/>(C) **WHPX user-mode VMM** preserving per-user no-UAC runtime after one-time feature enablement | **(C) WHPX user-mode VMM** if AD-1 selects (B); otherwise **(B) `perMachine: true` + `%ProgramFiles%` broker** (never run an elevated broker out of `%LOCALAPPDATA%`; handle HKCU↔HKLM upgrade collision per `AUD-30`) | Phase 01.3, 02.2, 02.4, 07.1, 07.4 |
| **AD-3** | Desktop Data Store Profile & 16 GB RAM Budget | (A) **`company-lite` default (14.75 GB limits; best-effort tamper detection only — NOT SEC 17a-4 / S3 Object Lock `COMPLIANCE` equivalent)** + full 6-DB opt-in (22.00 GB) for 32 GB+<br/>(B) Full 6-DB stack default (22.00 GB limits) | **(A) `company-lite` default** (after fixing `redis.conf:22`, `local_artifact_store.py:31-38`, `jaeger` probe, `proxy_helpers.py:471`; require SeaweedFS/S3 Object Lock `COMPLIANCE` for regulated/17a-4 WORM). Jaeger: **ephemeral operational telemetry (in-memory default + W3C `trace_id`/`span_id` persisted in PG audit/spend rows)**. Neo4j `workspace_code_graph`: **rebuild-from-Git on demand**. | Phase 01.4, 03, 05, Appendix A |
| **AD-4** | Docker Removal Scope (`08A` vs `08B`) | (A) **`08A` only** — zero Docker/WSL/Compose in shipped Windows app, installer, maintenance & generated defaults; retain OCI/Helm in internal Linux CI<br/>(B) **`08A` + `08B`** — also remove Docker/OCI from internal Linux CI builders, 20 Dockerfiles & 18 Helm files | **(A) `08A` mandatory for v4.0; defer `08B`** unless Linux/Kubernetes/Helm server deployments are explicitly retired AND self-hosted Hyper-V runner budget is approved | Phase 08, CI budget |

> **Formal ADR Governance (`AUD-25`, `GAP-01`).** Record each Gate D0 decision as a numbered MADR markdown file under `docs/adr/` `(proposed)` with Status (`Provisional | Accepted | Superseded-by`), Context, Decision, Consequences, Alternatives, Approver, Date, and **explicit non-conflict confirmation against `docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md`** (`D1–D3`, which outranks planning docs per `AGENTS.md` §0). **Two-stage Gate D0 (resolving `AD-1`/`AD-2` vs Phase 01 circularity — `GAP-01`):**
> - **`D0-Provisional` (`Status: Provisional`):** Authorizes Phase `01.1`–`01.4` hardware matrix & prototype execution **only** (breaks circular dependency on unmeasured Win 11 Home HCS availability and unprivileged WHPX execution).
> - **`D0-Ratified` (`Status: Accepted`):** Signed immediately after `01.4` measurements clear the Tie-Breaker Table below; locks Phases `02`, `03`, `04`, and `07` without generating redundant superseding ADRs. Any later fallback switch (e.g., `AD-1B→1A`, `AD-2C→2B`) requires a superseding ADR linked from `docs/document-register.json`.

### Backend Tie-Breaker Thresholds & Hardware-Matrix Ownership (`GAP-02`)

| Criterion | Pass Threshold (Disqualifies Candidate if Missed) | Measured In | Decision Impact |
|---|---|---|---|
| **Win 11 Home x64 SKU pass** | Boots signed Linux guest + runs Python fixture on unprivileged Home token | `01.1`, `01.3` | Fails → cannot be sole consumer default |
| **Unprivileged token runtime** | Start/exec/cancel/teardown run with zero routine UAC post-feature-enablement | `01.3` | Fails → escalate to `AD-2B` (`perMachine: true` + `%ProgramFiles%` broker) |
| **Cold-start latency (Trusted VM)** | Median **`≤ 20 s`** (warm restart **`≤ 8 s`**) across 5 runs | `01.4` | Tie-breaker: prefer faster verified backend |
| **Job VM cold-start + cancel/teardown** | Spawn-to-ready **`≤ 5 s`**; cancel **`≤ 10 s`**; teardown **`≤ 15 s`** (`AUD-28`) | `01.2`, `01.4` | Fails → disqualify candidate |
| **Idle RAM overhead on 16 GB host** | Trusted VM + host hypervisor overhead leaves **`≥ 2.00 GB`** free headroom (`GAP-23`) | `01.4` | Fails → cannot ship as 16 GB default |
| **Hardware-matrix & sign-off owners** | **Hardware supply:** `Platform Owner` (Win 11 Home/Pro/Ent, VBS/HVCI/SAC VMs) · **Ratification:** `Owner` | `D0-Provisional` / `D0-Ratified` | Blocks `01.1` start / `02` start respectively |

### AD-1 — Windows 11 Home Virtualization Backend

**Evidence (`#5`, `AUD-01`):** Microsoft excludes Windows 11 Home from the Hyper-V management role (`root\virtualization\v2` WMI v2). Today's v3 app uses `apps/mission-control/electron/runtime-embedded-wsl2.ts` (`L179-L241`) to import a Linux distro via `wsl.exe --import` and run Docker — the path v4 rejects. Crucially, `WinHvPlatform.dll` (WHPX) is enabled by **`HypervisorPlatform`**, **not** `VirtualMachinePlatform` alone — probing must check **both** `HypervisorPlatform` and `VirtualMachinePlatform` plus `bcdedit` `hypervisorlaunchtype`. Phase `01.1` also evaluates **HCS (`computecore.dll` / `HcsCreateComputeSystem` + Linux Utility VM)** as a third backend option alongside Hyper-V WMI v2 and raw WHPX.

| Backend Option | Windows Editions Supported | Binary Footprint & Signing/CVE Burden | Security / Isolation | Engineering & Operational Tradeoffs |
|---|---|---|---|---|
| **A. Hyper-V WMI v2 only** | Pro, Enterprise, Education (Home **excluded**) | Low (OS-provided Hyper-V) | Strong OS-managed VM boundary | Leaves consumer Windows 11 Home buyers unsupported; requires elevated Windows broker service (see `AD-2`). |
| **B. WHPX (`WinHvPlatform.dll` + `HypervisorPlatform` + `VirtualMachinePlatform`) microVM [RECOMMENDED]** | **Home + Pro + Enterprise** (x64 with SLAT/VT-x/AMD-V) | Moderate-high (bundled/signed user-mode VMM such as Cloud Hypervisor or QEMU-WHPX; ongoing VMM CVE patching) | Strong hypervisor-enforced guest isolation per VM (Trusted + disposable Job VM) | Requires enabling **`HypervisorPlatform`** (and checking `VirtualMachinePlatform` + `bcdedit` `hypervisorlaunchtype`) + 1 reboot if off. Avoids Hyper-V WMI v2 Pro-only lock-in and avoids elevated runtime broker for routine VMs. |
| **C. HCS (`computecore.dll` / `HcsCreateComputeSystem` + Linux Utility VM) *(3rd evaluated option)*** | Pro, Enterprise, Education (verify exact Home SKU availability in `01.1` — historically restricted/partial vs WHPX) | Low (OS-provided `computecore.dll` utility-VM API; signed guest kernel/rootfs only, no custom VMM CVE burden) | Strong OS-managed utility-VM boundary without WMI v2 complexity | Cleaner lifecycle API than Hyper-V WMI v2 with lower VMM signing/CVE maintenance than raw WHPX; compare Home edition availability, latency, and privilege needs directly against Option B in `01.1`. |
| **D. Pure Software Emulation** | All x64 (even nested-virt-blocked) | High (QEMU TCG) | Same guest boundary conceptually, harder latency/timeout budgets | **5×–20× slower** compilation; unacceptable default DX. Reserve solely as opt-in diagnostic or last-resort fallback if proven viable in Phase 01. |

**Owner ADR record:** `docs/adr/ADR-0001-windows-virt-backend.md` `(proposed)` — Status: `Proposed` · Default: `B (WHPX microVM), benchmarked alongside C (HCS computecore.dll) and A (WMI v2) in 01.1` · Conflict check: `docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md` (`D1–D3`) · Approver / Date: `Owner / TBD at Gate D0`.

### AD-2 — Installer Privilege & Broker Model

**Evidence (`#5`, `AUD-30`):** `apps/mission-control/package.json:89-90` currently configures NSIS as `"perMachine": false` (installs per-user to `%LOCALAPPDATA%` with no routine UAC prompt) while keeping `"allowElevation": true`. An elevated Windows Service or Hyper-V/HCS broker **cannot** live safely in user-writable `%LOCALAPPDATA%` (local privilege escalation vector). Additionally, `apps/mission-control/build/installer.nsh:244-263` only cleans `$APPDATA\theFactory Mission Control`, leaving `%LOCALAPPDATA%\theFactory\Engine` (`apps/mission-control/electron/backend-health.ts:59-60`) orphaned on purge. **HKCU↔HKLM Upgrade Note (`AUD-30`):** Switching from `v3.1.1` `perMachine: false` (`%LOCALAPPDATA%` / HKCU ARP) to `v4.0` `perMachine: true` (`%ProgramFiles%` / HKLM ARP) leaves colliding HKCU and HKLM entries side by side unless `07.3` detects, migrates, and removes the superseded install after reconciliation succeeds.

| Option | Install Location & UAC | Security Posture | Tradeoffs |
|---|---|---|---|
| **A. Keep `perMachine: false` + elevated broker inside `%LOCALAPPDATA%`** | `%LOCALAPPDATA%`, no install UAC | **UNSAFE — REJECT** | User-writable binary path executed by an elevated service creates a direct LPE vulnerability. Must not ship. |
| **B. `perMachine: true` (`%ProgramFiles%`) + elevated Hyper-V/HCS broker service** | `%ProgramFiles%`, **UAC required** at install/upgrade | Strong (admin-owned immutable binary dir, ACL'd named pipe, `SERVICE_SID_TYPE_RESTRICTED`) | Matches Hyper-V WMI v2 (`AD-1A`) / HCS if elevated. Triggers HKCU↔HKLM migration handling (`07.3`); standard users need IT help to install/update. |
| **C. WHPX user-mode VMM + `perMachine: false` [RECOMMENDED with AD-1B]** | `%LOCALAPPDATA%`, **no routine UAC** (one-time UAC only if `HypervisorPlatform`/`VirtualMachinePlatform` is off) | Strong (no permanent elevated service needed; per-user ACL'd pipe + hypervisor isolation) | Preserves today's low-friction per-user installer model and avoids a permanently elevated daemon attack surface. Requires verifying in `01.3` that WHPX works strictly unprivileged after one-time feature enablement and reboot. |

*Note:* If `01.1` / `01.3` disqualifies `AD-1B` (WHPX) and forces Hyper-V WMI v2 (`AD-1A`) or elevated HCS (`AD-1C`), automatically escalate via superseding ADR to **`AD-2B`** (`perMachine: true` in `%ProgramFiles%`, or separate signed per-machine broker MSI + per-user UI).

**Owner ADR record:** `docs/adr/ADR-0002-installer-privilege-broker.md` `(proposed)` — Status: `Proposed` · Default: `C (WHPX user-mode VMM), fallback B via superseding ADR if WMI v2/elevated HCS required` · Conflict check: `docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md` (`D1–D3`) · Approver / Date: `Owner / TBD at Gate D0`.

### AD-3 — Desktop Data Store Profile, 16 GB RAM Budget & Ephemeral Stores

**Evidence (`#8`, `#6`, `AUD-06`, `AUD-37`):** Measured `mem_limit` sums from `deploy/docker-compose.yaml` and `deploy/docker-compose.company-lite.yaml` prove that running the full 6-DB stack inside a Trusted VM alongside a multi-service Job VM and Windows 11 host OS cannot fit comfortably in 16 GB RAM:

| Profile / Component | Unprofiled Services | Aggregate `mem_limit` | Notes & Host Headroom (16 GB vs 32 GB) |
|---|---:|---:|---|
| **Base 6-DB stack** | 21 | **22.00 GB** (22,528 MB) | 7 data/bouncer svcs = **11.25 GB** (`postgres` 4g, `redis` 3g, `milvus` 1536m, `qdrant` 1g, `neo4j` 1g, `object-store` 512m, `pgbouncer` 256m). **Exceeds 16 GB host RAM before Windows OS or Job VM.** |
| **`company-lite` (base limits)** | 18 | **19.00 GB** (19,456 MB) | Profiles `milvus`, `neo4j`, `object-store` under `full-6db-stores` (`docker-compose.company-lite.yaml:15-22`, `-3.0 GB`). |
| **`company-lite` (with lite overrides)** | 18 | **14.75 GB** (15,104 MB) | Overrides `postgres`→`2g`, `redis`→`1g`, `jaeger`→`256m` (`docker-compose.company-lite.yaml:25,29,36`, −4,352 MB). **Corrected from v2.1's `11.75 GB` double-subtraction error (see Appendix A).** Leaves only ~1.25 GB nominal before Windows OS (~3–4 GB) + Job VM — **16 GB requires tuning down the 14 non-DB services (10.50 GB limits)**. **Bug:** `deploy/redis/redis.conf:22` still sets `maxmemory 3gb` (`noeviction`)! **WORM limitation (`AUD-06`):** `local_artifact_store.py` provides **best-effort tamper detection only — NOT SEC 17a-4 / S3 Object Lock `COMPLIANCE` equivalent.** |
| **Dedicated managers (optional)** | +4 | **+2.00 GB** | 512m each (`dedicated-agents` / `full-dedicated-agents` profile). |
| **Epic multi-service Job VM** (`sandbox_runner_compose.py`) | up to 6 | **up to 3.00 GiB** | `MAX_COMPOSE_SERVICES=6` × `64..512 MB` (no `mem_limit` declared in base Compose for the 12 sandbox definitions). |
| **Windows 11 host + Electron UI** | — | **~3.0–4.0 GB** | Baseline OS + Hyper-V/WHPX worker overhead + Chromium Mission Control UI. |

Two companion storage decisions are bundled into `AD-3`:
1. **Jaeger trace persistence (`deploy/docker-compose.yaml:348-361`, `company-lite.yaml:34-36`, `AUD-37`):** Today `jaegertracing/all-in-one:1.59` runs with `--memory.max-traces=5000` (`1000` in `company-lite`) — **strictly in-memory; traces do NOT survive restarts.** Classify Jaeger strictly as **ephemeral operational telemetry** and **persist W3C `trace_id`/`span_id` on every PostgreSQL audit and spend ledger row** (independent of Jaeger) so forensic evidence survives restarts.
   - *Option 3a (Recommended for v4.0 desktop default):* Keep in-memory bounded ring buffer by default (zero extra disk I/O, low RAM) with 100% sampling on error/security/spend-cap spans (`03.2`); support opt-in external OTLP export or Badger persistent store only for Enterprise/operator debugging.
   - *Option 3b:* Enable local Badger disk persistence inside the Trusted VM data disk (adds disk growth, compaction, and backup/DSAR scope).
2. **Neo4j `workspace_code_graph` (`services/orchestrator/orchestrator/neo4j_store.py:479-561`):** **None** of the `storage*.py` modules mirror `workspace_code_graph` in PostgreSQL (only `logicnode` and `mission_knowledge` are in PG).
   - *Option 3c (Recommended):* Treat `workspace_code_graph` as a **derived index rebuilt from workspace Git trees on demand** when the user enables the `full-6db-stores` (32 GB+) profile — avoids shipping Neo4j in `company-lite` and simplifies v3→v4 migration.
   - *Option 3d:* Require full Neo4j graph export/import during Phase 05 migration even for repositories whose Git history is intact.

**Owner ADR record:** `docs/adr/ADR-0003-desktop-store-profile-ram.md` `(proposed)` — Status: `Proposed` · Default: `A (company-lite 14.75 GB default, best-effort tamper detection only; SeaweedFS Object Lock COMPLIANCE mandatory for regulated/17a-4 WORM; 6-DB opt-in for 32 GB+; Jaeger ephemeral telemetry + W3C trace_id/span_id persisted in PG; Neo4j rebuild-from-Git)` · Conflict check: `docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md` (`D1–D3`) · Approver / Date: `Owner / TBD at Gate D0`.

### AD-4 — Docker Removal Scope: `08A` (Mandatory) vs `08B` (Optional CI/OCI/Helm)

**Evidence (`#7`):** Tracked Docker/OCI footprint across the repository (via `git ls-files`, excluding `node_modules/`, `dist/`, `.claude/worktrees/`):
- **20 Dockerfiles** (`7` under `services/*/Dockerfile`, `1` `apps/mission-control/Dockerfile`, `12` under `deploy/sandbox-images/*/Dockerfile`).
- **8 Compose YAML files** (`deploy/docker-compose*.yaml`).
- **18 Helm files** (`16` under `deploy/helm/thefactory/`, `scripts/validate_helm_chart.py`, `tests/services/test_phase4_helm_and_pss_validation.py`; gated at `.github/workflows/ci.yml:69` via `--require-helm`).
- **Directory hit counts:** `deploy/` (`15/86` files, `156` hits), `scripts/` (`29/73` files, `295` hits), `.github/workflows/` (`5/8` files, `180` hits — `ci.yml` 67, `release.yml` 51, `dast.yml` 30, `live-stack-gate.yml` 17, `qualification.yml` 15; plus `dr-drill.yml` `services.postgres` and `security.yml` `trivy-action` `scan-type: fs`), `tests/` (`43/381` files, `383` hits), `Makefile` (`98` hits in 279 lines), `services/` (`48/398` files, `270` hits), `apps/mission-control/` (`36/451` files, `230` hits).
- **CI virtualization reality:** Standard GitHub-hosted `ubuntu-latest` / `windows-latest` runners do **not** provide Hyper-V/WHPX nested virtualization. Replacing `live-stack-gate.yml` and `qualification.yml` for the Windows v4 stack requires **budgeted, ephemeral self-hosted Windows virtualization runners** (see Phase 08 `AUD-09`).

| Scope | What Gets Removed | Customer Benefit (Windows) | Cost / Infra Impact |
|---|---|---|---|
| **08A — Mandatory for v4.0 [RECOMMENDED]** | Zero Docker CLI, Compose, WSL2, Moby, `docker.sock`, or GHCR image pulls in the **shipped Windows desktop app, installer, maintenance utility, runtime diagnostics, and generated default project templates**. | **100%** — satisfies the core product promise and Microsoft review criteria. | Moderate; keeps `dr-drill.yml`, `dast.yml`, `security.yml`, Linux/K8s Helm builds intact while adding self-hosted Windows runner qualification for v4. |
| **08B — Optional (Explicit Owner Decision)** | **Also** remove Docker/OCI from **internal Linux CI artifact builders** (`docker-build`, `publish-images`, `dr-drill.yml` `postgres:16`, `dast.yml` `zaproxy/action-baseline`, `qualification.yml`, `NEXT_BUILD_TARGET: docker`, and all 18 Helm/K8s files). | **0%** additional benefit for Windows desktop customers (unless Linux/K8s server deployments are being permanently retired). | High — requires replacing 20-language CI builders, ZAP DAST container, and Postgres DR service container with native/self-hosted runners and dropping Helm support. |

**Owner ADR record:** `docs/adr/ADR-0004-docker-retirement-scope.md` `(proposed)` — Status: `Proposed` · Default: `A (08A mandatory; keep 08B deferred until Linux/K8s retirement is explicitly approved + self-hosted runner budget exists)` · Conflict check: `docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md` (`D1–D3`) · Approver / Date: `Owner / TBD at Gate D0`.

---

## Phase 00 — Release Baseline, Git Sync & CI Repair

**Entry criteria:** Live local checkout at `c:\software\Holygrail\theFactory` (`main` `0fe81d3e`, version `3.1.1`) and access to GitHub `origin/main` (`768027d2`).  
**Provisional effort:** 2–4 focused engineering days.  
**Swarm Groups:** `A` (`00.1` Coordinator) → `B` (`00.2` Release + `00.4` Verification) → `C` (`00.3` Verification).

### Root-Cause Context (Code-Validated)

[Main CI](https://github.com/kherrera6219/theFactory/actions/runs/53044393664) failed during model inventory export because `httpx` was missing. [PR #852](https://github.com/kherrera6219/theFactory/pull/852) moved the export into a job with dependencies, and [that run](https://github.com/kherrera6219/theFactory/actions/runs/53046104507) hit a second missing import, `thefactory_common`. Audited root cause (`#7`):

1. `scripts/export_agent_model_inventory.py:11-16` inserts only `services/orchestrator` onto `sys.path` — omitting `shared_runtime` and repo root.
2. Import chain: `export_agent_model_inventory.py:35` → `services/orchestrator/orchestrator/agent_integrations.py:849` → `:839` → `services/orchestrator/orchestrator/agent_personas.py:373` → `_resolve_context_window` (`agent_personas.py:345` lazy-imports `from .llm_delegation.capabilities import get_model_capabilities`).
3. Importing any submodule executes `services/orchestrator/orchestrator/llm_delegation/__init__.py`:
   - **Failure 1 (`httpx`):** `llm_delegation/__init__.py:43` (`import httpx`). The `release-trust` job (`.github/workflows/ci.yml:603-865`) has **no** `setup-python` / `pip install` before invoking the exporter at `ci.yml:792-795`.
   - **Failure 2 (`thefactory_common`):** `llm_delegation/__init__.py:45` (`from ..mission_flow import CEO_AGENT_ID`) → `services/orchestrator/orchestrator/mission_flow.py:6` (`from thefactory_common.taxonomy import LANGUAGE_TO_POD_MAP, ParadigmPod`). Fails even with `httpx` installed because `shared_runtime` is never on `sys.path`.
4. **Standalone `Makefile` failure:** `Makefile:172-173` (`promotion-gate`) runs `python scripts/export_agent_model_inventory.py` without `PYTHONPATH=shared_runtime` and fails identically.
5. **Audit coupling (`REL-002`):** `scripts/production_review_audit.py:506,513` hard-checks `"export_agent_model_inventory.py" in ci_text` (against `.github/workflows/ci.yml`). Moving or renaming the export without updating `REL-002` breaks `ci.yml`'s `Production Audit` step.
6. **Packaging gap:** `pyproject.toml` contains `[project]` metadata only (**no `[build-system]` or `packages`**), so `shared_runtime` and `services/orchestrator` are not pip-installable as standalone wheels without packaging updates.
7. **Verified workaround:** With `PYTHONPATH=.;services/orchestrator;shared_runtime`, the exporter runs cleanly outside pytest and emits all **70/70** registered agents (`blocked: 0`, `lifecycles: {'stable': 70}`).

### Work Orders

- [x] **00.1  Reconcile the checkout.** *(Completed 2027-01-01 on `v4/wave-0-foundation` at `768027d2`; local `backup/v3.1.1-docker` + annotated `v3.1.1` tag pushed and protected by active GitHub rulesets `31062740` `protect-backup-branches` [`refs/heads/backup/*`: `deletion`, `non_fast_forward`] and `31062741` `protect-v3-tags` [`refs/tags/v3.*`: `deletion`, `non_fast_forward`, `update`], no bypass actors.)* At C:\software\Holygrail\theFactory record branch, HEAD, Git status and names of tracked or untracked changes. Compare with 768027d. Preserve local work separately. Review differences before touching startup, deployment or security paths. Record the actual installed version.
  - **Audit enrichment (`#7`, `GAP-03`, `GAP-04`, `GAP-07`):** Confirm local `main` is `0fe81d3e` (**2 commits behind** `origin/main` `768027d2`: `8928153f` + PR #851 doc release `2026.12.31.1`) and `pyproject.toml:3` reports `3.1.1`. **Also reconcile `docs/HANDOFF_CURRENT.md` (`GAP-07`):** it is already dated `2026-12-30` (`v3.1.1` Release, `L24–L33`, ahead of `CURRENT_TODO.md`/`WORK_QUEUE.md` `2026-12-23`) and lists `"Phase 5 (pending commit)"` (`L32`) — verify whether that landed in `0fe81d3e` before tagging `v3.1.1`. **Exact Git sequence & backup ref protection (`GAP-04`):** `M apps/mission-control/next-env.d.ts` is solely Next.js flipping `./.next/dev/types/*` → `./.next/types/*` (generated diff, not feature work); live tags today are only `v1.1.0`, `v2.5.0`, `v3.0.0` (`v3.1.1` and `backup/v3.1.1-docker` do **not** exist yet). Run:
    1. Archive untracked root docs (`docs/EMBEDDED_ENGINE_PLAN.md`, `theFactory-PR853.patch`, `theFactory_Docker_Removal_and_Code_Conversion.{md,pdf}`, `theFactory_Gemini_Neon_Swarm_Handoff.md`) outside repo.
    2. `git restore apps/mission-control/next-env.d.ts`
    3. `git pull --ff-only origin main` (verify `HEAD == 768027d2`)
    4. `git branch backup/v3.1.1-docker 768027d2` && `git tag -a v3.1.1 768027d2 -m "Frozen v3.1.1 Docker baseline"`
    5. Push both refs (keep existing `origin/backup/main` `d701c8c9` and tag `v3.0.0` permanently untouched — never delete or force-push) and enable a **GitHub ruleset** blocking deletion/force-push on `backup/*` and `v3.*`.
    - **PR #853 reconciliation (`GAP-03`):** Do **not** apply `theFactory-PR853.patch` verbatim after fast-forward. It modifies **4** docs (omitting **`docs/CURRENT_TODO.md`**, `theFactory-PR853.patch:1–28`, in addition to `docs/DOCUMENTATION_CHANGELOG.md`, `docs/MASTER_INDEX.md`, `docs/document-register.json`) and injects a top banner pointing Gemini Neon to `docs/theFactory_Gemini_Neon_Swarm_Handoff.md` (`TF-26-007`) and `"verify PR #852"`, creating a split-brain source of truth. Supersede it with a **single doc-control PR** registering `docs/theFactory_v4_Master_Plan.md` `(proposed)` as `TF-26-007` (updating `docs/CURRENT_TODO.md`, `docs/HANDOFF_CURRENT.md`, `docs/DOCUMENTATION_CHANGELOG.md`, `docs/MASTER_INDEX.md`, `docs/document-register.json`, which currently ends at `TF-26-006`), and archiving the root handoff copy + superseded `docs/EMBEDDED_ENGINE_PLAN.md` (stale `43-agent` count at `L20`).
- [x] **00.2  Fix the standalone export.** *(Completed 2027-01-01: clean process without `PYTHONPATH` exits `0`, emits `70/70` `stable` agents, `blocked_agent_count == 0`; hashed `requirements/export-inventory.lock` passes `pip --dry-run --require-hashes`; `REL-002` PASS.)* Supply the repository, orchestrator and shared_runtime import roots in the export environment or install their packages explicitly. Pin dependencies. Run the exporter in a clean process outside pytest and verify that every registered agent has an entry. Keep the signing job free of unnecessary dependencies.
  - **Audit enrichment (`#7`, `AUD-34`, `GAP-05`, `GAP-06`):** Minimal fix adds repo root + `shared_runtime` to `sys.path` in `scripts/export_agent_model_inventory.py:11-16` (matching `conftest.py:16-42` and `services/orchestrator/Dockerfile:16`), and fixes `Makefile:173` (`promotion-gate`). **Hashed lockfile fix (`GAP-05`):** Live `requirements-dev.txt:7` has unhashed `httpx==0.28.1`, `services/orchestrator/requirements.txt` omits `httpx` entirely, and neither file has `--hash=` entries — so bare `pip install --require-hashes` in `ci.yml:792-795` would fail immediately. Generate a dedicated hashed lockfile **`requirements/export-inventory.lock` `(proposed)`** (e.g., `pip-compile --generate-hashes`) pinning `httpx==0.28.1` + transitive closure only, and install it via `pip install --require-hashes --no-deps -r requirements/export-inventory.lock` in `ci.yml:792-795`. **From `00.2` onward (`AUD-34`):** enforce lockfile/hash verification across toolchains (`pip install --require-hashes`, `npm ci`, `cargo --locked`) and pin every new/edited GitHub Actions `uses:` reference to a **full 40-char commit SHA** (with version comment), `permissions: contents: read`, and `persist-credentials: false`. **Preserve `REL-002`** (`scripts/production_review_audit.py:506,513`) or update it in lockstep if the export moves out of `ci.yml`. **Wheel-packaging exit rule (`GAP-06`):** `pyproject.toml` (`L1–L57`) lacks `[build-system]`/`packages` while `shared_runtime` (`thefactory_common`) is imported directly across `is_agent.py:16`, `mission_flow.py:6`, `protocol.py:10`, and `tracing.py:10`; keep minimal `sys.path` **strictly** in `scripts/export_agent_model_inventory.py:11-16` + `Makefile:173` to unblock CI now, and make converting `shared_runtime` and `services/*` to `[build-system]` wheel packages a **mandatory `03.2` exit criterion** (never defer beyond `03.2`). Assert exact `70/70` agents (`blocked: 0`).
- [x] **00.3  Test the handoff.** *(PASS 2027-01-01 — live GitHub Actions fresh-runner handoff verified on commit `b2cd4674`, Draft PR `#854`, run [`53214193204`](https://github.com/kherrera6219/theFactory/actions/runs/53214193204), jobs `164789742726` & `164789815745` both `success`, `ubuntu-26.04 (20261220.41.1)`, zip `sha256: 5d6215f3746388959acb88fdcf5989ca36605c90584bb8a46a18f1ed3accfc4a` matched, remote LF JSON `26,502` bytes `sha256: 23bfc44122409e67fc0424fae09c17310f680ca2f699c7989906ad5abb5a7327`, `70/70` `stable` agents, `blocked_agent_count=0`, `secret_hits=0`. Earlier local Windows CRLF rehearsal was `27,390` bytes `sha256: 64102426032d5f589ed8d3fbcc33ab82c2095359e9947840f65f145ba86306da`; hashes differ across OSes due to LF vs CRLF and timestamp, while each run matched its own upload/copy digest.)* Download the resulting artifact on a fresh runner. Verify its expected subdirectory, digest and valid JSON. Confirm the inventory contains no credentials. Exercise the restore step in a non-publishing job before checking main promotion.
  - **Audit enrichment (`#7`):** Confirm `ci.yml:603-865` (`release-trust`) consumes the artifact without needing `setup-python` or `httpx` in the signing step (`ci.yml:624-631` `docker-build`/`sbom` gates remain intact until Phase 08).
- [ ] **00.4  Freeze comparison evidence.** *(Live read-only + deterministic `$0.00` provider-fixture baseline PASS 2027-01-01 in [v311_baseline_2027-01-01.md](evidence/v311_baseline_2027-01-01.md) & [phase-00-exit.json](evidence/phase-00-exit.json): `21` running `thefactory-app-*` containers [`20` healthy, `1` `docker-proxy` up no HC; `2,107.78 MiB` / `22,528.0 MiB`, `28.64%` CPU], `11/11` HTTP `200`, `69` env var names only, and **`248 passed / 0 failed / 0 skipped`** across all 5 scenarios in `20.026s` with `paid_llm_calls: 0`. Remaining external/human gate: clean-install Windows VM verification & `00.5d-3` interactive UAC reinstall; live paid-LLM runs optional / not executed at `$0.00` budget.)* Record a clean install, restart, new build, repository repair, port, cancellation and blocked mission. Use fixed inputs and provider fixtures. Capture outputs, cost decisions, checks, event order and a sanitized environment manifest. Classify any existing failures.
  - **Audit enrichment (`#5`, `#6`, `#8`, `GAP-08`):** **Execution order fix (`GAP-08`):** Run `00.4` **after** `Phase 00.5` `Fix Now` items + `00.5e` Pillar 1–7 sanity gate (`00.1–00.3 → 00.5 Fix Now & 00.5e → 00.4 Baseline Capture with LIVE_STACK_REQUIRED=1 → 01.1`) so baseline fixtures reflect an honest live stack rather than known broken gates. Record the **actual `v3.1.1`** baseline alongside remaining deferred defects so v4 parity diffs do not inherit false greens.

### Exit Criteria & Rollback

- **Exit Criteria (Pass):** Local `main` reconciled with `origin/main` (`768027d2`) with untracked/local work preserved; root-file placement resolved; clean non-pytest invocation of `scripts/export_agent_model_inventory.py` and `Makefile:173` emits all `70/70` agents (`blocked: 0`); fresh-runner artifact handoff verified with SHA-256 and zero secrets; `REL-002` (`scripts/production_review_audit.py:506,513`) passes; baseline fixtures recorded with named reviewer and classified existing failures.
- **Rollback / If Blocked:** Keep release publication paused. Leave `main` unmodified if PR #853 doc placement needs owner confirmation; revert only the isolated CI workflow commit if it regresses unrelated `ci.yml` jobs. A read-only or isolated Phase 01 feasibility experiment may run in parallel without claiming the build is qualified.

**Code anchors:** `scripts/export_agent_model_inventory.py:1-18,35` · `conftest.py:16-42` · `shared_runtime/thefactory_common/taxonomy.py` · `services/orchestrator/Dockerfile:16` · `services/orchestrator/orchestrator/agent_personas.py:345,373` · `services/orchestrator/orchestrator/agent_integrations.py:839,849` · `services/orchestrator/orchestrator/llm_delegation/__init__.py:43,45` · `services/orchestrator/orchestrator/mission_flow.py:6` · `.github/workflows/ci.yml:603-865,792-795` · `Makefile:172-173` · `scripts/production_review_audit.py:506,513` · `pyproject.toml:3`.

---

## Phase 00.5 — Pre-v4 Code-Audit Bug & Hardening Remediation

**Entry criteria:** Phase 00 checkout reconciliation (`00.1`) complete.  
**Purpose:** Triage every concrete defect uncovered by the 4-worker code audit (`#5`, `#6`, `#8`) plus open `v3.1.1` backlog items (`docs/CURRENT_TODO.md`, `docs/WORK_QUEUE.md`) so the team **never** carries silent security bugs into v4 **and never** wastes time patching throwaway WSL2/Compose code.

**Tagging Legend:**
- **`Fix Now (v3.1.x)`** — Active security, verification-integrity, data-safety, CI/gate, or drift defect affecting current `v3.1.1` releases, baseline captures (`00.4`), or shared code reused directly by v4. Fix immediately before/alongside Phase 01.
- **`Fix During Port (v4.0)`** — Lives inside WSL2/Docker/Compose/v3 paths being replaced in Phases 02–07; record as a **mandatory parity/regression test** during the port instead of double-editing throwaway code.

### 00.5a — Electron & Desktop v3 Defects (from `#5`)

| ID | Defect & Impact | Exact File : Line | Disposition |
|---|---|---|---|
| **00.5a-1** | **SHA-256 verification skipped in prod:** `resolveActiveRuntimeProvider` never passes `rootfsExpectedSha256` to `EmbeddedWsl2MobyRuntime` (and `package.json:42-58` does not bundle `engine/rootfs.tar.gz`). | `apps/mission-control/electron/backend-health.ts:60-67`; `apps/mission-control/package.json:42-58` | **`Fix During Port (v4.0)`** — Phase 02/07 enforces mandatory signature + SHA-256 on signed VM disks and fails closed. |
| **00.5a-2** | **Broken `tee` + `/bin/sh -c` fallback:** Runs `tee` with `stdio: "ignore"` (`runtime-external-docker.ts:28`), truncating `/etc/thefactory-engine-id`, then invokes `/bin/sh -c` via `env`. | `apps/mission-control/electron/runtime-embedded-wsl2.ts:217-231`; `apps/mission-control/electron/runtime-external-docker.ts:28` | **`Fix During Port (v4.0)`** — WSL2 provider retired; never invoke shell strings in Rust supervisor/broker (Phase 02.4). |
| **00.5a-3** | **Ignored exit codes & missing `chown` on TLS keys:** Discards every `runWslRoot` result and `chmod 0600`s `redis.key`/`server.key` owned by `root:root`. | `apps/mission-control/electron/runtime-embedded-wsl2.ts:266-299` | **`Fix During Port (v4.0)`** — Verify exit codes and per-service key ownership in Trusted VM provisioning (Phase 03.2). |
| **00.5a-4** | **Raw Windows paths passed to `wsl.exe` on stop/uninstall:** `stopFactory` and maintenance pass Windows `deployDir`/`envPath` without `windowsPathToWslMount()` or ownership marker checks. | `apps/mission-control/electron/backend-health.ts:424-426`; `apps/mission-control/electron/maintenance.ts:120-125,140-152` | **`Fix During Port (v4.0)`** — Replace `wslDockerRunner` with installation-ID-scoped Rust stop/remove commands (Phase 07.4). |
| **00.5a-5** | **Cross-OS path leak into Windows Git bridge:** Forwards Linux `SANDBOX_WORKSPACE_HOST_ROOT` (`/var/lib/thefactory/...`) into Windows Next.js `path.resolve(...)`. *(Line refs corrected per `GAP-09`.)* | `apps/mission-control/electron/factory-stack.ts:440-441`; `apps/mission-control/app/api/local/git-bridge/_lib/host-git-bridge.ts:75-81` | **✅ Completed (2027-01-01, Wave 0)** — `Fix Now (v3.1.x)` verified (`#69`). Active Windows bug in `v3.1.1`; strip **only POSIX `/...` roots on `win32`** so Windows paths still forward cleanly (note existing test impact in `GAP-10`). |
| **00.5a-6** | **TOCTOU runtime lock & ignored conflict:** `existsSync`→`writeFileSync` race allows same-backend overwrite, unconditionally deletes lock on `release()`, and `main.ts` only logs conflict without blocking startup (`mode: 0o600` is NTFS-advisory only). | `apps/mission-control/electron/runtime-provider.ts:133-182`; `apps/mission-control/electron/main.ts:208-215` | **`Fix During Port (v4.0)`** — Replaced by atomic OS-backed ownership lock in Rust `supervisor` (Phase 02.3; test stale lock + double launch). |
| **00.5a-7** | **Non-recoverable retry loop:** Loops `provider.provision()` + Retry even for `virtualization-disabled`, `policy-denied`, or `distro-ownership-mismatch`; `dockerState()` (`L85-L90`) flattens those into `"not-running"`. | `apps/mission-control/electron/backend-health.ts:85-90,149-176` | **`Fix During Port (v4.0)`** — Structured `retryable: bool` diagnostics in Phase 02.1 contract + Phase 07.2 preflight UI. |
| **00.5a-8** | **Case-sensitive distro check & pre-ownership root `cat`:** Uses `includes()` and runs `wsl --user root /bin/cat` before confirming ownership. | `apps/mission-control/electron/runtime-embedded-wsl2.ts:150-162` | **`Fix During Port (v4.0)`** — Retired with WSL2; validate installation ID before any privileged read in Phase 02.4. |
| **00.5a-9** | **Double `resolveHostMounts` discarding `envOverrides`:** `startFactoryStack()` re-runs `mkdir`/`chown` with `tlsMounts: {}` and drops returned `envOverrides`. | `apps/mission-control/electron/backend-health.ts:345-355` | **`Fix During Port (v4.0)`** — Eliminated by declarative Rust service manifest in Phase 03.1/03.3. |
| **00.5a-10** | **Untested IPC type drift & stale test keys:** `runtime-provider.test.ts` passes stale keys (`allowedOrigin`, `getStartingWindow`, `onStartingAction`) instead of `getAllowedOrigin`, `getStatusWindow`, `openLogs` (`ipc-handlers.ts:105-110`), hidden by `electron/tsconfig.json:28` (`"exclude": ["*.test.ts"]`). `preload.ts:71-79` exposes `getRuntimeConfig`/`setRuntimeConfig` missing from `electron-bridge.ts`, forcing an unsafe cast in `RuntimeEnginePanel.tsx:36`. | `apps/mission-control/electron/runtime-provider.test.ts:196-237`; `apps/mission-control/electron/tsconfig.json:28`; `apps/mission-control/electron/ipc-handlers.ts:105-110`; `apps/mission-control/electron/preload.ts:71-79`; `apps/mission-control/app/lib/electron-bridge.ts`; `apps/mission-control/app/(shell)/settings/components/RuntimeEnginePanel.tsx:36` | **✅ Completed (2027-01-01, Wave 0)** — `Fix Now (v3.1.x)` verified (`#69`, `tsconfig.test.json` exit `0`). Type-checking tests and aligning `electron-bridge.ts` immediately prevents contract drift before Phase 02.1 schema generation. |
| **00.5a-11** | **NSIS dead `"running"` branch & purge orphan:** `FactoryDockerState` never sets `"running"` (dead branch `L112-L113`); `purge` deletes `$APPDATA\theFactory Mission Control` but leaves `%LOCALAPPDATA%\theFactory\Engine` orphaned. | `apps/mission-control/build/installer.nsh:87-94,112-113,244-263`; `apps/mission-control/electron/backend-health.ts:59-60` | **`Fix During Port (v4.0)`** — Replace entire Docker prereq page and enumerate all v4-owned roots in Phase 07.4 uninstall/purge. |
| **00.5a-12** | **Unsigned packaging config:** `signtoolOptions` specifies only `publisherName` with no signing cert configuration; `package.json:15-17` still sets `NEXT_BUILD_TARGET=docker`. | `apps/mission-control/package.json:15-17,68-71` | **`Fix During Port (v4.0)`** — Configure Authenticode PE signing & rename build target in Phase 07.1 / Phase 08 (note `v3.1.x` installers remain explicitly labeled `NotSigned` until cert arrives; require explicit **`v3.1.1 NotSigned → v4.0 Signed`** publisher-change in-place upgrade test per `AUD-11`). |
| **00.5a-13** | **Fail-open Electron IPC origin check (`AUD-19`):** `isTrustedIpcSender` returns `true` when `allowedOrigin` is null/empty or `senderFrame` is absent, and permits *any port* on `localhost`/`127.0.0.1` via portless `LOOPBACK_HOSTS` matching. | `apps/mission-control/electron/ipc-handlers.ts:34-37,56-57` | **✅ Completed (2027-01-01, Wave 0)** — `Fix Now (v3.1.x)` verified (`#69`, `ipc-handlers.test.ts` PASS). Active security gap; change `isTrustedIpcSender` to **fail closed** (reject missing `allowedOrigin`, missing `senderFrame`, and non-`file:` origins; require exact scheme+host+port match). Carry automated `BrowserWindow` hardening invariant tests into Phase 02. |
| **00.5a-14** | **HKLM ARP deletion bug on custom install paths (`AUD-14`):** Unconditionally deletes `HKLM\...\Uninstall\${UNINSTALL_APP_KEY}` whenever `$PROGRAMFILES64\${PRODUCT_NAME}\${APP_EXECUTABLE_FILENAME}` does not exist — so any per-machine install into a custom path (e.g., `D:\theFactory`, permitted by `"allowToChangeInstallationDirectory": true`) **deletes its own valid ARP registration**, breaking Intune/SCCM detection, upgrades, and Settings uninstall. | `apps/mission-control/build/installer.nsh:150-152`; `apps/mission-control/package.json:76,89-90` | **✅ Completed (2027-01-01, Wave 0)** — `Fix Now (v3.1.x)` verified (`#69`, `installer-nsh.test.ts` PASS). Never delete the HKLM uninstall key unless its own `InstallLocation`/`UninstallString` proves it is orphaned and `$installMode != "all"`. Validate custom-path `/S /allusers /D=` behavior in Phase 07. |

### 00.5b — Sandbox, Compose & NightShift Drift (from `#6`)

| ID | Defect & Impact | Exact File : Line | Disposition |
|---|---|---|---|
| **00.5b-1** | **Silent runtime downgrade in Compose runner:** `sandbox_runner_compose.py` validates `_effective_runtime` then **discards it** instead of passing it to `run_compose_spec_in_sandbox`, so `runsc`/`kata` is not applied to multi-service Epic runs. | `services/orchestrator/orchestrator/sandbox_runner_compose.py:121-123,155-158` | **✅ Completed (2027-01-01, Wave 0)** — `Fix Now (v3.1.x)` verified (`#69`, `runtime=effective_runtime`). Real containment regression on active `v3.1.1` multi-service Epic runs; preserve strict runtime selection in Phase 04.3. |
| **00.5b-2** | **Hardening drift vs `sandbox_validators.py`:** `rqca_sandbox_commands.py` emits `memswap_limit: {memory_mb}m` (rejected by `sandbox_validators.py:345`, zero-swap rule), sets `pids_limit: 64` (vs `256` in `SANDBOX_SECURITY_FLAGS` & `sandbox_compose.py:132`), omits `exec` on `/tmp` tmpfs (breaks compiled builds), omits `seccomp=<profile>` (vs `sandbox_compose.py:105-107`), and uses `rqca_internal` instead of `epic_internal` (so `sandbox_runner.py:174` orphan reaper misses it). | `services/orchestrator/orchestrator/rqca_sandbox_commands.py:519-591`; `services/orchestrator/orchestrator/sandbox_validators.py:345`; `services/orchestrator/orchestrator/sandbox_compose.py:105-107,132,141,148`; `services/orchestrator/orchestrator/sandbox_runner.py:174` | **✅ Completed (2027-01-01, Wave 0)** — `Fix Now (v3.1.x)` verified (`#69`). Active hardening & orphan-leak bug in `v3.1.1`; also establishes the exact single parity baseline for Phase 04. |
| **00.5b-3** | **Unpinned / mismatched NightShift images:** Uses unpinned `node:22-slim` / `python:3.12-slim` (not in `rqca_agent.py`'s `_PINNED_OFFICIAL_IMAGE_DIGESTS`, which pins `node:20-slim` & `python:3.11-slim`). | `services/orchestrator/orchestrator/nightshift_jobs.py:260`; `services/orchestrator/orchestrator/rqca_agent.py:158-316` | **✅ Completed (2027-01-01, Wave 0)** — `Fix Now (v3.1.x)` verified (`#69`). Supply-chain drift on untrusted execution images; pin by SHA-256 digest now and convert to signed packs in Phase 06.1. |
| **00.5b-4** | **Split multi-container executor paths:** `rqca_agent.py:812` & `sandbox_compose.py:170` hard-block `run_compose_in_sandbox` when `SANDBOX_EXECUTOR_URL` is set, even though `sandbox_runner.py:604` serves `POST /internal/sandbox/execute-compose` (gated by `DOCKER_PROXY_ALLOW_NETWORKS=1`, default `0` in `deploy/docker-compose.yaml:469,515`). | `services/orchestrator/orchestrator/rqca_agent.py:812`; `services/orchestrator/orchestrator/sandbox_compose.py:170`; `services/orchestrator/orchestrator/sandbox_runner.py:591-604`; `deploy/docker-compose.yaml:469,515` | **`Fix During Port (v4.0)`** — Unified into the single Job VM contract (`SandboxComposeSpec` replacement) in Phase 04.1/04.3. |
| **00.5b-5** | **Missing `ulimit` (`nofile`/`nproc`) parity in multi-service specs:** `sandbox_compose.py` does not enforce `ulimit` limits like `SANDBOX_SECURITY_FLAGS` (`sandbox_exec.py:104-122`). | `services/orchestrator/orchestrator/sandbox_compose.py`; `services/orchestrator/orchestrator/sandbox_exec.py:104-122` | **`Fix During Port (v4.0)`** — Require full `ulimit` + seccomp (`deploy/sandbox-seccomp.json`) parity inside the disposable Job VM in Phase 04.3. |
| **00.5b-6** | **TypeScript dual-runtime gap & `verify_sandbox_images.py` blind spot:** `rqca_agent.py:170` uses `denoland/deno:latest@sha256:...` while vendored tests/typecheck/browser-smoke use `thefactory/sandbox-test-node:1` (Node 20). `scripts/verify_sandbox_images.py` skips `browser` + all 8 upstream-only languages. | `services/orchestrator/orchestrator/rqca_agent.py:170,322-344`; `scripts/verify_sandbox_images.py` | **`Fix During Port (v4.0)`** — Resolve in Phase 06.1 when authoring signed packs (20 languages + browser runner). |

### 00.5c — Data Stores, `company-lite`, Hardcoded DNS & Spend Ledger (from `#8`)

| ID | Defect & Impact | Exact File : Line | Disposition |
|---|---|---|---|
| **00.5c-1** | **Redis OOM hazard under `company-lite`:** `deploy/redis/redis.conf:22` sets `maxmemory 3gb` with `maxmemory-policy noeviction` (`L23`), while `company-lite` caps Redis at `mem_limit: 1g` (`L29`) — container gets OOM-killed before Redis enforces `maxmemory`. | `deploy/redis/redis.conf:22-23`; `deploy/docker-compose.company-lite.yaml:29` | **✅ Completed (2027-01-01, Wave 0)** — `Fix Now (v3.1.x)` verified (`#69`, `redis.entrypoint` `--maxmemory 768mb`). Active crash risk for anyone running `company-lite` today; parameterize `maxmemory` below `mem_limit` (e.g., `768mb` for `1g`) and reuse in Phase 03. |
| **00.5c-2** | **Hardcoded `"jaeger"` probe (no env override) & `object-store:9000` fallback:** `probe_jaeger()` opens a TCP socket to literal `("jaeger", 4318)` even in `company-lite`; `proxy_helpers.py` hardcodes `"object-store"` port `9000`; `tracing.py` defaults to `"http://jaeger:4318/v1/traces"`. | `services/orchestrator/orchestrator/app_lifecycle.py:188-193`; `services/api-gateway/api_gateway/proxy_helpers.py:471`; `shared_runtime/tracing.py:66` | **`Fix During Port (v4.0)`** — Convert all 44 container-DNS refs (`15` files in `services/`), 47 `/app` refs (`16` files in `services/`), and `shared_runtime/crypto_signing.py:45` to resolved config/loopback endpoints in Phase 03.2. |
| **00.5c-3** | **`local_artifact_store.py` prod block & weak legal hold:** `local_fallback_active()` blocks `production`/`prod`/`staging`, and legal hold relies on `chmod 0o444` (weaker than S3 Object Lock `COMPLIANCE`, silently logs/skips errors, NTFS-advisory only). | `services/orchestrator/orchestrator/local_artifact_store.py:26-41,72-77` | **`Fix During Port (v4.0)`** — Split "local single-tenant strict" from "requires S3" and harden immutability/fail-closed behavior in Phase 03.2 / `AD-3` before defaulting desktop to `company-lite`. |
| **00.5c-4** | **In-memory spend-ledger reservations:** `_INFLIGHT_RESERVATIONS`, `_MISSION_SPEND_POLICIES`, and `_SPEND_LOCKS` live only in process memory (`try_reserve_mission_spend` at `L739-L785`) — lost on restart or split across parallel supervisors. | `services/orchestrator/orchestrator/llm_cost_ledger.py:624-652,739-785,788` | **`Fix During Port (v4.0)`** — Mandatory Phase 03 safeguard (`AUD-23`): replace with strict **write-ahead PostgreSQL protocol** (`INSERT ... ON CONFLICT (mission_id, request_id) DO NOTHING`, `reserved → settled / released / ambiguous`, never auto-retry `ambiguous`) before enabling parallel workers or upgrades. |
| **00.5c-5** | **Plaintext backups, `docker compose exec -T` coupling & DPAPI plaintext fallback:** `scripts/backup_full_stack.py` writes unencrypted manifests/dumps (`compose = ["docker", "compose", "-f", ...]` `L222`, `exec -T` at `L92-L106`, `L124-L156`, `L270-L274`, `L276-L280`). Companion gap (`AUD-33`): `apps/mission-control/electron/security.ts:154-171` falls back to plaintext `envKey` (`protectedAtRest: false`) if `safeStorage.isEncryptionAvailable()` is false. | `scripts/backup_full_stack.py:92-106,124-156,222,270-280`; `apps/mission-control/electron/security.ts:154-171` | **`Fix During Port (v4.0)`** — Refactor backup transport to direct DB/binary commands with streaming **AEAD envelope encryption** (`AUD-08`, Phase 05.2); enforce **current-user DPAPI + entropy, fail-closed** (block plaintext key write when DPAPI is unavailable, `AUD-33`, Phase 02). |
| **00.5c-6** | **Jaeger in-memory only & Neo4j non-PG graph:** Jaeger `1.59` uses `--memory.max-traces=5000` (`1000` in `company-lite`); Neo4j `workspace_code_graph` is absent from PostgreSQL `storage*.py`. | `deploy/docker-compose.yaml:348-361`; `deploy/docker-compose.company-lite.yaml:34-36`; `services/orchestrator/orchestrator/neo4j_store.py:479-561` | **`Fix During Port (v4.0)`** — Implement per `AD-3` decisions in Phase 03 / Phase 05. |

### 00.5d — Open `v3.1.1` Backlog (`docs/CURRENT_TODO.md` & `docs/WORK_QUEUE.md`)

> **Doc-drift note:** `docs/CURRENT_TODO.md` and `docs/WORK_QUEUE.md` both carry header date `2026-12-23` (covering `v2.5.0`), lagging `pyproject.toml:3` (`3.1.1`). Reconcile their status headers during Phase 09.2 (or earlier if touching docs in Phase 00).

| ID | Open Backlog Item | Source / Anchor | Disposition |
|---|---|---|---|
| **00.5d-1** | **Remove temporary `pillow` CVE ignore (`CVE-2026-137940`):** Upgrade to `pillow>=13.1.0` once published on PyPI (**rechecked `2027-01-01`: `13.0.0` still latest, `13.1.0` absent**) and drop `--ignore-vuln CVE-2026-137940`. | `docs/CURRENT_TODO.md:34,40`; `.github/workflows/security.yml:42-44` | **`Fix Now (v3.1.x)`** — **30-day max waiver expiry (`2027-01-31`) & CVE SLA (`AUD-46`):** owner + rationale required, auto-fails CI after 30 days; SLAs `CRITICAL ≤ 7d`, `HIGH ≤ 30d`, `MEDIUM ≤ 90d`. Mandatory **`Q10`** closure gate before v4.0 release. |
| **00.5d-2** | **Confirm assigned DISA releases for `P24-10` and `P24-11`:** Verify Knowledge Lake compliance references before relying on them and compare matched V2 vs V3 missions in an authorized test environment. | `docs/CURRENT_TODO.md:25` | **`Fix Now (v3.1.x)`** — Content/compliance verification task independent of Docker; **explicit `Q10` gate (`AUD-46`)** — block external compliance/partner claims until verified DISA IDs are closed. |
| **00.5d-3** | **`v3.1.1` interactive installer verification (carry-over from `v2.5.0` UAC item):** Complete manual interactive UAC uninstall/reinstall verification of the current `v3.1.1` Windows installer (`%APPDATA%` TLS cert preservation + PolyForm Noncommercial terms check). Note: `CURRENT_TODO.md:15,38` still cites `2.5.0.exe` (`NotSigned`). | `docs/CURRENT_TODO.md:15,38`; `pyproject.toml:3` | **`Fix Now (v3.1.x)`** — Required to establish a trustworthy v3 baseline (`00.4`) and verify v3→v4 migration source media (Phase 05). |
| **00.5d-4** | **Verify/fix live-gate & sandbox base-image items *(corrected from stale `docs/WORK_QUEUE.md:31` per `GAP-09`)*:** Live code already sets `LIVE_HTTP_TIMEOUT_SECONDS` default to **`30.0`** (`tests/services/live_stack_auth.py:78`, `live_stack_required()` at `L89–L93`) and `@sha256:`-pins `ocaml`/`scala` (`services/orchestrator/orchestrator/rqca_agent.py:198,303`). Actual remaining items: (1) enforce **`LIVE_STACK_REQUIRED=1`** in baseline/CI runs so silent skips cannot occur; (2) verify/tune **`API_RATE_LIMIT_PER_MINUTE=120`** (`services/api-gateway/api_gateway/main.py:350`) against Mission Control polling (`429`); (3) audit base `FROM` digests inside `deploy/sandbox-images/kotlin/Dockerfile` & `deploy/sandbox-images/zig/Dockerfile` (`rqca_agent.py:261,280` uses local `thefactory/sandbox-*-*:1` tags, not `euantorano/zig:master`). | `tests/services/live_stack_auth.py:78,89-93`; `services/api-gateway/api_gateway/main.py:350`; `services/orchestrator/orchestrator/rqca_agent.py:198,261,280,303`; `deploy/sandbox-images/{kotlin,zig}/Dockerfile` | **`Fix Now (v3.1.x)`** — Items (1)–(2) block honest `00.4` baseline captures; item (3) hardens current untrusted code execution until Phase `06.1` signed packs replace images. |

### `Fix Now` Verification Commands (`GAP-10`)

Every `Fix Now (v3.1.x)` item above requires passing the executable command below **plus** awareness of existing test assertions:

| ID | Verification Command / Test Target | Known Test Impact / Required Test Extension |
|---|---|---|
| **`00.5a-5`** | `npx vitest run electron/runtime-provider.test.ts app/api/local/git-bridge/host-git-bridge.test.ts` (from `apps/mission-control`) | **Test breakage warning:** `apps/mission-control/electron/runtime-provider.test.ts:84` asserts Windows `SANDBOX_WORKSPACE_HOST_ROOT` *is* forwarded — strip **only** POSIX `/...` roots on `win32` and add a POSIX-leak rejection case |
| **`00.5a-10`** | `npx tsc -p electron/tsconfig.json --noEmit` + `npx vitest run electron/runtime-provider.test.ts` | Align stale mock keys & `electron-bridge.ts` types; include `*.test.ts` in type-check |
| **`00.5a-13`** | `npx vitest run electron/ipc-handlers.test.ts` | Extend `apps/mission-control/electron/ipc-handlers.test.ts:270-310` with `allowedOrigin == null/""`, absent `senderFrame`, and wrong-port loopback rejection cases |
| **`00.5a-14`** | `pytest tests/services/test_installer_overlay.py` + custom-`/D=` NSIS check | Assert HKLM ARP key persists when installed to a custom directory (e.g., `D:\theFactory`) |
| **`00.5b-1..3`** | Targeted `pytest` covering `sandbox_runner_compose`, `rqca_sandbox_commands`, and `nightshift_jobs` | Verify `_effective_runtime` propagation, `pids_limit=256`/zero-swap/`exec`/`seccomp`/`epic_internal`, and pinned Night Shift digests |
| **`00.5c-1`** | Redis config assertion verifying `maxmemory < mem_limit` (`768mb < 1g`) | Fail CI if `deploy/redis/redis.conf` `maxmemory` exceeds `company-lite` container cap |
| **`00.5d-1..4`** | `ci.yml` security scan / `LIVE_STACK_REQUIRED=1` baseline run / `Dockerfile` `FROM` digest audit | Confirm `00.5d-1` waiver expiry ≤ 30d; confirm `00.5d-4` rate-limit polling does not trigger `429` |

### 00.5e — `v3.1.1` Pillar 1–7 (`V018`–`V021`) Sanity Gate (`GAP-11`)

Before running `00.4` baseline capture, verify that the 7 `v3.1.1` pillars (`V018`–`V021`: `local_git_bindings`, `sprint_dispatcher`/`merge_queue`, `epic_orchestrator`, `cto_review_repair`, `deepwiki_atlas`, `nightshift_scheduler`, `repo_rules_ingestor`) contain no blocking Windows-host vs Linux-container path or locking regressions:

- [x] Run `pytest tests/services/test_p3_nightshift_git_remediation.py tests/services/test_pillar7_nightshift_and_company_lite.py` and Pillar 1–6 unit suites. *(Completed 2027-01-01: `9` files, **`92 passed`, `0 failed`, exit `0`** offline with loopback envs; see [v311_baseline_2027-01-01.md](evidence/v311_baseline_2027-01-01.md).)*
- [x] Run a clean migration dry-run covering **`V001`–`V021`** against a disposable PostgreSQL instance (flagging any `NOT VALID` FK warnings on legacy orphans). *(PASS 2027-01-01 on disposable `postgres:16` / PostgreSQL `16.16`: Pass 1 **`499.14 ms`**, Pass 2 idempotent **`19.12 ms`**, `39` tables, `6` non-internal triggers, `0` `NOT VALID` constraints, all 3 audit tables [`agent_action_events`, `mission_audit_reports`, `llm_usage_events`] rejected `UPDATE`/`DELETE`/`TRUNCATE` with SQLSTATE `42501`, container removed, live stack untouched; static check also PASS — `21` files `V001`–`V021`, `60,634` bytes, `0` `-- notx`, `0` executable non-tx DDL.)*
- [x] Record any host/guest path-coupling defects found in Pillars 1–7 for Phase `03.2` (`GAP-22`) / Phase `05` (`GAP-27`) carry-forward. *(Completed 2027-01-01: baseline evidence and verified Win 11 Home `10.0.26300` host virtualization discovery context recorded in [phase-00-exit.json](evidence/phase-00-exit.json) for Phase 01 formal probes.)*

---

## Phase 01 — Windows Isolation & Installation Feasibility

**Entry criteria:** Phase 00 baseline recorded (`00.4`), Gate D0 (`AD-1`, `AD-2`, `AD-3`) decisions logged, and clean Windows 11 test machines provisioned (Pro/Enterprise + Home x64).  
**Provisional effort:** 4–8 focused engineering days.  
**Swarm Groups:** `D` (`01.1` Desktop) → `E` (`01.2` Isolation + `01.3` Desktop) → `F` (`01.4` Verification).

The current [embedded provider](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/runtime-embedded-wsl2.ts#L179-L240) (`apps/mission-control/electron/runtime-embedded-wsl2.ts:179-241`) imports Linux via `wsl.exe --import` (`L204-L212`) and starts a Docker daemon (`L234-L237`). Its [command builder](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/factory-stack.ts#L60-L79) (`L60-L81`) invokes `/usr/bin/docker` through WSL. **Skip further investment in that route for v4.**

### Work Orders

- [ ] **01.1  Build a clean-machine matrix.** *(Partial 2027-01-01 — **Win 11 Home x64 `10.0.26300` measured** in [phase01_windows_feasibility_2027-01-01.md](evidence/phase01_windows_feasibility_2027-01-01.md): WHPX **`available`** unprivileged (`Features=0x2ff`, `ExtendedVmExits=0x7fff`, `intel`, create/delete `0x00000000`), HCS **`access_denied`** (`0x8037011b`), WMI v2 **`excluded_on_edition`** (`0x80131500`); VBS+HVCI ON, Defender RTP ON, SAC OFF; discoveries: **`PF_VIRT_FIRMWARE_ENABLED=false` masked by VBS** (`WHvGetCapability(HypervisorPresent)=1` authoritative) and **`HypervisorPlatform=disabled` + `VirtualMachinePlatform=enabled`** yet `WinHvPlatform.dll` ran unprivileged; Win 11 Pro, Enterprise, SAC ON, and 16 GB host remain `untested`; ARM64 `out_of_scope_rejected`.)* Test Windows 11 Pro and Enterprise x64 with Hyper-V enabled, available but disabled, and blocked by policy or hardware. Include Windows 11 Home testing **Windows Hypervisor Platform (`WHPX` / `WinHvPlatform.dll` + `HypervisorPlatform` + `VirtualMachinePlatform`)** availability before marking Home unsupported or falling back to emulation. Record edition, firmware virtualization, memory, disk, OS build and administrator requirements.
  - **Audit enrichment (`#5`, `AUD-01`, `AUD-02`, `AUD-31`, `GAP-16`):** Probe **both** **`HypervisorPlatform`** (required for `WinHvPlatform.dll` / WHPX) **and** **`VirtualMachinePlatform`**, plus **`bcdedit` `hypervisorlaunchtype`**. **Elevation split (`GAP-16`):** `bcdedit` returns `"Access is denied"` for non-admin tokens — run **unprivileged probing** via `WHvGetCapability` + `IsProcessorFeaturePresent(PF_VIRT_FIRMWARE_ENABLED)` + OS optional-feature state only; run `bcdedit` and feature enablement **strictly inside the consented elevated step**. Log **`WHvGetCapability`** return codes verbatim on Win 11 Home. Evaluate a **3-way backend matrix**: **Hyper-V WMI v2** (Pro/Ent) vs **WHPX microVM** (Home + Pro/Ent) vs **HCS (`computecore.dll` / `HcsCreateComputeSystem` + Linux Utility VM)**. Verify 1-reboot enablement and zero conflict with existing virtualization apps (WSL/Docker/VirtualBox). Test **VBS/HVCI ON** (22H2+/24H2+ Secured-core PCs), **Credential Guard ON** (Enterprise), and **Smart App Control (SAC) ON** (fresh Win 11 24H2). Explicitly reject **Windows 11 ARM64** (Copilot+ PCs) pre-download:

| OS Edition / Arch | Firmware Virt / Baseline | Feature State | Backend Evaluated (WMI v2 vs WHPX vs HCS) | Expected Outcome |
|---|---|---|---|---|
| Win 11 Home x64 | Enabled | `HypervisorPlatform` + `VirtualMachinePlatform` off → consented on; `bcdedit` logged | **WHPX microVM** (`WHvGetCapability` verbatim) vs **HCS (`computecore.dll`)** SKU check | Supported after 1 reboot (no Hyper-V Manager required) |
| Win 11 Home x64 | Enabled | `HypervisorPlatform` + `VirtualMachinePlatform` already on | **WHPX microVM** vs **HCS (`computecore.dll`)** SKU check | Supported immediately, zero reboot |
| Win 11 Home x64 | Disabled / Policy-blocked | Unavailable | Software emulation check / ineligible gate | Explain clearly before large download; **never** run untrusted code on host |
| Win 11 Pro / Ent x64 | Enabled | `HypervisorPlatform` / `VirtualMachinePlatform` / `Hyper-V` off → on | **WHPX microVM** vs **HCS (`computecore.dll`)** vs Hyper-V WMI v2 | Compare startup latency, RAM overhead, binary signing/CVE burden, and UAC footprint side by side |
| Win 11 22H2+/24H2+ x64 | **VBS / HVCI ON** (Secured-core PC) | Hypervisor-protected code integrity active | Selected backend (WHPX / HCS / WMI v2) | Confirm nested-virt/hypervisor coexistence and zero driver/VMM block |
| Win 11 Enterprise x64 | **Credential Guard ON** | VBS-isolated LSA secrets active | Selected backend (WHPX / HCS / WMI v2) | Confirm zero conflict with DPAPI/broker auth and normal-user launch |
| Win 11 24H2 x64 (fresh) | **Smart App Control (SAC) ON** | Enforcing reputation/signature checks | All shipped EXEs/DLLs, Python wheels, `.node` addons, Rust helpers, VMM | Pass without SAC block once signed (`AUD-05`/`AUD-11`); unsigned dev builds explicitly flagged |
| Win 11 Pro / Ent x64 | Policy-blocked | Blocked by MDM/GPO | Ineligible gate | Graceful refusal before download; read-only existing project access preserved |
| **Win 11 ARM64 (Copilot+ PCs)** | Out of scope (`package.json:70` targets `x64` only) | N/A — Prism does not emulate x64 hypervisor guests | **None — rejected pre-download (`AUD-31`)** | Fail cleanly before download with `"Windows 11 x64 required"` disclosure |
| **Pending Reboot (`GAP-16`)** | Any tier with `CBS\RebootPending` / `WindowsUpdate\RebootRequired` | Staged Windows update or feature toggle awaiting reboot | Unprivileged preflight check | Block feature enablement & show `"Restart Windows before enabling virtualization"` notice |
| **BitLocker / Intune Managed Laptop (`GAP-16`)** | BitLocker ON + PCR 7/TPM sensitive | Toggling virtualization features can trigger recovery prompt | Pre-UAC disclosure before elevated `bcdedit`/DISM step | Display explicit BitLocker recovery-key disclosure & ask user confirmation before toggling features |

- [ ] **01.2  Demonstrate a complete vertical slice.** *(Partial 2027-01-01 — **Tier 1 native WHPX hardware execution PASS** unprivileged (`uac_prompts=0`, `downloads_bytes=0`, zero Docker/WSL): `OK`+`HLT` `5.102 ms`, `ERR`+`AX=0xDEAD`+`UD2` (`exception_type=6`, `1.059 ms`, `host_impact="none"`), `JMP $` cancel **`0.101 ms`** (`0x00000000`), all clean teardowns; **Tier 2 Linux `glibc` dual-guest `blocked_portable_vmm_not_staged`** [contract validated, zero fake substitutes]; see [phase01_windows_feasibility_2027-01-01.md](evidence/phase01_windows_feasibility_2027-01-01.md).)* Launch a signed test service guest and a separate disposable job guest. Run one passing and one deliberately failing Python fixture without a model call. Collect results, cancel a long job, tear down and restart. Confirm no host toolchain, Docker CLI, WSL distribution or container engine is required.
  - **Audit enrichment (`#6`, `GAP-12`, `GAP-13`, `GAP-14`, `GAP-15`):** Confirm the disposable Job VM can enforce the Phase 04 parity floor even in the prototype: zero external egress, read-only input mount, writable+executable bounded `/tmp` scratch, bounded stdout/stderr channel (4 MiB/pipe cap per `services/orchestrator/orchestrator/sandbox_exec.py:98`), hard timeout termination, and full disk disposal on both pass and cancel.
    - **Guest base OS (`glibc` lock — `GAP-12`):** Lock **Debian 12 (Bookworm) Slim / Ubuntu 24.04 minimal (`glibc`)** as the mandatory Trusted Service VM and Job VM guest base OS. Prohibit Alpine/`musl` for Python/Playwright/Node/`tree-sitter` guests (prevents manylinux wheel breakage including `tree_sitter_language_pack` in `services/orchestrator/orchestrator/indexer_treesitter.py:48-67,207-225`, Chromium, and `.node` addons). Align Redis/Valkey to a `glibc` build (cross-ref Phase 09 licensing table).
    - **Host↔guest RPC control transport (`GAP-13`):** Lock and benchmark one **non-TCP** host↔guest RPC transport per candidate backend — **`AF_HYPERV`** for HCS/WMI v2, **`virtio-vsock`** (verify Windows support) or bounded host-pipe/`virtio-serial` for WHPX — supporting framing, `4 MiB` cap, cancellation signals, and zero-NIC enforcement for single-service Job VMs.
    - **Host↔guest workspace/file transfer (`GAP-14`):** Default Job VM staging to **bounded canonicalized tar-over-transport into guest `ext4`** (immutable input snapshot) or **pre-staged read-only `ext4` disk**, returning artifacts via bounded archive + `AUD-04` quarantine extraction. Do **not** require `virtio-fs`, `9p`, or WinFsp kernel drivers unless `01.4` measures an explicit blocker.

#### Guest Image & Kernel Spec (`GAP-15`)

| Dimension | Locked Prototype Spec | Rationale / Gate |
|---|---|---|
| **Base disk format** | Immutable read-only base (`squashfs` + `dm-verity`, or read-only `VHDX`) + per-job diff disk | Fast clean teardown; zero cross-job contamination; Defender-friendly immutable base |
| **Boot mode** | Direct kernel boot (`bzImage`/`vmlinux` + `initramfs`) preferred over UEFI/OVMF | Minimizes `01.4` cold-start latency & firmware surface |
| **Kernel pinning & `CONFIG_*`** | SHA-256 pinned kernel verified for `CONFIG_CGROUPS`, `CONFIG_TIME_NS`, `CONFIG_SECCOMP`, `CONFIG_VSOCK` | Required for cgroups v2, `CLONE_NEWTIME` (`AUD-17`), seccomp, and non-TCP RPC |
| **CVE cadence & GPLv2 source** | Documented CVE patch SLA + per-release GPLv2 corresponding-source tarball URL / 3-year Written Offer (`AUD-07`) | Eliminates unmaintained kernel drift & satisfies GPLv2 §3(b) |
- [x] **01.3  Test normal-user behavior.** *(Win 11 Home x64 verified 2027-01-01 — `IsUserAnAdmin=false`, `bcdedit_invoked=false`, `uac_prompts=0`, live 3-way probe + partition lifecycle + Tier 1 WHPX pass/fail/cancel/5× all passed unprivileged with zero OS modifications; BitLocker honestly reported `admin_required_unprivileged`; see [phase01_windows_feasibility_2027-01-01.md](evidence/phase01_windows_feasibility_2027-01-01.md). Pro/Ent/SAC-ON/Tier 2 Linux guest re-check remains open prior to `D0-Ratified`.)* Try first use after consented feature enablement, reboot and sign-in. Require no routine elevation. Explicitly test the privilege transition from today's per-user installer (`apps/mission-control/package.json:89-90`: `"perMachine": false`, `"allowElevation": true`) to any elevated Hyper-V broker service (cannot live safely in user-writable `%LOCALAPPDATA%`). If ineligible, explain the reason before downloading large files. Keep existing project access available where safe. Never run untrusted code on the host.
  - **Audit enrichment (`#5`):** Directly validate `AD-2`: confirm whether a WHPX user-mode VMM (`AD-2C`) launches, executes jobs, cancels, and tears down under a **standard (non-admin) Windows user token** with zero UAC prompts after one-time feature enablement. If Hyper-V WMI v2 (`AD-2B`) is chosen instead, prototype a `%ProgramFiles%`-installed broker with ACL'd named pipe — **never** register an elevated service binary under `%LOCALAPPDATA%`. Also confirm uninstall cleanup tracks every owned path (avoiding v3's orphaned `%LOCALAPPDATA%\theFactory\Engine` bug at `installer.nsh:244-263`).
- [ ] **01.4  Measure before choosing.** *(Partial 2027-01-01 — **Tier 1 bare-metal WHPX 5× benchmark PASS** with Defender RT ON: `samples_ms=[1.252, 3.332, 1.024, 1.015, 1.021]`, **`median=1.024 ms`**, `+4.0 KiB` RSS delta, `20.45 MiB` peak working set, `5/5` clean teardowns vs `v3.1.1` baseline `2,107.78 MiB` idle RSS / `21` containers; **full `company-lite` Linux Trusted Service VM + 16 GB/32 GB host RAM measurement pending Tier 2 staging**; see [phase01_windows_feasibility_2027-01-01.md](evidence/phase01_windows_feasibility_2027-01-01.md).)* Compare cold start, idle memory including VM workers, peak disk, first-job latency and cleanup against v3. Run both 16 GB and 32 GB configurations if available. Account for measured Compose `mem_limit` sums: **base 6-DB = 22.00 GB**, **`company-lite` w/ overrides = 14.75 GB (15,104 MB)** *(corrected from v2.1's `11.75 GB` double-subtraction error — see Appendix A)*, and multi-service Epic Job VM (`sandbox_runner_compose.py`) up to **3 GiB** (`6 × 512 MB`). Target `company-lite` as the 16 GB desktop default (6-DB opt-in for 32 GB+) unless measurements prove otherwise.
  - **Audit enrichment (`#8`, `#6`, `AUD-02`, `GAP-33`):** Measure actual working-set RAM (not just configured limits) across five cold launches per hardware tier (16 GB and 32 GB) with: (a) Trusted Service VM running `company-lite` (18 svcs, Redis `maxmemory` tuned below `1g`), (b) Electron Mission Control UI, (c) idle disposable Job VM vs peak **3 GiB** Epic multi-service Job VM (`MAX_COMPOSE_SERVICES=6 × 512 MB`), and (d) Windows 11 host OS + hypervisor workers. Confirm headroom prevents thrashing/OOM on 16 GB before locking default VM memory caps. **Microsoft Defender & Dev Drive (`AUD-02`):** Measure cold/warm latency and VHDX I/O contention with **Defender real-time scanning (`MsMpEng.exe`) ON**. Document optional user-consented Defender exclusions (or **Dev Drive [ReFS]** placement) **strictly for trusted data disks — never silently disabling AV or excluding untrusted Job VM outputs** — and implement bounded retry on transient **`ERROR_SHARING_VIOLATION`** locks during VHDX delete/reap. Measure sparse VHDX growth rate and `fstrim` + `Optimize-VHD` compaction timing per `GAP-33` (Phase `07.4`).

### Alternate Path & Support Decision Rule

> **Hyper-V WMI v2 vs WHPX vs HCS vs Emulation.** Hyper-V WMI v2 (`root\virtualization\v2`) excludes Windows 11 Home. **WHPX (`WinHvPlatform.dll` + `HypervisorPlatform` + `VirtualMachinePlatform`)** is the primary consumer-broadening path evaluated in `01.1` for Windows 11 Home + Pro/Enterprise, alongside **HCS (`computecore.dll` / `HcsCreateComputeSystem`)** to weigh utility-VM simplicity and VMM CVE burden. Only if hardware virtualization is unavailable/blocked should a bundled user-mode software-emulated VM be tested (expect **5×–20× slower** compilation) — and it must pass the same isolation review and signing checks. Do **not** present Pro-only success as broad consumer support.

### Exit Criteria & Rollback

- **Exit Criteria (Pass):** Completed clean-machine compatibility matrix (`01.1`) covering Home, Pro, and Enterprise; passing + deliberately failing Python vertical slice proven with cancel/teardown/restart and zero Docker/WSL/toolchain (`01.2`); standard-user no-routine-UAC flow and `AD-2` privilege boundary proven (`01.3`); quantified 16 GB vs 32 GB RAM/disk/latency report comparing v4 prototype against `v3.1.1` baseline (`01.4`). Formal Go / Revise / Narrow-Pilot decision signed by owner before starting Phase 02.
- **Rollback / Recovery:** Prototype stays isolated under `experiments/windows-runtime` with zero changes to customer defaults. Remove only test guests/VHDs tagged with the prototype installation ID. **Never** disable `VirtualMachinePlatform` or Hyper-V if another application already relies on it.

**Code anchors & references:** `apps/mission-control/electron/runtime-embedded-wsl2.ts:179-241` · `apps/mission-control/electron/factory-stack.ts:60-81` · `apps/mission-control/package.json:89-90` · `apps/mission-control/build/installer.nsh:244-263` · `apps/mission-control/electron/backend-health.ts:59-60` · `deploy/docker-compose.yaml` · `deploy/docker-compose.company-lite.yaml:15-36` · `services/orchestrator/orchestrator/sandbox_exec.py:98` · `services/orchestrator/orchestrator/sandbox_runner_compose.py` · [Hyper-V requirements](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/get-started/install-hyper-v) · [Hyper-V WMI v2](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/refactor-wmi-v1-to-wmi-v2).

---

## Phase 02 — Rust Runtime Control & Authenticated Local IPC

**Entry** • Supported isolation backend chosen (Phase 01 gate).   **Effort** • 6–12 focused engineering days.

The current `RuntimeProvider` (`apps/mission-control/electron/runtime-provider.ts:59-77`) requires `runDocker` and `resolveHostMounts`. Backend startup (`apps/mission-control/electron/backend-health.ts:267-382`) performs image inspection, pulls, tagging, and Compose startup. v4.0 replaces the control plane with a small, typed Rust workspace behind a versioned local IPC contract while keeping Mission Control's UI, operator session, preview auth, and Python service decisions intact.

### Work orders

- [x] **02.1  Define a private versioned contract.** Specify probe, install, start, status, stop, repair, remove and cancel. Include an installation ID, request ID, deadline and protocol version. Return structured progress, retryability and safe diagnostics. Reject unsupported versions before changing state. *(Completed 2027-01-01: `contracts/runtime/v1/runtime-ipc.schema.json`, `scripts/gen_runtime_contract.py --check`, `apps/mission-control/app/lib/types/runtime.gen.ts`, 6/6 pytest, CI drift check in `ci.yml`; see [phase02_rust_runtime_2027-01-01.md](evidence/phase02_rust_runtime_2027-01-01.md).)*
- [x] **02.2  Build a small Rust workspace.** Proposed crates are runtime-core for the state machine, runtime-windows for OS operations, supervisor for the user process and broker for the narrowly privileged helper. Keep OS handles and path conventions behind the Windows adapter. Avoid adding C# or C++ in this first pass. *(Completed 2027-01-01: `runtime/` workspace on Rust `1.101.0`, zero C#/C++, 38/38 tests, `fmt`/`clippy::pedantic`/`deny`/`audit` 0 vulns, `rust-runtime` CI job on `windows-latest`.)*
- [x] **02.3  Convert in stages.** Start with a read-only probe and compare results against recorded TypeScript events. Then move ownership locks, process start and stop, retry limits, health monitoring and repair. Give exactly one implementation authority to mutate state. Never replay live spending or network calls during comparisons. *(Shadow-mode parity verified live 2027-01-01 on Win 11 Home x64 via `runtime-supervisor-client.ts` behind `THEFACTORY_USE_RUST_SUPERVISOR=1` default OFF; 134/134 Vitest files / 833 tests; `hcs_status` DLL-load & `os_caption` edition string refinements noted for Phase 03/04; full cutover from Docker Compose happens in Phase 03/08A.)*
- [x] **02.4  Lock down local communication.** Bind the client to a user-restricted named pipe or equivalent authenticated IPC. Validate caller identity, operation, ownership and payload size. Permit only fixed broker actions on approved resources. Redact credentials. Keep app code, writable data and privileged binaries in separate locations. *(Completed 2027-01-01: SDDL user-SID named pipe, `FILE_FLAG_FIRST_PIPE_INSTANCE`, `PIPE_REJECT_REMOTE_CLIENTS`, OS exclusive lock, DPAPI, `diagnostics.ts` redaction, `output-folders.ts` POSIX guard, `AUD-19` invariants, live TS-to-Rust RPC E2E incl. detached daemon & dynamic port fallback `8103-8105` verified; multi-user broker UAC/signing deferred to Microsoft Partnership Make-Ready List.)*

#### Detached `supervisor` Daemon Lifecycle & Dynamic Port Allocation (`GAP-17`, `GAP-18`)

- **Detached per-user `supervisor` lifecycle (`GAP-17` | `apps/mission-control/electron/tray.ts:71`, `apps/mission-control/electron/main.ts:302-313`):** Run `supervisor` as a **detached per-user daemon** (started on demand by Electron or opt-in HKCU Run `"Start with Windows"`, independent of Electron's lifetime — **not** a child killed on `before-quit`). When the user chooses **`"Quit (factory keeps running)"`** (`tray.ts:71`), Electron detaches and drops UI handles without terminating in-flight missions or Night Shift jobs; on relaunch, Electron reconnects over the user-SID named pipe and re-subscribes to live events. Explicit **`"Quit and stop factory"`** sends supervisor `stop` (`≤ 30s` drain). Add bounded crash-restart backoff (**max 3 restarts / 5 min**, then degraded alert) and orphan UI-handle cleanup.
- **Windows port-collision detection & dynamic binding (`GAP-18` | `apps/mission-control/electron/preview-auth.ts:16,55-74`, `apps/mission-control/electron/factory-stack.ts:407,428`):** Bind **all** host-facing listeners strictly to **`127.0.0.1`**: prefer stable defaults (`8100` api-gateway, `8101` orchestrator, `8102` protocol-bus, `47631` embedded UI), probe each via `TcpListener::bind` while checking foreign PIDs and Hyper-V excluded port ranges (`netsh int ipv4 show excludedportrange tcp`), persist resolved assignments atomically in user-ACL'd **`runtime-endpoints.json` `(proposed)`**, propagate resolved URLs to Electron's `activeAppUrl`/origin guard and `embeddedServerEnv` on every start, and allocate **ephemeral port `0`** per Live Preview session (`GAP-26`).

### Proposed Rust Workspace & Versioned Contract

> Paths marked `(proposed)` do not exist in the current checkout and represent target v4.0 layout.

| Component | Path `(proposed)` | Responsibility | Trust / Privilege Boundary |
|---|---|---|---|
| Private IPC schema | `contracts/runtime/` `(proposed)` | Versioned **JSON Schema Draft 2020-12** single source of truth for `probe`, `install`, `start`, `status`, `stop`, `repair`, `remove`, `cancel` with `installation_id`, `request_id`, `deadline`, `protocol_major.protocol_minor`, structured progress, `retryable` flag, and redacted diagnostics (`AUD-29`) | Shared contract generating Rust codecs + `apps/mission-control/app/lib/types/runtime.gen.ts` `(proposed)`; CI drift check fails PRs on divergence; unknown versions fail closed before mutation |
| Workspace root & toolchain | `runtime/Cargo.toml`, `runtime/Cargo.lock`, `runtime/rust-toolchain.toml` `(proposed)` | Pinned Rust toolchain (`targets = ["x86_64-pc-windows-msvc"]`, `rustfmt`, `clippy`), `--locked` builds, `clippy::all` + `clippy::pedantic` + `-D warnings`, `cargo-deny`/`cargo-audit`/`cargo-vet`, deterministic MSVC flags (`lto="thin"`, `codegen-units=1`, `CARGO_INCREMENTAL=0`, `--remap-path-prefix`, pinned MSVC SDK/CRT) (`AUD-26`) | Build-time only; full Rust CI matrix runs on `windows-latest` & merges SPDX/CycloneDX SBOM into `ci.yml:568-601` |
| State machine | `runtime/crates/runtime-core/` `(proposed)` | OS-agnostic lifecycle state machine, single-owner lock invariants, bounded retry policy, protocol negotiation, event diffing for parity replay (`#![forbid(unsafe_code)]`) | Unprivileged library crate (`AUD-27`) |
| Windows adapter | `runtime/crates/runtime-windows/` `(proposed)` | Named pipe server/client (`FILE_FLAG_FIRST_PIPE_INSTANCE \| FILE_FLAG_OVERLAPPED`, `PIPE_REJECT_REMOTE_CLIENTS`, SDDL), **current-user DPAPI** + app-specific entropy (never `CRYPTPROTECT_LOCAL_MACHINE`, fail-closed — `AUD-33`), Windows path normalization, Hyper-V WMI v2 / WHPX / HCS operations | OS-specific adapter; `unsafe` confined to audited modules (`#![deny(unsafe_op_in_unsafe_fn)]`, mandatory `// SAFETY:` comments, reviewer sign-off — `AUD-27`) |
| User supervisor | `runtime/crates/supervisor/` `(proposed)` | Per-user daemon owning health polling, ownership lock, startup/shutdown ordering, crash recovery, and Secret+PII-scrubbed diagnostics (`#![forbid(unsafe_code)]`) | Signed-in user (no routine elevation); zero secrets in `argv`, `zeroize` sensitive buffers (`AUD-20`) |
| Privileged helper | `runtime/crates/broker/` `(proposed)` | Fixed-verb elevated helper (`AD-2B` only) operating solely on app-owned VM templates identified by installation ID; **never** accepts shell text or arbitrary disk paths | Elevated Windows Service with **`SERVICE_SID_TYPE_RESTRICTED`**, least-privilege account (not `LocalSystem` unless proven required), stripped `SeImpersonatePrivilege`, **zero client-token impersonation**, `SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32)`, admin-owned `%ProgramFiles%` ACLs (`AUD-03`) |

#### Contract-First IPC Schema, Panic-Free & `unsafe` Policies (`AUD-27`, `AUD-29`)

- **Single-source IPC schema (`AUD-29`):** Author canonical DTOs in `contracts/runtime/` `(proposed)` (or `runtime-core` via `schemars`) exporting **JSON Schema Draft 2020-12**; generate TypeScript types (`apps/mission-control/app/lib/types/runtime.gen.ts` `(proposed)`, via `json-schema-to-typescript` or `ts-rs`) and Rust codecs from one source. Enforce blocking CI drift check: `git diff --exit-code -- contracts/runtime/ apps/mission-control/app/lib/types/runtime.gen.ts`. Enforce SemVer `protocol_major.protocol_minor` negotiation (additive optional fields only in minor; `supported_versions: [N, N-1]` during upgrades), **`1 MiB` max frame size**, `deny_unknown_fields` on mutating requests, and `proptest`/`cargo-fuzz` deserialization tests.
- **Panic-free IPC & `unsafe` discipline (`AUD-27`):** Set in `[workspace.lints]`: `unwrap_used = "deny"`, `expect_used = "deny"`, `panic = "deny"`, `indexing_slicing = "warn"` on all production paths (`#[cfg(test)]` exempt). IPC handlers return typed error codes without aborting. Apply **`#![forbid(unsafe_code)]`** in `runtime-core` and `supervisor`; restrict `unsafe` to audited modules in `runtime-windows` and `broker` (`#![deny(unsafe_op_in_unsafe_fn)]`) with mandatory `// SAFETY:` invariants, bounds tests, and security-reviewer sign-off.

#### Named Pipe Anti-LPE & Elevated Broker Controls (`AUD-03`, `AUD-33`)

- **Named pipe creation:** Mandate `FILE_FLAG_FIRST_PIPE_INSTANCE | FILE_FLAG_OVERLAPPED`, `PIPE_REJECT_REMOTE_CLIENTS`, and explicit SDDL **`D:P(A;;GA;;;SY)(A;;GRGW;;;<owner-user-SID>)`** (forbid `Everyone`, `Users`, `Authenticated Users`).
- **Caller verification:** Verify every connecting client via **`GetNamedPipeClientProcessId`** + image path/signature validation + **`TOKEN_USER` SID equality** (reject cross-SID IPC).
- **Elevated `broker` hardening (`AD-2B`):** Run under `SERVICE_SID_TYPE_RESTRICTED`, least-privilege service account (not `LocalSystem` unless proven required), stripped `SeImpersonatePrivilege`, zero client-token impersonation for filesystem/exec ops, `SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32)`, and admin-owned `%ProgramFiles%` ACLs with zero writable config/plugin directories.
- **DPAPI scoping (`AUD-33`):** Use **current-user DPAPI** with app-specific entropy (never `CRYPTPROTECT_LOCAL_MACHINE` for user secrets). Fail closed (block persistent key storage with clear warning rather than plaintext `envKey` fallback as in `apps/mission-control/electron/security.ts:154-171`).

#### Language Ownership & C#/C++ Boundary Table (`AUD-39`)

| Language | Owned Responsibilities | Explicitly Forbidden |
|---|---|---|
| **Rust** | OS operations, daemon (`supervisor`), VM lifecycle, named-pipe IPC, ownership locks, health polling, elevated `broker` | Business/mission/SOW logic, LLM prompt orchestration, UI rendering |
| **Python** | Single owner of mission orchestration, SOW, spend ledger, domain rules, compliance/DSAR, DR drills | Direct Windows Service/hypervisor registry/Win32 handle manipulation |
| **TypeScript** | Mission Control UI, operator session/CSRF, preload bridge, typed IPC client (`runtime.gen.ts` `(proposed)`) | Direct VM lifecycle calls, arbitrary host filesystem mutations, duplicated policy rules |
| **NSIS / PowerShell** | Thin packaging, prerequisite/edition/feature probe, reboot-resume hook, calling signed Rust CLI verbs | Domain logic, long-running background daemons, custom network/crypto protocols |
| **C# / C++** | **`None in v4.0`** | Any ad-hoc WMI/COM helper unless a formal ADR proves Rust `windows` crate / WHPX bindings are blocked in Phase 01 |

#### Secrets, Env Hygiene & Unified Secret+PII Scrubbing (`AUD-20`)

- Ban secrets, tokens, and keys in CLI `argv`, URLs, or world-readable files — deliver via private memory, inherited anonymous pipes, or `0600`/SID-ACL'd unlinked temp files (**`zeroize`** sensitive buffers in Rust).
- Strip child/guest environments to an explicit allowlist; disable guest core dumps (`RLIMIT_CORE=0`).
- Enforce a **shared Secret + PII redaction pipeline** (extending `shared_runtime/pii_guard.py` + Rust/TS equivalents) across Rust panic hooks, WER minidumps, `apps/mission-control/electron/diagnostics.ts:99-103,118-120` (fixing raw `err.message`, 40-line `err.stack`, unsanitized `...details`, and key-only `sanitizedEnvNames()`), and support bundles (`application.log`, `security.log`, `audit.log`) — scrubbing tokens, emails, non-essential IPs, `%USERPROFILE%`, usernames, SIDs, repo paths, and query strings. Cap diagnostic/support bundles at **`50 MiB / 14 days`** with user preview before export.

### Electron & UI Files to Replace or Refactor

| File | Current Role / Coupling | v4.0 Action |
|---|---|---|
| `apps/mission-control/electron/runtime-provider.ts` | `RuntimeProvider` interface (`L59-L77`, requires `runDocker` + `resolveHostMounts`); `acquireRuntimeLock` (`L130-L183`) | Replace with typed client interface backed by `contracts/runtime/` `(proposed)` IPC; delete TOCTOU file lock |
| `apps/mission-control/electron/runtime-external-docker.ts` | `ExternalDockerDesktopRuntime` (148 lines), `defaultProcessExec`, legacy output copy *(uncited in prior draft)* | Retire in Phase 08A once Rust supervisor parity passes |
| `apps/mission-control/electron/runtime-embedded-wsl2.ts` | Imports Linux via `wsl.exe --import` (`L204-L212`) and starts Docker (`L234-L237`) | Retire; do not invest further in embedded WSL2/Moby |
| `apps/mission-control/electron/backend-health.ts` | `resolveActiveRuntimeProvider` (`L51-L73`), `runDocker` (`L76-L83`), `ensureDockerReady` (`L149-L216`), `ensureImages` (`L267-L343`), `startFactoryStack` (`L345-L382`), `stopFactory` (`L424-L426`), `pollHealth` (`L433-L448`) | Replace Docker/Compose orchestration calls with typed supervisor RPCs; preserve readiness semantics |
| `apps/mission-control/electron/factory-stack.ts` | Backend/profile types & `wslDockerInvocation` (`L14-L81`), `SERVICE_IMAGES`/`SANDBOX_IMAGES` (`L100-L125`), `composeBase`/`stackCommands`/`STARTUP_STEPS` (`L240-L447`, `"Check Docker Desktop"` at `L318`), `embeddedServerEnv` (`L422-L426`) | Replace with manifest-driven runtime descriptors and OS-appropriate host env vars |
| `apps/mission-control/electron/ipc-handlers.ts` | `runtime:get-config` / `runtime:set-config` (`L14-L17`, `L241-L279`), `registerIpcHandlers` (`L105-L110`) *(uncited in prior draft)* | Route runtime config/lifecycle IPC through typed Rust client with strict sender checks |
| `apps/mission-control/electron/preload.ts` + `apps/mission-control/app/lib/electron-bridge.ts` | **Type gap:** `preload.ts:71-79` exposes `getRuntimeConfig`/`setRuntimeConfig` as hardcoded strings **missing** from `electron-bridge.ts` (`IPC_CHANNELS` & `Window["electronAPI"]`), forcing an unsafe cast in `RuntimeEnginePanel.tsx:36` | Add typed channel constants and `Window["electronAPI"]` signatures matching `contracts/runtime/` `(proposed)` |
| `apps/mission-control/electron/diagnostics.ts` | `classifyRuntimeFailure`, `runtime_backend`, `topology_profile` (`L9-L10`, `L32-L42`, `L48-L75`) *(uncited in prior draft)* | Map Rust structured error codes and retryability flags; remove Docker/WSL classifications |
| `apps/mission-control/electron/main.ts` | Calls `resolveActiveRuntimeProvider()` + `acquireRuntimeLock(...)` (`L208-L215`) | Delegate ownership lock to supervisor; **block startup on conflict** rather than logging and continuing |
| `apps/mission-control/electron/maintenance.ts` | `dockerRunner` (`L62-L73`), `runMaintenance` (`L89-L138`), `wslDockerRunner` (`L140-L152`) | Delegate maintenance/reset/teardown to supervisor & broker fixed verbs |
| `apps/mission-control/electron/setup-wizard.html`, `env-generator.ts`, `tls-certs.ts` | `setup-wizard.html:122` (`company-lite`), `env-generator.ts:97-130` & `tls-certs.ts:5-10,267-271` (compose/TLS comments) | Update wording and remove compose-specific paths |
| `apps/mission-control/electron/runtime-provider.test.ts` & `tsconfig.json` | 8th test (`L196-L237`) passes stale keys (`allowedOrigin`, `getStartingWindow`, `onStartingAction`) to `registerIpcHandlers` (`L201-L206`), hidden by `electron/tsconfig.json:28` (`"exclude": ["*.test.ts"]`) | Fix stale test keys immediately and type-check test files in CI; update `vitest.config.mts:47` coverage list when retiring legacy files |
| `apps/mission-control/app/api/local/git-bridge/_lib/host-git-bridge.ts` | **Path note:** NOT under `electron/`. Reads `SANDBOX_WORKSPACE_HOST_ROOT` (`L66-L72`); denylists `~/.docker` (`L171`) | Stop passing Linux guest paths into Windows `path.resolve`; keep credential/config denylist |
| `apps/mission-control/app/api/local/open-vscode/route.ts`, `apps/mission-control/app/api/local/open-output-folder/route.ts`, `apps/mission-control/app/api/local/_lib/output-folders.ts` (`GAP-19`) | Assume mission output resides directly on Windows `MISSION_OUTPUT_ROOT` and spawn host `Code.exe` / Explorer directly | Route output sync/export through the supervisor bridge (`GAP-22`) into a user-chosen/staging host directory before launching `Code.exe` or Explorer; **never** pass Trusted VM paths to Windows `spawn` |
| `apps/mission-control/app/(shell)/settings/components/RuntimeEnginePanel.tsx` (+ `.test.tsx`) | Hardcodes `external-docker`/`embedded-wsl2`/`company-lite`; unsafe cast at `L36` *(uncited in prior draft)* | Refactor to display active v4 backend, topology tier (`company-lite` vs `full-6db`), health, and typed errors |
| `apps/mission-control/app/(shell)/settings/page.tsx`, `databases/page.tsx`, `app/lib/i18n-slices/nightshift-runtime.ts`, `app/lib/api/http.ts` | Docker Desktop / WSL2 / Moby / Compose UI copy (`settings/page.tsx:503-509`, `databases/page.tsx:240,253,324`, `nightshift-runtime.ts:28-43` + `es`/`fr`/`ar` catalogs, `http.ts:63,359,408`) | Replace with neutral local runtime wording across all locales |

*Related tests and clean modules:* `apps/mission-control/electron/runtime-embedded-wsl2.test.ts`, `backend-health.test.ts`, `factory-stack.test.ts`, `installer-nsh.test.ts`, `window-lifecycle.test.ts:258-304`, and `apps/mission-control/app/lib/server/operator-session.ts:257`, `request-origin-guard.ts:5` (comments). `apps/mission-control/electron/security.ts` is already clean (zero Docker/WSL/Compose refs).

### Known v3 Parity Bugs NOT to Carry Forward

From the Phase 02 audit (`#5`), every item below must have a negative regression test in the Rust supervisor/broker suite:

1. **TOCTOU runtime lock & ignored conflict:** `runtime-provider.ts:133-182` does `existsSync` → `writeFileSync`, allows same-backend overwrite, and unconditionally deletes the lock on `release()`; `main.ts:209-214` only logs conflict without blocking startup. (`mode: 0o600` is also advisory only on NTFS.) Use an OS-enforced mutex / exclusive handle owned by `supervisor`.
2. **Skipped SHA-256 verification in prod:** `backend-health.ts:60-67` omits `rootfsExpectedSha256` when constructing `EmbeddedWsl2MobyRuntime` (and `package.json:42-58` does not bundle `engine/rootfs.tar.gz`). Always verify signed manifests/digests before boot.
3. **Case-sensitive distro check & pre-ownership root `cat`:** `runtime-embedded-wsl2.ts:150-162` uses case-sensitive `includes()` and executes `wsl --user root /bin/cat` before validating ownership. Validate installation ID through an authenticated descriptor before touching guest state.
4. **Broken `tee` + `/bin/sh -c` fallback:** `runtime-embedded-wsl2.ts:217-231` runs `tee` with `stdio: "ignore"` (`runtime-external-docker.ts:28`), truncating `/etc/thefactory-engine-id`, then falls back to `/bin/sh -c` via `env`. Use direct structured file writes with exit-code checks.
5. **Ignored exit codes & `root:root` `0600` TLS keys:** `runtime-embedded-wsl2.ts:266-299` discards every `runWslRoot` result and `chmod 0600`s `redis.key`/`server.key` owned by `root:root`. Check every provisioning exit status and assign exact service UID/GID ownership.
6. **Raw Windows paths passed to Linux `wsl.exe` on stop/uninstall:** `backend-health.ts:424-426` (`stopFactory`) and `maintenance.ts:120-125,140-152` pass raw Windows `deployDir`/`envPath` without path translation or ownership marker verification. Never pass host filesystem paths into guest commands.
7. **Cross-OS path leak into `host-git-bridge.ts`:** `factory-stack.ts:422-426` leaks Linux `SANDBOX_WORKSPACE_HOST_ROOT` (`/var/lib/thefactory/...`) into Windows Next.js `apps/mission-control/app/api/local/git-bridge/_lib/host-git-bridge.ts:66-72` (`path.resolve`). Keep host and guest path namespaces strictly separate.
8. **Non-recoverable retry loop & flattened error states:** `backend-health.ts:149-176` retries `provision()` even on `virtualization-disabled`, `policy-denied`, and `distro-ownership-mismatch`; `dockerState()` (`L85-L90`) flattens those into `"not-running"`. Emit typed `retryable: false` diagnostics and stop immediately.
9. **Double `resolveHostMounts` discarding `envOverrides`:** `startFactoryStack()` (`backend-health.ts:345-355`) re-runs `mkdir`/`chown` with `tlsMounts: {}` and drops returned `envOverrides`. Perform mount/config resolution once per start transition.
10. **Untested IPC type drift:** `preload.ts:71-79` vs `app/lib/electron-bridge.ts`, plus `runtime-provider.test.ts:201-206` stale keys masked by `electron/tsconfig.json:28`. Enforce single-source-of-truth contract types and compile all test files in CI.
11. **Missing code-signing cert config:** `apps/mission-control/package.json:68-71` (`signtoolOptions`) specifies only `publisherName` without signing certificate configuration (addressed with Phase 07 packaging).

### Acceptance Tests & Recovery

- **Pass:** Simulate stale lock, double launch, wrong user, wrong VM ID, unsupported protocol version, interrupted upgrade, and crash during startup. Confirm at most one owner, zero cross-user effects, bounded retries, and actionable status. Run `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings` (with `clippy::pedantic`), `cargo build --locked`, `cargo-deny`, `cargo-audit`, `cargo-vet` (for `broker`/crypto/IPC crates), `proptest`/`cargo-fuzz` IPC tests, cross-toolchain lockfile verification (`pip install --require-hashes`, `npm ci`, `AUD-34`), and unit tests on **`windows-latest`** in CI (`AUD-26`).
- **Electron `BrowserWindow` hardening invariant (`AUD-19`):** Automated test verifies `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`, `webSecurity: true`, disabled `<webview>`, strict `setWindowOpenHandler`/`will-navigate` origin checks (`apps/mission-control/electron/window-lifecycle.ts:86-88,167-169,259-261`), and fail-closed `isTrustedIpcSender` (`apps/mission-control/electron/ipc-handlers.ts:34-57`) on every `BrowserWindow`.
- **Strangler-Fig parallel-run invariants & rollback triggers (`AUD-40`):** (1) Shadow mode achieves **`0` unexplained state diffs** across 100% of fixture scenarios before promoting mutations; (2) monotonic **fencing epoch** + `installation_id` checked under lock; (3) **auto-halt/rollback** on any data loss, cross-tenant/host-write leak, unapproved charge, `≥ 2` consecutive clean-fixture startup failures, or `> 0` unexpected egress packets; (4) **rollback RTO `≤ 10 min`** pre-cutover (owner: release lead).
- **Recovery:** Disable the experimental supervisor behind a dev-only feature flag during Phases 02–03 while keeping recorded reference traces and user data untouched. **Production v4.0 must never silently fall back to Docker.**

---

## Phase 03 — Supervised Trusted Services Without Compose

**Entry** • Rust lifecycle and identity checks pass (Phase 02).   **Effort** • 8–16 focused engineering days.

`deploy/docker-compose.yaml` defines **37** services: **21** unprofiled, **12** sandbox image builders (`profiles: ["sandbox-images"]`; `sandbox-browser` also has `"sandbox-browser"`), and **4** optional dedicated managers (`profiles: ["dedicated-agents", "full-dedicated-agents"]`). `deploy/docker-compose.company-lite.yaml` profiles `milvus`, `neo4j`, and `object-store` under `full-6db-stores`, leaving **18** unprofiled definitions. Other Compose overlays to track and retire include `deploy/docker-compose.installer.yaml` (16 build-based services), `deploy/docker-compose.full-dedicated-agents.yaml` (38 services), `deploy/docker-compose.monitoring.yaml` (6 services, incl. `monitoring-docker-proxy`), `deploy/docker-compose.dev.yaml` (3), and `deploy/docker-compose.staging.yaml` (4).

### Work orders

- [x] **03.1  Build a service manifest.** Map every entry to an executable, version, digest, user, working directory, data location, dependency, health check, restart policy and shutdown deadline. Build the signed guest directly from reviewed packages and locked project artifacts (**hermetic deterministic guest VHDX/rootfs builds** with `SOURCE_DATE_EPOCH`, normalized uid/gid/mtime/xattrs, fixed FS/GPT/VHDX UUIDs, sorted archives, and CI **double-build SHA-256 equality check** prior to signing — `AUD-18`). Do not use exported container filesystems as the ongoing build source. **Trusted VM PID 1 / process supervision (`GAP-20`):** Use **`s6-overlay` (or a minimal Rust `init` + `cgroups v2` slice manager)** as PID 1 inside the Trusted Linux VM (avoiding full `systemd` footprint/boot overhead on 16 GB hosts). Mandate zombie reaping, per-service cgroup v2 `memory.max` + `memory.swap.max=0`, structured JSON stdout/stderr streamed over `vsock`/`hvsocket` to the host Rust `supervisor` (Secret+PII-scrubbed, `50 MiB / 14 days` cap per `AUD-20`), readiness gates, bounded restart backoff, and deterministic `SIGTERM` → `SIGKILL` drain ordering matching `03.4`. *(Implemented & verified locally 2027-01-01: `service-manifest.schema.json`, `company-lite` 14 resident / 13 enabled / `5,888 MB <= 6,144 MB`, `full-6db` 17 resident / `10,304 MB <= 12,288 MB`, `generate_service_configs.py --verify-deterministic` 30 files SHA-256 verified, Rust `service_manifest.rs` + `--validate-manifest`; full multi-service guest boot awaits Phase 04 Job VM integration — see [phase03_supervised_services_2027-01-01.md](evidence/phase03_supervised_services_2027-01-01.md).)*
- [x] **03.2  Package trusted Python.** Bundle the interpreter, locked dependencies, schemas, protocol files and migrations. **Mandatory wheel packaging exit (`GAP-06`):** Convert `shared_runtime` (`thefactory_common`) and `services/*` to proper `[build-system]` wheel packages in `pyproject.toml` so no production runtime relies on brittle `PYTHONPATH` / `sys.path` hacks. Replace fixed `/app` paths (**47 matches / 16 files** in `services/`, plus `shared_runtime/crypto_signing.py:45`), container DNS hostnames (**44 matches / 15 files** in `services/`, plus hardcoded `app_lifecycle.py:188-193` `"jaeger":4318`, `services/api-gateway/api_gateway/proxy_helpers.py:471` `"object-store":9000`, and `shared_runtime/tracing.py:66`), `/run/factory-secrets/` mounts (`docker-compose.prod.yaml:141,187,287,292` — note `/run/secrets/` has 0 hits) and bind mounts (**19 services** in base Compose) with resolved resource paths and private endpoints. Resolve `company-lite` gaps before defaulting to it: `local_artifact_store.py:31-38` blocks `production`/`prod`/`staging`, `chmod 0o444` (`L72-L77`) is weaker than S3 Object Lock, and `deploy/redis/redis.conf:22` still sets `maxmemory 3gb` against `company-lite`'s `mem_limit: 1g` (OOM risk under `noeviction`). Generate service identities per installation. **Internal TLS/mTLS PKI lifecycle & rotation (`GAP-21`):** Replace `apps/mission-control/electron/tls-certs.ts` (which discards the CA private key at `L200-236`, skips expiry checks in `bundleExists()` at `L255-261`, uses 1-byte serials `1`/`2` at `L46-48`, omits `clientAuth` at `L219-220`, and covers only `postgres`+`redis`) with a Rust/guest PKI bootstrapper inside the Trusted VM: generate a per-installation Root CA (encrypted at rest / root-only `0600` in VM keystore, never exported), issue CSPRNG RFC 5280 positive serials, `ECDSA P-256` (or `RSA-2048`), both `serverAuth` + `clientAuth` EKUs for mTLS, covering **all** internal TLS services (`postgres`, `redis`, `qdrant`, `seaweedfs`, `orchestrator`, `api-gateway`, `protocol-bus-mcp`, workers) with `127.0.0.1` + service SANs; check expiry at every boot and auto-rotate at **`< 30 days`** remaining (`90–365 day` leaf TTL) with dual-CA overlap and graceful reload. Enforce unified **Secret + PII scrubbing** (`50 MiB / 14 days` cap, `AUD-20`) across logs, crash reports, support bundles, and project exports. Persist W3C `trace_id`/`span_id` in PG audit/spend rows, force **100% sampling** on `ERROR`/`spend_cap_exceeded`/`security_block`/`vm_live` failure spans (overriding `shared_runtime/tracing.py:25-36` `OTEL_SAMPLING_RATIO=0.1`), and flush spans on drain (`AUD-37`). Enforce **6-store + Windows SID tenant isolation** (`AUD-38`: PG RLS/scoping, Qdrant/Milvus tenant payload filters, Neo4j label/DB isolation, Redis key-prefix ACLs, SeaweedFS/`local_artifact_store` prefix isolation, and per-user Windows `%LOCALAPPDATA%` + `S-1-5-...` SID DACLs). *(Implemented & verified locally 2027-01-01: `thefactory-3.1.1-py3-none-any.whl` build, `shared_runtime/paths.py` 95% cov, `pki_bootstrap.py` 92% cov, `tracing.py` forced failure spans + `flush_traces`, decoupled `app_lifecycle.py`/`proxy_helpers.py` probes, `local_artifact_store.py` desktop opt-in + HMAC + strict perms, `adapters_ollama.py` loopback guard, 130/130 pytest; full in-guest execution awaits Phase 04 Job VM integration.)*
- [x] **03.3  Start in dependency order.** Validate disks and configuration, start data services, run migrations in one direct PostgreSQL session, then start messaging, orchestration, gateway, workers and dashboard. Register workers before enabling intake. Keep a single authoritative Mission Control server once desktop sessions, routes and vault access match. *(Implemented & verified locally 2027-01-01: acyclic manifest startup DAGs + `V022_durable_spend_reservations.sql` & `spend_reservations_db.py` 97.39% cov + live PG16 20-way 2-process barrier concurrency proof (`10` admitted / `10` blocked / `$1.00` cap held) + `ambiguous` cutover gate; live multi-service Trusted VM boot & build/repair traversal await Phase 04 Job VM integration.)*
- [x] **03.4  Preserve behavior during shutdown.** Execute an **ordered drain budget (`≤ 30s`, matching `stop_grace_period: 30s`, `AUD-36`)**: (1) gate API intake (`503` + `Retry-After: 5`, `1s`); (2) stop Redis intake/claim loops, leaving uncompleted PEL entries for `XAUTOCLAIM` (`5s`); (3) drain/cancel Job VMs & destroy ephemeral disks (`12s`); (4) settle/mark `ambiguous` spend rows + flush audit & `TracerProvider.force_flush()` (`5s`); (5) clean store shutdown (`postgres` fast, `redis SAVE`, `qdrant`/`seaweedfs` flush, `7s`). Bind supervisor/broker to Windows **`SERVICE_CONTROL_STOP` / `CTRL_SHUTDOWN_EVENT` / `WM_QUERYENDSESSION`** with pre-shutdown registration. Recover pending messages on restart. Validate the optional manager mode without creating duplicate consumers. *(Implemented & verified locally 2027-01-01: `shutdown.rs` + `--plan-drain` 5-phase `30,000 ms` plan with `pgbouncer` before `postgres`, `SetConsoleCtrlHandler` wired into `--serve`, fixed `os_caption`/`hcs_status` probes, 54/54 Rust tests; drain phase 3 `job_vm_drain_and_destroy` execution inside live guest awaits Phase 04 Job VM integration.)*

### Refactoring Map — Fixed Paths, DNS, Secrets & Bind Mounts

#### 1. Fixed `/app` Paths (47 path refs / 16 files in `services/` + `shared_runtime/`)

> Note: Audit `#8` reports **47 matches / 16 files** in `services/` (a broader unanchored scan including `WORKDIR /app`, `COPY ... /app`, and `chown ... /app` returns 64 lines across the same 16 files). All 16 files in `services/` plus `shared_runtime/crypto_signing.py` are accounted for below.

| File | Current `/app` Usage | Replacement Strategy |
|---|---|---|
| `services/agent-runtime/Dockerfile`, `api-gateway/Dockerfile`, `audit-worker/Dockerfile`, `dashboard/Dockerfile`, `orchestrator/Dockerfile`, `pod-worker/Dockerfile`, `protocol-bus-mcp/Dockerfile` (7 files) | `WORKDIR /app`, `COPY ... /app`, `PYTHONPATH=/app:/app/shared_runtime`, `chown -R appuser:appuser /app` | Replace with packaged Python guest layout (`/opt/thefactory/...` or env-resolved `FACTORY_APP_ROOT`) built from locked artifacts |
| `services/agent-runtime/agent_runtime/main.py:95-96` | `Path("/app/schemas/event.envelope.schema.json")`, `Path("/app/protocol/topics.yaml")` | Resolve via `FACTORY_REPO_ROOT` / `importlib.resources` helper |
| `services/audit-worker/audit_worker/main.py:85-86` | `Path("/app/schemas/event.envelope.schema.json")`, `Path("/app/protocol/topics.yaml")` | Same shared resource resolver |
| `services/pod-worker/pod_worker/main.py:265-266` | `Path("/app/schemas/event.envelope.schema.json")`, `Path("/app/protocol/topics.yaml")` | Same shared resource resolver |
| `services/api-gateway/api_gateway/main.py:471-472` | `if Path("/app/schemas").exists() ... REPO_ROOT = Path("/app")` | Remove hardcoded `/app` branch; read `FACTORY_REPO_ROOT` with explicit error when missing |
| `services/orchestrator/orchestrator/settings.py:340-341` | `if Path("/app/schemas").exists() ... repo_root = Path("/app")` | Read `FACTORY_REPO_ROOT` / package root cleanly |
| `services/orchestrator/orchestrator/aim_generator.py:291,296` | Comment + `here.parents[1]` assumption for `/app/pod_worker` | Resolve `pod_worker` via installed package import or explicit root config |
| `services/orchestrator/orchestrator/logicnode_schema.py:26` | Comment assuming `/app/orchestrator/logicnode_schema.py` | Verify `parents[1]` against packaged layout and update comment |
| `services/orchestrator/orchestrator/deploy_exporter.py:699,702,704` | Generated Go Dockerfile template (`COPY ... /out/app /app`, `CMD ["/app"]`) | Customer export template — replace default scaffold with neutral native build instructions (Phase 06.3) |
| `services/orchestrator/tests/test_live_v250_bugfixes.py:267` | Asserts `"chown -R appuser:appuser /app /data/knowledge-packs" in dockerfile` | Replace with guest manifest ownership check when retiring Dockerfile |
| `shared_runtime/crypto_signing.py:45` *(outside `services/`)* | `_DEFAULT_KEYSTORE_PATH = "/app/secrets/artifact-signing-key.pem"` | Require explicit `ARTIFACT_SIGNING_KEY_PATH` / per-installation secret path (no `/app/secrets/` default) |

#### 2. Container DNS Hostnames (44 URL refs / 15 files in `services/` + 3 uncited bare hostnames)

| File(s) | Hardcoded DNS Defaults (44 URL matches / 15 files) | Replacement |
|---|---|---|
| `services/orchestrator/orchestrator/settings.py` (17 lines: `L43,L49,L69,L76,L154,L417-L418,L430,L432,L434-L435,L466,L472,L498,L504,L647,L649`) | `redis:6379`, `postgres:5432`, `qdrant:6333`, `milvus:19530`, `neo4j:7474`, `object-store:9000`, `protocol-bus-mcp:8090` | Private loopback/guest-local endpoints injected by `supervisor` manifest (default `127.0.0.1` + assigned ports or Unix sockets; fail loudly when required URL absent) |
| `services/agent-runtime/agent_runtime/main.py:71,75`, `api-gateway/api_gateway/main.py:253-254`, `audit-worker/audit_worker/main.py:63,67`, `pod-worker/pod_worker/main.py:213,217` (8 lines) | `redis://redis:6379/0`, `http://orchestrator:8001` | Inject explicit endpoints from service manifest |
| `services/dashboard/dashboard/main.py:25` (1 line) | `http://api-gateway:8000` | Inject explicit private endpoint |
| `services/protocol-bus-mcp/protocol_bus/mcp_server.py:51` (1 line) | `redis://redis:6379/0` | Inject explicit private endpoint |
| Orchestrator test files (8 files, 17 lines): `test_error_handling_hygiene.py:38,39,56,205,223`, `test_knowledge_pack_steps3_4.py:331,366,404`, `test_live_v250_bugfixes.py:893`, `test_milvus_v3.py:19`, `test_mission_postmortem_infra.py:100`, `test_qdrant_v3.py:18`, `test_sandbox_hardening.py:374,386`, `test_v300_orch_runtime_hardening.py:799,1307,1317` | Fixture URLs referencing `redis`, `postgres`, `qdrant`, `milvus`, `protocol-bus-mcp`, `sandbox-runner` | Update fixtures alongside Phase 02/03 endpoint contract (keep test assertions intact) |
| `services/orchestrator/orchestrator/app_lifecycle.py:188-193` *(bare hostname, no env override)* | `socket.create_connection(("jaeger", 4318), timeout=0.5)` | Gate behind `TRACING_ENABLED` / `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` parsed host:port; skip probe cleanly when disabled |
| `services/api-gateway/api_gateway/proxy_helpers.py:471` *(bare hostname)* | `return target_host == "object-store" and target_port == 9000` | Derive allowed host/port strictly from configured `OBJECT_STORAGE_ENDPOINT` (no hardcoded `object-store:9000` fallback) |
| `shared_runtime/tracing.py:66` *(outside `services/`)* | `"http://jaeger:4318/v1/traces"` | Default to empty/disabled unless configured by manifest; inject explicit endpoint in trusted VM |

#### 3. Secret & Cert Mount Paths

- **`/run/secrets/` hits across `deploy/`, `services/`, `scripts/`, `apps/`:** **0** (does not exist in this repository).
- **Actual production secret mount path:** **`/run/factory-secrets/`** — `deploy/docker-compose.prod.yaml:141,187,287,292` (artifact signing key `ARTIFACT_SIGNING_KEY_PATH` / bind mount).
- **Other cert mount paths to replace with per-installation guest key dirs:** `/run/internal-certs/`, `/run/postgres-certs/`, `/run/redis-certs/` (ACL'd to exact service UIDs, generated per installation, never world-readable).

#### 4. Base Compose Bind Mounts (19 Services)

Verified from `deploy/docker-compose.yaml` (all services mounting host paths outside declared named volumes):

| Category | Count | Services | v4.0 Replacement |
|---|---:|---|---|
| Data config + TLS certs | 3 | `postgres` (3 mounts), `redis` (3 mounts), `pgbouncer` (1 mount) | Versioned static config files + per-installation generated TLS cert dir inside Trusted VM |
| Docker socket proxy | 1 | `docker-proxy` (`/var/run/docker.sock:ro`) | **Retire entirely** (no socket proxy in v4.0) |
| Sandbox seccomp + workspace/deps | 2 | `sandbox-runner` (3 mounts: `sandbox-seccomp.json`, workspace, dep-cache), `dependency-provisioner` (2 mounts) | Replaced by Phase 04 Job Broker + offline read-only dependency staging |
| Orchestrator & Mission Control | 2 | `orchestrator` (5 mounts: redis/pg certs, output, workspace, dep-cache), `mission-control` (2 mounts: output `:ro`, redis certs) | Direct Trusted VM data disk paths under dedicated UIDs + per-installation certs |
| Service TLS certs only | 11 | `api-gateway`, `protocol-bus-mcp`, `pod-a-worker`..`pod-d-worker`, `pod-a-dedicated-mgr-worker`..`pod-d-dedicated-mgr-worker`, `audit-worker` (1 mount each: `redis-certs`) | Per-installation private cert directory owned by service group |

#### 5. `company-lite` & `local_artifact_store.py` Gaps to Close Before 16 GB Default

`local_artifact_store.py` is already wired into `services/orchestrator/orchestrator/storage_artifacts.py:357-370`, `services/orchestrator/orchestrator/routes/internal_audits.py:216,466,615`, and `services/orchestrator/orchestrator/compliance_dsar.py:801-862` (legal-hold aware DSAR erasure). Four gaps remain:

1. **`_STRICT_ENVIRONMENTS` blocks desktop production:** `services/orchestrator/orchestrator/local_artifact_store.py:27,31-38` returns `False` for `{"production", "prod", "staging"}`. Split "local single-tenant strict desktop" from "multi-tenant requires S3 Object Lock" — never bypass prod security checks by setting `development`.
2. **Legal hold & WORM parity classification (`AUD-06`):** Classify `local_artifact_store.py` (`company-lite`) strictly as **best-effort tamper detection only (NOT SEC 17a-4 / S3 Object Lock `COMPLIANCE` equivalent)**. Before shipping `company-lite`: (a) replace the silent `OSError` swallow (`local_artifact_store.py:66-77`) with **fail-closed errors**, (b) HMAC/Ed25519-sign `.meta.json` sidecars (`compliance_dsar.py:761-779`) into the PG hash-chained audit trail, (c) block overwrite when `legal_hold=true` using a **separate privileged owner UID + OS immutable flag (`chattr +i` inside Trusted VM / `ICACLS` deny-write/delete on NTFS)**, and (d) **require SeaweedFS / external S3 Object Lock `COMPLIANCE` mode** for any regulated, multi-tenant, or Enterprise deployment claiming WORM/17a-4 compliance.
3. **Redis OOM mismatch:** `deploy/redis/redis.conf:22-23` sets `maxmemory 3gb` with `maxmemory-policy noeviction`, while `deploy/docker-compose.company-lite.yaml:29` sets `mem_limit: 1g`. Generate profile-specific `redis.conf` (e.g., `maxmemory 768mb` for `company-lite`) so Redis enforces backpressure before the guest OOM killer fires.
4. **Hardcoded optional-store probes:** `company-lite` does not disable `probe_jaeger()` (`app_lifecycle.py:188-193`), and `proxy_helpers.py:471` hardcodes `object-store:9000`. Disable/skip optional probes cleanly by manifest flag.

### Host ↔ Trusted VM Typed Bridge (`vsock` / `hvsocket`, `GAP-22`)

Eliminate broken host-vs-guest loopback and filesystem assumptions across `v3.1.0` features and host Ollama:

1. **Git bare-hub sync (`V018` | `host-git-bridge.ts:66-90,261-425,520`, `workspace_binding_api.py:92-215`, `workspace_git_worktree.py:73-97`):** Keep `bound-repos.json` and direct host repo access strictly on Windows; stream **Git bundle/packfile deltas** (not bind-mounted host folders) between the host Git bridge and guest bare hubs (`repo-mirrors/*.git`) over supervisor RPC with a `factory/*` branch allowlist and SHA-256 verification.
2. **VS Code / Output Folder Export (`GAP-19`):** Expose an explicit supervisor-mediated read-only snapshot/export RPC into a host staging/user folder before launching `Code.exe` or Explorer.
3. **Host Ollama (`TIER_3_REGULATED` | `llm_delegation/config.py:326`, `adapters_ollama.py:86`, `nightshift_budget.py:42-81`):** Guest `OLLAMA_BASE_URL` defaults to `http://localhost:11434` (resolving to the **guest** loopback rather than the Windows host daemon). Route it through a dedicated, **opt-in supervisor loopback proxy** (`vsock` → host `127.0.0.1:11434` only; strict HTTP allowlist `/api/chat`, `/api/generate`, `/api/tags`, `/api/embeddings`; zero redirects/SSRF; zero internet fallback). Reject non-loopback `OLLAMA_BASE_URL` whenever `LOCAL_ONLY_LLM_ENFORCED=true`.

### Concrete 16 GB `company-lite` Tuning Budget (`GAP-23`)

Reconciled directly to the `company-lite` 18-service baseline (**`19,456 MB = 19.00 GB`** base limits; **`15,104 MB = 14.75 GB`** with lite overrides; full breakdown in Appendix A):

| Service (`company-lite` 18 svcs) | Lite Base (18 svcs) | Lite v3 (w/ Overrides) | v4.0 Trusted VM Target | Tuning Notes |
|---|---:|---:|---:|---|
| `postgres` | 4,096 MB | 2,048 MB | **1,280 MB** | `shared_buffers=256MB`, `work_mem=8MB`, `max_connections=40` |
| `redis` | 3,072 MB | 1,024 MB | **384 MB** | `maxmemory 256mb` (`noeviction`) + stream `MAXLEN` |
| `qdrant` | 1,024 MB | 1,024 MB | **512 MB** | On-disk vectors/HNSW, mmap cap |
| `pgbouncer` | 256 MB | 256 MB | **64 MB** | Transaction pooling |
| `jaeger` | 512 MB | 256 MB | **128 MB** | Optional / default off in `company-lite` (or external OTLP) |
| `docker-proxy` | 256 MB | 256 MB | **0 MB** | Retired in v4.0 |
| `sandbox-runner` | 512 MB | 512 MB | **0 MB** | Replaced by host Rust Job VM Broker |
| `dependency-provisioner` | 1,024 MB | 1,024 MB | **0 MB** | On-demand host fetcher (not resident in Trusted VM) |
| `mission-control` | 768 MB | 768 MB | **0 MB** | Runs on Windows host (Electron standalone Next.js) |
| `orchestrator` | 2,048 MB | 2,048 MB | **768 MB** | Single worker, bounded cache |
| `api-gateway` | 768 MB | 768 MB | **256 MB** | Async worker cap |
| `protocol-bus-mcp` | 768 MB | 768 MB | **256 MB** | Bounded buffers |
| `dashboard` | 512 MB | 512 MB | **256 MB** | `0 MB` once consolidated into Mission Control |
| `pod-{a,b,c,d}-worker` (4×) | 3,072 MB | 3,072 MB | **1,024 MB** | `256 MB` each (serialized intake on 16 GB) |
| `audit-worker` | 768 MB | 768 MB | **256 MB** | Streaming batch flusher |
| **Subtotal (18 svcs)** | **19,456 MB (19.00 GB)** | **15,104 MB (14.75 GB)** | **5,184 MB (5.06 GB)** | +`512 MB` kernel/PID 1 + `192 MB` buffer → **`5,888 MB` (`5.75 GB`) cap** (hard max `6.00 GB`) |

- **16 GB Host Total Budget:** Windows 11 + Electron/MC **`4.00 GB`** + Hyper-V/Rust `supervisor`/`broker` **`0.75 GB`** + Trusted VM **`5.75 GB`** + Job VM burst (up to 6-svc Epic) **`3.00 GB`** + free headroom **`2.50 GB`** = **`16.00 GB`**. *(Note: CPU-only host Ollama 7B Q4 uses ~4.5–5.5 GB RAM; preflight must warn and serialize Job VMs or require GPU VRAM / ≥ 24–32 GB RAM.)*

### Concurrency Safeguard — Write-Ahead Durable Spend Reservations (`AUD-23`)

Today, `services/orchestrator/orchestrator/llm_cost_ledger.py:624-652` keeps in-flight reservations and policies in **process memory**: `_SPEND_LOCKS` (`L626-L628`), `_FALLBACK_SPEND_LOCKS` (`L629`), `_INFLIGHT_RESERVATIONS` (`L630`), and `_MISSION_SPEND_POLICIES` (`L631`), backing `try_reserve_mission_spend` (`L739-L785`) and `release_mission_spend_reservation` (`L788`). Before allowing parallel supervisors or restarts during active missions, enforce a **strict write-ahead PostgreSQL protocol**:

1. **Commit before egress:** Execute `INSERT ... ON CONFLICT (mission_id, request_id) DO NOTHING` (`state = reserved`, `lease_expires_at`, worst-case `reserved_usd`) in PostgreSQL **before** initiating outbound HTTP egress (Redis leases may accelerate fast-path contention checks, never memory-only).
2. **Provider idempotency:** Attach provider idempotency headers wherever supported.
3. **Atomic settlement:** Move `reserved → settled` (actual tokens/USD) or `released` (confirmed pre-dispatch / 4xx only) in one DB transaction.
4. **Crash / timeout handling:** On post-send timeout, connection reset, or worker crash, transition to **`ambiguous`** (**never auto-retry**) and **block cutover** until reconciled.
- Test concurrent reservation attempts under the same cap (`≥ 20` across 2 processes), process crash mid-call, and delayed settlement.

### Startup Ordering, Migrations & Recovery Anchors

- **Migrations:** Run `services/orchestrator/orchestrator/migrations.py` (`V001`..`V021`) in **one direct PostgreSQL session** bypassing PgBouncer via `migration_postgres_url` (`services/orchestrator/orchestrator/settings.py:212-214`), serialized by `MIGRATION_ADVISORY_LOCK_ID=12345678` (`migrations.py:24,87,143`). Keep `prepare_threshold=None` and no startup `options` in `services/orchestrator/orchestrator/storage_core.py:97-116,135` for PgBouncer compatibility.
- **Queue recovery:** `services/orchestrator/orchestrator/runtime_intake_helpers.py:249-308` (`reclaim_intake_pel` via `XAUTOCLAIM`) recovers pending Redis stream entries; `L228-L246` inside `handle_intake_entry` handles validation-error DLQ + `xack`.
- **Optional store probing:** `services/orchestrator/orchestrator/app_lifecycle.py:204-241` (`probe_optional_stores`) and `L288` (`acquire_lifecycle_recovery_lease`).

### Acceptance Tests & Recovery

- **Pass:** One new build and one existing-project repair traverse the full supervised service graph to the execution boundary. Required DB loss blocks readiness; optional store loss reports the exact degraded capability. Zero accidental public listeners, duplicate schedulers, or second migration owners.
- **Recovery:** Revert to the previous signed guest image on a disposable test disk; restore a compatible snapshot before starting an older schema. Keep live v3 and v4 writers strictly isolated (fencing epoch per `AUD-40`).

---

## Phase 04 — Disposable Job VM & Dependency Intake Isolation

**Entry** • Phases 01 and 02 complete.   **Effort** • 10–20 focused engineering days.

Rust memory safety alone does not isolate untrusted project build scripts, tests, or browser automation. v4.0 preserves the three-way separation between privileged lifecycle management, offline-staged dependency retrieval, and disposable untrusted execution.

> **Mandatory Sibling-VM Topology (`GAP-24`):** The **Trusted Linux VM** and every **Disposable Job VM** are strictly **SIBLING VMs** spawned and torn down directly by the Windows host Rust `supervisor`/`broker` via Hyper-V/HCS/WHPX. **Nested virtualization is prohibited** (unsupported/blocked on many Win 11 Home & laptop CPUs, conflicts with VBS/HVCI, and collapses the hypervisor blast radius). The Trusted VM holds **zero** hypervisor control rights, no nested-virt flag, and no direct network path to Job VMs — it only submits typed job descriptors to the host broker over authenticated IPC.

### Work orders

- [x] **04.1  Define a job contract.** Supply an opaque workspace ID, approved toolchain digest, input manifest, resource budget, deadline, permitted outputs and network policy. Resolve the executable from an approved pack. Replace Docker availability checks with verified runner capabilities. Reject unknown operations and unsupported combinations. *(Implemented & verified locally 2027-01-01: `contracts/runtime/v1/job-contract.schema.json`, `job_contract.rs`, `job_vm_contract.py`, `job_vm_runner.py`, `broker` validation, `supervisor --validate-job` cross-checked live Python→Rust for `single_service` and `multi_service` — see [phase04_job_vm_isolation_2027-01-01.md](evidence/phase04_job_vm_isolation_2027-01-01.md).)*
- [x] **04.2  Separate dependency intake.** Fetch only from approved sources with size limits, identity checks, locked versions and recorded digests. Do not execute project code or install hooks in the downloader. Stage vetted artifacts read-only. Run necessary build scripts inside the disposable job guest with outbound traffic disabled. *(Implemented & verified locally 2027-01-01: `dependency_intake_offline.py` with 10-host HTTPS allowlist, locked versions + SHA-256, `no_scripts=True`, `/deps:ro` staging, and `intake-manifest.json`.)*
- [x] **04.3  Enforce isolation.** Start a fresh guest with no host drives, provider keys, user profile or control credentials. Use an unprivileged account, read-only inputs, bounded writable scratch, CPU, memory, process, time and output limits. Enforce **cgroups v2** (`memory.max`, `memory.swap.max=0`, `pids.max=256`, `cpu.max`) and POSIX `rlimit` floors (`RLIMIT_NOFILE=1024:2048`, `RLIMIT_NPROC=512:512`, **`RLIMIT_CORE=0`**, **`RLIMIT_FSIZE ≤ 64 MiB`**, `RLIMIT_CPU`) (`AUD-17`). Single-service Job VMs get **zero NICs**; multi-service Job VMs attach only to an internal-only, non-routed vSwitch (no default gateway/NAT) with firewall/eBPF drop rules blocking RFC 1918/ULA outside the job subnet, loopback (`127.0.0.0/8`, `::1`), link-local (`169.254.0.0/16`, `fe80::/10`), **cloud IMDS (`169.254.169.254`, `fd00:ec2::254`, `168.63.129.16`)**, multicast, and all external DNS (job-local resolver serving `≤ 6` ephemeral service names; `REFUSED`/`NXDOMAIN` otherwise) (`AUD-16`). Schedule a Phase `04.3` **residual syscall audit** on `deploy/sandbox-seccomp.json` reviewing/removing `fanotify_mark`, `adjtimex`, `modify_ldt`, and `memfd_create` (unless required by a target runtime) and evaluating narrower per-pack profiles (`AUD-43`). *(Implemented & verified locally 2027-01-01: `deploy/sandbox-seccomp.json` updated with `CLONE_NEWTIME` `0x7e020080`, `TIOCSTI`/`TIOCLINUX` blocked on `ioctl`, removed `fanotify_mark`/`adjtimex`/`modify_ldt`, documented retaining `memfd_create`; `sandbox_compose.py` `ulimits` parity; `GAP-26` exact-origin `preview-inspector-bridge.ts` + loopback-only `live-preview-proxy.ts`. Multi-host vSwitch & external Windows SKU matrix deferred to Microsoft Partnership Make-Ready List in [CURRENT_TODO.md](CURRENT_TODO.md).)*
- [x] **04.4  Collect and destroy.** Treat guest output as untrusted. Extract exclusively via a **safe NTFS/archive quarantine extractor (`AUD-04`)** into a fresh quarantine directory that rejects: absolute paths, `..`, `\\?\`/`\\.\`/UNC prefixes, symlinks, hardlinks, FIFOs, device nodes, **NTFS Alternate Data Streams** (`:` in filename components, e.g., `:Zone.Identifier`), **reserved DOS device names** (`CON`, `PRN`, `AUX`, `NUL`, `COM1–9`, `LPT1–9`, with any extension), trailing dots/spaces, control chars, and case-insensitive collisions. Enforce per-file size, total expanded size, file count, nesting depth, and **path length `< 240` chars** (unless handled uniformly). Verify **handle-relative containment** (no TOCTOU symlink follow) before atomic move. Return status, check results and digests through a bounded channel. Destroy the job disk after cancellation, error or success. Reconcile orphans after a crash before accepting more work. *(Implemented & verified locally 2027-01-01: `quarantine.rs`, `job_lifecycle.rs`, `supervisor --extract-quarantine`/`--reconcile-orphans`, and live WHPX isolation probe **7/7 PASS** in `1912.139 ms`, `RO` rootfs `EROFS`, `64 MiB` exec `/tmp`, `0` leaks, `-nic none` `ENETUNREACH` incl. IMDS, POSIX rlimits enforced, `4 MiB` truncation, `5/5` disks disposed + orphan reaped.)*

> **Failure rule** • If the guest, policy, identity, dependency check, or teardown cannot be verified, **block the job** and report the reason. Never fall back to a host process, waive a check, or convert a dry run into a pass.

### Sibling-VM Data-Transfer Pipeline & Interactive Live Preview (`GAP-25`, `GAP-26`)

- **4-step sibling-VM data-transfer pipeline (`GAP-25`):**
  1. Trusted VM exports a commit-pinned, secret-scrubbed **read-only tarball/`squashfs`/VHDX snapshot** + content-addressed `/deps` digest manifest to ephemeral per-job host broker staging (SID-ACL'd, quota-capped).
  2. Host broker attaches the input snapshot + vetted `/deps` cache **read-only** to the fresh sibling Job VM (zero writable host shares, zero keys).
  3. Job VM writes results solely to bounded scratch / `vsock` output channel (`4 MiB`/pipe stdout/stderr + capped output archive).
  4. Host broker streams the output archive directly through the `AUD-04` **quarantine extractor** (never into the orchestrator's live tree), verifies digests/size/entry rules, destroys the Job VM disk, and forwards only sanitized verified bytes + receipts back to the Trusted VM.
- **Interactive Live Preview Proxy & DOM Picker Fix (`GAP-26` | `apps/mission-control/app/(shell)/missions/output/components/LivePreviewPane.tsx:167-205`, `app/api/local/_lib/preview-sessions.ts:47-120`, `app/api/local/_lib/preview-inspector-bridge.ts:189-203`):**
  - Distinguish **static preview** (quarantine-verified build output served from `/api/local/preview/[token]/[missionId]/...`) from **live app preview** (ephemeral Job VM with zero NICs/external egress, exposing a single declared app port over `vsock`/`hvsocket` to a host-side loopback-only reverse proxy bound to an ephemeral `127.0.0.1:<port>` with per-session opaque token, TTL, strict CSP, `X-Desktop-Auth` stripped by `preview-auth.ts`, WebSocket-safe forwarding, zero LAN exposure, and hard Job VM teardown on stop/expiry).
  - Fix **`preview-inspector-bridge.ts:203`** to replace wildcard `window.parent.postMessage(..., "*")` with the exact host origin (validated via `bridgeNonce` + server-injected origin).

### VM Isolation Parity Contract

The disposable Job VM (plus guest-internal hardening) must **match or exceed** every control currently enforced by `SANDBOX_SECURITY_FLAGS` (`services/orchestrator/orchestrator/sandbox_exec.py:106-118`), `MAX_SANDBOX_OUTPUT_BYTES` (`L98`), and `deploy/sandbox-seccomp.json` (408 lines):

| Legacy Control | Exact Current Value / Anchor | Required v4.0 VM Parity |
|---|---|---|
| Unprivileged user | `--user=65534:65534` (`sandbox_exec.py:107`) | Non-root, no-login guest UID/GID with no sudo or control sockets |
| Process / PID limit | `--pids-limit=256` (`L108`) | Non-delegated **cgroups v2** scope (`memory.max`, `memory.swap.max=0`, **`pids.max=256`**, `cpu.max`) per workload (`AUD-17`) |
| Open files (`nofile`) | `--ulimit=nofile=1024:2048` (`L109`) | Enforce **`RLIMIT_NOFILE=1024:2048`** on **both** single-process and multi-service runs (fixes current `sandbox_compose.py` gap) |
| Process limit (`nproc`) & core/file floors | `--ulimit=nproc=512:512` (`L110`) | Enforce **`RLIMIT_NPROC=512:512`**, **`RLIMIT_CORE=0`**, **`RLIMIT_FSIZE ≤ 64 MiB`**, and **`RLIMIT_CPU`** on **both** single-process and multi-service runs (`AUD-17`, `AUD-20`) |
| Network isolation | `--network=none` (`L111`) | **Single-service:** zero NICs. **Multi-service (`AUD-16`):** internal-only, non-routed vSwitch (no default gateway/NAT) with firewall/eBPF drop rules blocking RFC 1918/ULA outside job subnet, loopback (`127.0.0.0/8`, `::1`), link-local (`169.254.0.0/16`, `fe80::/10`), **cloud IMDS (`169.254.169.254`, `fd00:ec2::254`, `168.63.129.16`)**, multicast, and all external DNS (job-local resolver serving `≤ 6` ephemeral names; `REFUSED`/`NXDOMAIN` otherwise) |
| Swap disabled | `--memory-swap=0` (`L112`) | Zero swap in guest (`mem_swap = 0`) so memory caps cannot silently spill to disk |
| CPU limit | `--cpus=1` (`L113`) | 1 vCPU cap per single-job service (configurable within approved budget) |
| Immutable rootfs | `--read-only` (`L114`) | Read-only root disk / overlay + read-only `/workspace` and `/deps` inputs |
| Bounded executable `/tmp` | `--tmpfs=/tmp:size=64m,mode=1777,exec` (`L115`) | Bounded `64 MiB` writable **and `exec`-capable** scratch (`/tmp`) required for compiled languages (`SANDBOX_BUILD_DIR = "/tmp"`, `L122`) |
| No privilege escalation | `--security-opt=no-new-privileges:true` (`L116`) | Guest `PR_SET_NO_NEW_PRIVS` enabled inside guest runner |
| Capabilities dropped | `--cap-drop=ALL` (`L117`) | All Linux capabilities dropped inside guest runner |
| Seccomp filter | `deploy/sandbox-seccomp.json` (408 lines): default-deny (`SCMP_ACT_ERRNO`, `errnoRet: 1`) for `x86_64`/`x86`/`x32` & `arm64`/`arm`; **`clone` masked** to block 7 namespace flags (`0x7e020000`, omits `CLONE_NEWTIME` `0x00000080`); **`clone3` returns `ENOSYS` (38)** for glibc fallback; blocks `ptrace`, `bpf`, `io_uring_*`, `userfaultfd`, `keyctl`/`add_key`/`request_key`, `kexec_*`, `mount`/`umount2`/`pivot_root`, `unshare`, `setns`, `perf_event_open`, `*_module`, `reboot`, `swapon`/`swapoff` | Retain default-deny guest seccomp inside the Job VM; **add `CLONE_NEWTIME` (`0x80`)** to `clone` mask, narrow unfiltered `ioctl` (block **`TIOCSTI`**) where PTYs are unused (`AUD-17`), and audit residual allowances (`fanotify_mark`, `adjtimex`, `modify_ldt`, `memfd_create`) plus per-pack profiles in Phase `04.3` (`AUD-43`) |
| Output streaming cap | `MAX_SANDBOX_OUTPUT_BYTES = 4 * 1024 * 1024` (4 MiB per pipe: stdout/stderr, `sandbox_exec.py:98`) | Enforce strict 4 MiB/pipe cap with truncation marker on the VM→host result channel so hostile output cannot OOM supervisor or orchestrator |
| Host boundary | Hyper-V / WHPX VM | Zero host drive shares, zero provider keys, zero user profile, zero control credentials; guest disk destroyed after every run |

*Guard tests locking these controls:* `services/orchestrator/tests/test_sandbox_hardening.py` (517 lines) and `tests/services/test_compose_hardening.py` (221 lines) — port their assertions directly to the VM job contract test suite.

### Offline Dependency Intake & Shared Cache

Replace container-bound provisioner execution while keeping strict separation from untrusted code:

- `services/orchestrator/orchestrator/dependency_provisioner.py` — top-level orchestrator for approved downloads (no install scripts / lifecycle hooks executed in downloader).
- `services/orchestrator/orchestrator/dependency_provisioner_shared_cache.py` (218 lines) — cross-process locked shared cache (`/dep-cache/shared-<lang>-<sha24>`), mounted read-only (`/deps:ro`) into disposable job guests.
- Split helpers to migrate verbatim behind the neutral fetcher interface: `dependency_provisioner_api.py` (222 lines), `dependency_provisioner_ecosystems.py`, `dependency_provisioner_manifests.py`, and `dependency_provisioner_unpack.py`.
- Note `services/orchestrator/orchestrator/sandbox_paths.py` (104 lines) handles POSIX `0755`/`0644` chmod for UID `65534`; replace with explicit snapshot manifest permissions inside the guest image/transfer layer.

### Multi-Service Epic E2E Job VM Requirements

`services/orchestrator/orchestrator/epic_orchestrator.py` (`L57,758,771`) is the **only caller** of `run_compose_spec_in_sandbox` (`services/orchestrator/orchestrator/sandbox_runner_compose.py`, backed by `services/orchestrator/orchestrator/sandbox_compose.py`, 412 lines). The v4.0 multi-service Job VM contract must support:

- **Service count & RAM:** Up to `MAX_COMPOSE_SERVICES = 6` (`sandbox_compose.py:38`) concurrent services × `64..512 MB` each = **up to 3 GiB RAM per Epic Job VM** (accounted for in Phase 01 and Appendix A).
- **Duration & abort semantics:** `timeout_seconds` `1..60s`; abort-on-exit returning `runner_service` exit code + bounded 4 MiB stdout/stderr.
- **Networking:** Job-local internal-only virtual network with service-name DNS discovery and **zero external egress**.
- **Mounts & env:** Immutable rootfs, read-only workspace subpath, optional read-only `/deps`, writable+executable `64m` `/tmp`, regex-filtered `env_vars` (`_ENV_KEY_RE`).
- **Concurrency & orphan reaping:** Semaphore cap (`SANDBOX_MAX_CONCURRENT_RUNS` `1..32`, default `6`, `15s` wait → HTTP `503` with `Retry-After: 5`); hard teardown on success/error/cancel plus crash-safe startup reaping of orphaned guests/disks/networks.
- **Split remote path cleanup:** `rqca_agent.py:812` and `sandbox_compose.py:170` currently hard-block `run_compose_in_sandbox` when `SANDBOX_EXECUTOR_URL` is set even though `sandbox_runner.py:604` serves `POST /internal/sandbox/execute-compose` (gated by `DOCKER_PROXY_ALLOW_NETWORKS=1` at `L591-L600`, default `0`). Unify behind one v4.0 multi-service job API.

### Known Drift & Bugs to Resolve Before Porting

| Issue | Exact Location | Resolution in v4.0 |
|---|---|---|
| Discarded `_effective_runtime` (silent downgrade) | `services/orchestrator/orchestrator/sandbox_runner_compose.py:121-123` validates `_effective_runtime`, then `L155-L158` never passes it to `run_compose_spec_in_sandbox` | Make isolation backend/runtime mandatory in job spec; fail closed if unavailable (never silently downgrade) |
| `memswap_limit` vs zero-swap validator | `services/orchestrator/orchestrator/rqca_sandbox_commands.py:540` emits `memswap_limit: {memory_mb}m`, which `sandbox_validators.py:345` **rejects** | Retire legacy YAML emitter in favor of unified `SandboxComposeSpec` / v4.0 job contract with `swap = 0` |
| `mem_swap_limit` typo in Compose spec | `services/orchestrator/orchestrator/sandbox_compose.py:134` emits `"mem_swap_limit": "0"` (underscore instead of Compose's `memswap_limit`) | Enforce zero swap explicitly via guest VM/cgroup config rather than YAML key strings |
| `pids_limit` drift | `rqca_sandbox_commands.py:542` sets `64` vs `256` in `SANDBOX_SECURITY_FLAGS` (`sandbox_exec.py:108`) & `sandbox_compose.py:132` | Standardize on `256` (configurable cap within policy) |
| Missing `exec` on `/tmp` | `rqca_sandbox_commands.py:545` emits `/tmp:size=64m,mode=1777` without `exec` (breaks compiled builds) | Enforce `exec` on bounded scratch `/tmp` across all job specs |
| Missing `seccomp` option | `rqca_sandbox_commands.py:548-549` omits `seccomp=<profile>` (unlike `sandbox_compose.py:105-107`) | Require default-deny guest seccomp profile on every job execution |
| Network name / orphan reaper mismatch | `rqca_sandbox_commands.py:551` emits `rqca_internal` vs `epic_internal` (`sandbox_compose.py:141,148`); `sandbox_runner.py:174` only reaps `sbx-cmp-*_epic_internal` | Track every job VM and private network by opaque installation/job ID; reap all orphaned IDs on startup |
| Missing `ulimit` parity in multi-service runs | `sandbox_compose.py` does not set `nofile`/`nproc` limits like `SANDBOX_SECURITY_FLAGS` (`sandbox_exec.py:109-110`) | Enforce `nofile=1024:2048` and `nproc=512:512` on every service in multi-service Job VMs |

### Acceptance Tests & Recovery

- **Pass:** Safe fixtures prove blocked host writes, absent host secrets/credentials, denied outbound egress, CPU/RAM/PID/nofile/nproc/4 MiB output enforcement, job-local DNS service communication, clean teardown, and orphan reaping after simulated crash. Independent boundary review required before general availability.
- **Recovery:** Disable only the affected runner capability, retain sanitized evidence, never reuse a failed guest disk, and keep unrelated projects inspectable.

---

## Phase 05 — Reversible State Migration & Recovery

**Entry** • Phase 03 services ready on disposable data.   **Effort** • 6–12 focused engineering days.

v3-to-v4 migration uses a **separate v3-side export path** while v3 is still accessible and produces a portable, verified, encrypted archive. A clean v4.0 install **never** contacts Docker to detect or recover legacy data.

### Work orders

- [ ] **05.1  Inventory and stop writes.** Identify installation, schema, tenants, projects, workspaces, Git references, accepted revisions, mission and audit history, spend, retrieval sources, artifacts and retention policies. Pause Night Shift, drain workers and resolve pending or unknown provider charges. Prevent both versions from controlling the same workspace. Apply **per-tenant/per-mission backup DEK crypto-shredding** (or documented backup expiry SLA + replay of **`DSAR_MISSION_ERASED`** tombstones after every DR restore — `AUD-24`).
- [ ] **05.2  Export a consistent snapshot.** Require an **application-consistent quiesce barrier** (`AUD-21`): pause intake + drain inflight mutations per `03.4`, record PG `snapshot_epoch` + LSN before snapshotting PG → SeaweedFS → Redis `SAVE`/`BGSAVE` → Qdrant/Neo4j/Milvus; label unquiesced backups `crash_consistent` and **reject them for v3→v4 cutover**. Meet **tiered RPO/RTO targets**: **CI / Standard Fixture DR Drill (`Q05`):** `RPO = 0` committed PG tx, **`RTO ≤ 15 min`**; **Desktop `company-lite`:** `RPO ≤ 24h` (daily/manual) or **`≤ 15 min`** (PG WAL archiving), **`RTO ≤ 30 min`**; **Enterprise / PITR (`postgres-wal-archive` + SeaweedFS replication):** **`RPO ≤ 5 min`**, **`RTO ≤ 60 min`**. Encrypt every backup archive and manifest using **streaming AEAD envelope encryption (`AES-256-GCM` or `XChaCha20-Poly1305`, `AUD-08`)**: unique 96/192-bit random nonces, AAD binding `(schema_version, installation_id, backup_ts, artifact_sha256)`, and per-backup random DEK wrapped by (a) **Windows DPAPI / CNG TPM-backed KEK** (local auto-backup) or (b) **Argon2id-derived** passphrase (portable v3→v4 export; **memory `≥ 64 MiB`, ops `≥ 3`**) / Enterprise KMS. Zero plaintext dumps on disk; document key rotation & offline recovery escrow; fail closed on auth-tag mismatch. Preserve a separately tested recovery copy and leave old volumes untouched.
- [ ] **05.3  Restore into a new data root.** Validate free space, archive structure, schema range and integrity before applying migrations. Restore authoritative records first, then artifacts, indexes and references. Reauthorize credentials through protected storage. Rebuild only demonstrably derived indexes. Persist an atomically fsynced **`migration_state.json`** (`inventoried → exported → verified → restoring → reconciling → committed | aborted`), an **`archive_manifest_sha256`** idempotency lock, and an exclusive **v3/v4 workspace fencing lock** rejecting stale v3 writes once `cutover_epoch` advances (`AUD-35`).
- [ ] **05.4  Reconcile and switch.** Compare project and tenant counts, Git heads and uncommitted changes, accepted bytes, audit continuity, cost totals and retention flags. Before flipping the active data pointer (`AUD-22`): (1) verify **zero breaks/forks in the SHA-256 hash chain** across `agent_action_events`, `mission_audit_reports`, and `llm_usage_events` on both source v3 export and restored v4 DB, (2) verify **PG sequences advance strictly past max legacy IDs**, (3) confirm **`V016 REVOKE` + `V017` immutability triggers** are active *before* starting non-migration writers, and (4) append a signed **`V3_TO_V4_MIGRATION_COMMITTED`** tombstone recording `(v3_terminal_seq, v3_terminal_hash, archive_manifest_sha256)`. Reopen representative projects and check retrieval boundaries. Require a reviewed reconciliation report before recording **`cutover_committed_at`** (`AUD-40`) and switching the active data pointer.

### `v3.1.0` State Checklist (`GAP-27`)

- **PostgreSQL Pillar 1–7 tables (`V018`–`V021`):**
  - `V018`: `project_repo_bindings`, `project_sprints`, `project_sprint_items`, `project_merge_queue`.
  - `V019`: `project_epics`, `project_epic_components`, `mission_review_batches`, `project_workflow_recordings`.
  - `V020`: `nightshift_project_policies`, `nightshift_runs`, `nightshift_proposals` — pause `enabled` / set `emergency_stopped` during cutover, and verify `next_run_at` TZ recalculation post-restore.
  - `V021`: check for `NOT VALID` FK warnings on legacy orphans and confirm `BEFORE TRUNCATE` triggers on immutable audit tables.
- **Host `%APPDATA%\theFactory Mission Control\` state:** Back up and restore `vault/vault.json`, **`vault/vault-admin-key.dpapi`** (`apps/mission-control/electron/security.ts:140` — same-user Windows DPAPI only; prompt re-entry if migrating to a new Windows user/PC), `backend.env`, `embedded-port.json`, and **`bound-repos.json`** (`apps/mission-control/app/api/local/git-bridge/_lib/host-git-bridge.ts:80-90`). **Fix `scripts/backup_full_stack.py:184`:** default `--vault-path` currently points to `REPO_ROOT/data/vault` instead of `%APPDATA%\theFactory Mission Control\vault` and omits `bound-repos.json` — update default + add step.
- **Git bare hubs & active worktree squads:** Export `repo-mirrors/*.git` + `workspaces/` bare hubs cleanly; **do NOT copy live `git worktree` `.git` pointer files verbatim across OS/drive paths** — re-materialize worktrees from bare hub + refs (or run `git worktree repair`) post-restore and verify `git fsck` + `last_synced_commit` match `project_repo_bindings`.

### Cold/Offline Recovery Mode (Fallback when v3 Docker is Unavailable, `GAP-28`)

When a user's v3 Docker Desktop is already broken or uninstalled (blocking the live v3-side export path in `05.2`), provide a documented read-only recovery workflow:

1. Read directly from surviving on-disk artifacts: WSL2/Docker `ext4.vhdx` **mounted read-only** inside a disposable recovery Linux guest, host bind-mounted `output/` / `workspaces/` / `repo-mirrors/`, undeclared `minio-data`, and `%APPDATA%\theFactory Mission Control\vault\*`. Leave original VHDX/volumes untouched.
2. Mark all cold-recovered snapshots strictly **`crash_consistent`** (never claim `RPO=0` or application-consistent quiesce).
3. Extract the PostgreSQL data dir via a matching major-version PostgreSQL binary in read-only recovery mode → logical `pg_dump`, run hash-chain verification + `scripts/verify_backup_artifacts.py`, and flag any ambiguous spend or in-flight missions for operator review **before** enabling intake.

### Existing Scripts Reuse Plan (Do Not Rebuild from Scratch)

| Script | Current State | Phase 05 Action |
|---|---|---|
| `scripts/run_dr_drill.py` (477 lines) | **Already Docker-free.** Runs direct `pg_dump`/`psql` against an ephemeral DB, verifies SHA-256 checksums, measures RTO, enforces canary guard refusing prod/staging, verifies audit hash chain, and checks **V016 `REVOKE` + V017 immutability triggers** | **Reuse as-is** for v4.0 PostgreSQL DR qualification; add automated invocation against Trusted VM direct connection |
| `scripts/verify_backup_artifacts.py` (75 lines) | Standalone SHA-256 + byte-size manifest verifier (no Docker) | **Reuse as-is** during both export verification and pre-import checks |
| `scripts/migrate_object_store.py` (262 lines) | S3-to-S3 migration preserving **Object Lock `COMPLIANCE`/`GOVERNANCE` retention**, legal holds, and SHA-256 digests; **refuses unlocked destinations** | **Reuse as-is** for migrating SeaweedFS/MinIO-compatible object stores and enforcing lock parity |
| `scripts/backup_full_stack.py` (710 lines) | Covers all 6 DBs + vault/workspace/`.artifact-store`/repo-mirrors with `full_stack_backup_manifest.v1` SHA-256 manifest, dry-run default. **Coupled:** shells out to `compose = ["docker", "compose", "-f", ...]` at **`L222`** and `exec -T` at **`L92-L106` (postgres), `L124-L156` (neo4j), `L270-L274` (object-store/seaweedfs), and `L276-L280` (redis)**. Outputs are **currently plaintext**. | **Refactor transport layer only** (pluggable `direct` vs legacy `compose` executor invoking direct `pg_dump`, `neo4j-admin`, SeaweedFS/tar, `redis-cli --rdb`). **Add envelope encryption** for archive & manifest before v4.0 use. |
| `scripts/run_automated_dr_drill.py` (211 lines) | Compose-coupled destructive drill (`docker compose down -v` under `--execute`) | Retire in Phase 08; replace with non-destructive supervisor VM snapshot/restore wrapper around `run_dr_drill.py` |
| `scripts/export_compliance_bundle.py` | Existing compliance exporter *(uncited in prior draft)* | Audit & reuse for reconciliation/DSAR evidence exports during migration |

### Special Volume & Non-PG Store Handling

| Store / Volume | Location / Anchor | Migration Rule |
|---|---|---|
| Legacy `minio-data` (undeclared) | `deploy/docker-compose.yaml:1507-1508` — deliberately undeclared so pre-migration `COMPLIANCE`-locked objects survive `down -v` | Explicitly detect and export via `scripts/migrate_object_store.py` before switching off v3; **never auto-delete** until reconciliation confirms lock & hold parity |
| `postgres-wal-archive` | `deploy/docker-compose.prod.yaml:317-318` *(not in base `docker-compose.yaml:1503-1513`)* | Export alongside base PG logical dump when present in prod deployments for PITR continuity; archive safely before decommissioning v3 |
| Neo4j `workspace_code_graph` | `services/orchestrator/orchestrator/neo4j_store.py:479-561` (`upsert_workspace_code_graph` / `query_workspace_neighborhood`) — **NOT mirrored in PostgreSQL** (`storage_logicnodes.py` / `storage_missions.py` store only `logicnode` and `mission_knowledge`) | Treat as **non-PG-backed**: either export/restore via `neo4j-admin database dump` (`full-6db` profile) **or** explicitly re-index from commit-pinned workspace Git trees on demand (verify graph queries post-rebuild) |
| Spend reservations & baseline gate | `services/orchestrator/orchestrator/llm_cost_ledger.py:624-652,739-785`, `services/orchestrator/orchestrator/baseline_verification.py:703-762` (`evaluate_preservation_gate` at `L762`) | Drain/resolve all in-flight/ambiguous spend reservations before snapshot; confirm preservation gate passes before switching pointer |

### Idempotent Double-Import & Acceptance Tests

- **Rehearsals required:** Empty, standard, large, and interrupted/resumed upgrades; tampered archive digest; newer-schema archive; and insufficient-disk-space precheck (must all abort without partial activation).
- **Idempotent double-import test:** Importing the exact same verified archive **twice** into the same target data root must be a safe no-op or deterministic upsert — **zero** duplicate retained artifacts, missions, audit entries, or spend charges (enforced by primary/unique keys and idempotency records).
- **Recovery & point-of-no-return (`AUD-40`):** Record explicit **`cutover_committed_at`**. Before `cutover_committed_at` (no new v4 writes), revert the active data pointer to the unchanged v3 snapshot within **`≤ 10 min` rollback RTO**. After `cutover_committed_at`, freeze intake, preserve v4 data, and run a supported reverse export or forward repair. **Never overwrite new work with stale v3 data.**

---

---

## Phase 06 — 20 Language Targets, Browser Pack & Live Quality Evidence

**Entry** • Trusted services (Phase 03) and isolated disposable-guest execution (Phase 04) cooperate end to end via the versioned job contract.

Historical evidence in `docs/IMPLEMENTATION_STATUS.md:41-48` recorded **11 live `PASS` (`tests`)** and **9 `DRY_RUN` (`started_only`)** oracle outcomes on the v3 Docker backend. That history prioritizes test order only; every target requires fresh positive and negative execution evidence on the v4 disposable job VM.

### Work orders

- [ ] **06.1  Replace image names with signed packs.** Each pack declares language, architecture, compiler or interpreter, test harness, version, license, checksums, offline cache and supported validation scope. **Mere-aggregation boundary (`AUD-07`):** enforce strict GPL/LGPL mere aggregation across documented IPC/network/VM boundaries — prohibit static linking of GPL/AGPL code into the Rust supervisor/broker or proprietary desktop UI. **Scope verified against `deploy/sandbox-images/`:** the 12 current Dockerfiles cover **11 languages** (`python`, `node` [JS+TS], `go`, `java`, `kotlin`, `scala`, `php`, `r`, `csharp`, `zig`, `mathematica`) **+ 1 non-language `browser` runner** (`playwright-core` 1.66.1 + `esbuild`, no `npm`/`npx`). **8 of 20 languages have no Dockerfile** and run from pinned upstream images in `rqca_agent.py:139-316` (C/C++, Rust, Haskell, OCaml, Ruby, Julia, MATLAB/Octave). Also resolve the **TS dual-runtime gap** (`denoland/deno` at `L170` vs Node 20 vendored tests/browser-smoke) and pin `nightshift_jobs.py:260` (`node:22-slim`/`python:3.12-slim` currently unpinned). Separate optional pack downloads from application installation. Show size and version and support managed offline import.
  - **Pack Hosting, Size Budget & Local GC Policy (`GAP-29` | `apps/mission-control/electron/updater.ts:15-20`):** GitHub Releases enforces a **2 GiB single-file asset limit**. Host signed packs on **versioned immutable HTTPS object storage + CDN** whenever any pack + cache exceeds **1.8 GiB** (reserving GitHub Releases for the signed manifest index and `< 2 GiB` assets). Support **HTTP Range resumable downloads**, atomic `.part` → SHA-256/signature verify → rename, and optional **content-addressed chunked/delta layers** (shared Debian/`glibc` base layer across packs). Declare `compressed_bytes` and `expanded_bytes` in every pack manifest and UI download prompt. Store packs under `<data-root>\packs\<id>\<version>` with a **default 15 GiB soft quota / configurable cap**: retain at most **`N=2` versions per pack** (active + rollback), pin packs referenced by active missions, and run explicit **LRU GC** (never mid-job; dry-run preview in Settings → Storage).
- [ ] **06.2  Convert all execution consumers.** Route build checks, entrypoint sweeps (`entrypoint_sweep.py`), visual QC (`visual_qc.py`), diagnostics (`tools_diagnostics.py`), workspace tools (`tools_workspace.py`, `tools_types.py`), epic multi-service runs (`epic_orchestrator.py`), merge queue (`merge_queue.py`), baseline checks (`baseline_verification.py`), equivalent-behavior comparisons (`equivalence_execution.py`, `equivalence_contract_runner.py`, `equivalence_drivers.py`), overnight jobs (`nightshift_jobs.py`), testdata vectors (`testdata_agent.py`), browser checks (`workflow_playwright.py`) and delivery artifacts (`delivery_artifacts.py`, `phases_delivery.py`) through the job contract. Keep the preview ticket model and isolate the browser from desktop credentials. Test failure, expiry, cancellation and service discovery.
- [ ] **06.3  Update evidence and exports.** Replace `docker_live` assumptions in producers, consumers and TypeScript displays — including the uncited second gate in `rqca_checks.py:112-151` (`run_typescript_compile_check`), `storage_artifacts.py:666..760` (`mission_runtime_qc.execution_type`), `compliance_dsar.py:257`, `routes/missions_crud.py:598`, `lifecycle.py:366`, `phases_runtime.py:216,248`, `rqca_repair.py:234`, and `RuntimeQcPanel.tsx:14,89`. Record runner, toolchain, scope, input digest, exit code and actual checks (e.g., new `vm_live` value). **Preserve historical `docker_live` DB rows and receipts verbatim** so legacy readers and DSAR exports stay accurate. **GDPR Art. 17 DSAR erasure closure (`AUD-24`):** extend `services/orchestrator/orchestrator/compliance_dsar.py:_erase_redis` (`L701`) to redact/purge matching entries in **Redis Streams (`missions.intake`, `missions.state`, DLQ)**; emit a **signed erasure verification receipt** confirming zero residual hits across PG, Redis, Qdrant, Milvus, Neo4j, object/local store, `dep-cache`, and `refined_ir`; and explicitly disclose **GDPR Art. 17(3)(e)** exemptions whenever `legal_hold=true` retains an object. Generate neutral build instructions and CI files by default. Never delete a customer's Dockerfiles. **Target-OS binary labeling & cross-platform export (`GAP-30`):** Tag every compiled executable artifact receipt with `target_os`/`target_arch` (e.g., `linux/x86_64 ELF`) and surface a clear UI/export notice whenever the Linux Job VM emits a Linux binary on a Windows host. Require `deploy_exporter.py` to emit **portable source + platform-neutral build instructions** (Windows native toolchain commands + optional Linux/CI build commands) as the primary export — never advertise Linux ELF binaries as Windows-runnable `.exe` outputs unless explicitly cross-compiled and verified against a Windows target.

### Sandbox Image Inventory (11 Language + 1 Browser vs. 8 Upstream-Only)

`deploy/docker-compose.yaml:375-452` defines exactly **12** `thefactory/sandbox-*` services matching the 12 directories in `deploy/sandbox-images/`. Those 12 Dockerfiles represent **11 language images** (serving **12 languages** because `node` serves both JavaScript and TypeScript) **+ 1 non-language browser runner**. The remaining **8 of 20 languages** have no Dockerfile and run solely from pinned upstream images in `services/orchestrator/orchestrator/rqca_agent.py:139-316`.

#### A. 12 Existing `deploy/sandbox-images/` Dockerfiles (11 Languages + 1 Browser)

| # | Directory (`deploy/sandbox-images/`) | Language / Role | Current Vendored Toolchain / Harness | Notes for Signed v4 Pack |
|---|---|---|---|---|
| 1 | `python` | Python | `pytest` / `unittest` | Align with `python:3.11-slim` (`rqca_agent.py:139`) |
| 2 | `node` | JavaScript + TypeScript *(2 languages)* | Node 20, `vitest`, `jsdom`, `tsc`, `browser-smoke` | Resolves TS test/typecheck/smoke; see Deno split below |
| 3 | `go` | Go | Go toolchain + pre-warmed `GOCACHE` | Align with `golang:1.22-bookworm` (`rqca_agent.py:147`) |
| 4 | `java` | Java | Temurin 21 JDK + JUnit 5 | Align with `eclipse-temurin:21-jdk` (`rqca_agent.py:149`) |
| 5 | `kotlin` | Kotlin | Kotlin 2.4.20 + JUnit *(also base runtime)* | Flagged in `_UNOFFICIAL_IMAGE_LANGUAGES` (`rqca_agent.py:318`) |
| 6 | `scala` | Scala | ScalaTest 3.2.19 | Flagged in `_UNOFFICIAL_IMAGE_LANGUAGES` (`rqca_agent.py:318`) |
| 7 | `php` | PHP | PHP 8.3 CLI + PHPUnit 11.5.39 | Align with `php:8.3-cli` (`rqca_agent.py:142`) |
| 8 | `r` | R | R 4.4.1 + `testthat` | Align with `r-base:4.4.1` (`rqca_agent.py:143`) |
| 9 | `csharp` | C# | .NET 10 + xUnit 2.9.3 *(also base runtime)* | `/opt/factory/run-program` launcher (`rqca_agent.py:312-316`) |
| 10 | `zig` | Zig | Zig 0.13.0 *(also base runtime)* | Flagged in `_UNOFFICIAL_IMAGE_LANGUAGES` (`rqca_agent.py:318`) |
| 11 | `mathematica` | Mathematica *(subset)* | Mathics3 *(also base runtime)* | Label `verified_scope: wolfram-language-subset` (`rqca_agent.py:298-303`) |
| 12 | `browser` | **Non-language browser runner** | `playwright-core` 1.66.1 + `esbuild`, Chromium, `/opt/factory/visual-qc`, `/opt/factory/workflow-replay` | `npm`/`npx` deliberately removed; also serves frontend checks in `epic_orchestrator.py:730` |

#### B. 8 Upstream-Only Languages (No Dockerfile in `deploy/sandbox-images/`)

| # | Language | Pinned Upstream Image (`rqca_agent.py:139-316`) | Current Harness / Scope | v4 Pack Action |
|---|---|---|---|---|
| 13 | C | `gcc:13-bookworm` (`L145,L213`) | `gcc -Wall -Wextra` compile + exec | New signed C/C++ pack + offline fixture |
| 14 | C++ | `gcc:13-bookworm` (`L145,L226,L241`) | `g++ -std=c++20 -Wall -Wextra` compile + exec | Shared C/C++ pack (`cpp`/`c++` keys) |
| 15 | Rust | `rust:1.78-slim-bookworm` (`L146,L256`) | `rustc` compile + exec | New signed Rust pack + offline crate cache policy |
| 16 | Haskell | `haskell:9.6-slim` (`L148,L272`) | `ghc` compile + exec | New signed Haskell pack |
| 17 | OCaml | `ocaml/opam:debian-12-ocaml-5.1` (`L199`) | `ocamlc` compile + exec (`_UNOFFICIAL_IMAGE_LANGUAGES`) | New signed OCaml pack |
| 18 | Ruby | `ruby:3.3-slim` (`L141,L176`) | `ruby` / `minitest` | New signed Ruby pack |
| 19 | Julia | `julia:1.10` (`L144,L192`) | `julia` / `Test` | New signed Julia pack (`JULIA_DEPOT_PATH=/tmp/.julia`) |
| 20 | MATLAB *(subset)* | `gnuoctave/octave:9.2.0` (`L291`) | GNU Octave (`runtime_substitute: octave`) | Label `verified_scope: matlab-subset` (`rqca_agent.py:295-296`) |

*Arithmetic check:* **11 language Dockerfiles** (serving 12 languages via `node` = JS + TS) + **8 upstream-only languages** = **20 language targets**, plus **1 non-language `browser` runner** = **21 signed v4 packs** (or 20 language packs + 1 browser pack). Note that `scripts/verify_sandbox_images.py` currently has 13 cases covering **11 of 12** images — it excludes `browser` and all 8 upstream-only languages and must be expanded to cover all 20 targets + browser.

### Runtime Pinning & Dual-Runtime Resolutions

1. **TypeScript Deno-vs-Node dual-runtime split (`rqca_agent.py:170` vs. `L336-L344`):** `_LANGUAGE_RUNTIMES["typescript"]` executes single-file probes with `denoland/deno:latest@sha256:b429777...` (`deno run --quiet --sloppy-imports`), whereas `_VENDORED_TEST_RUNTIMES["typescript"]` (`L336-L339`) and `_BROWSER_SMOKE_IMAGE` (`L344`) use `thefactory/sandbox-test-node:1` (Node 20 + `vitest` + `tsc`). Before locking the v4 TypeScript pack, either standardize TS execution/tests on Node 20 (plus an explicit `deno` capability flag if Deno APIs are required) or declare two distinct pack entries with explicit selection rules and receipts.
2. **Unpinned Night Shift images (`services/orchestrator/orchestrator/nightshift_jobs.py:260`):** `nightshift_jobs.py:260` passes unpinned `"node:22-slim"` and defaults `sandbox_python_image` to `"python:3.12-slim"`, neither of which exists in `rqca_agent.py:_PINNED_OFFICIAL_IMAGE_DIGESTS` (`node:20-slim` at `L140`, `python:3.11-slim` at `L139`). Replace both with approved v4 pack IDs and pinned digests, keeping Night Shift syntax trials aligned with the mission's target runtime version.
3. **Legacy Compose drift & runtime downgrade:** Before porting multi-service execution in Phase 04/06, reconcile or retire `rqca_sandbox_commands.py:519-591` (emits `memswap_limit` rejected by `sandbox_validators.py:345`, `pids_limit: 64` vs `256`, omits `/tmp` `exec` and `seccomp`, and uses `rqca_internal` instead of `epic_internal` reaped by `sandbox_runner.py:174`) and fix `sandbox_runner_compose.py:121-123` (validates `_effective_runtime` then discards it before `L155-L158`).
4. **Pillar 5 alignment (`tree-sitter` + `sandbox.diagnostics` — `GAP-31`):** Explicitly pin and bundle the chosen `tree-sitter` grammar wheel (`tree_sitter_language_pack` or individual pinned wheels, currently lazily imported with no `pyproject.toml`/`requirements*.txt` declaration in `services/orchestrator/orchestrator/indexer_treesitter.py:207,217`) inside the Trusted VM Python runtime. Document **`mathematica`** as structural/regex-only until a grammar is added (`indexer_treesitter.py:47-67`), and regenerate `docs/LANGUAGE_MATURITY.md` (`L29-L35`) so `r`, `julia`, `haskell`, `ocaml`, and `matlab` match live grammar support. Update each v4 pack manifest to declare its **`diagnostic_cmd`** capability (closing or explicitly marking `unsupported` the 6 current `noop` languages in `services/orchestrator/orchestrator/tools_diagnostics.py:42-54,127-162`: `r`, `julia`, `kotlin`, `scala`, `matlab`, `mathematica`).

### Consumer Conversion Checklist (All Execution Callers)

Route every caller below through the Phase 04 job contract (`services/orchestrator/orchestrator/sandbox_exec.py` single entry) with zero direct `docker` CLI, `docker_bin`, or socket assumptions:

- [ ] `services/orchestrator/orchestrator/entrypoint_sweep.py` (`L21,243`) — entrypoint execution sweep
- [ ] `services/orchestrator/orchestrator/visual_qc.py` (`L27,261`) — headless Chromium visual QC via `browser` pack
- [ ] `services/orchestrator/orchestrator/tools_diagnostics.py` (`L335-L340`) — agent diagnostic execution
- [ ] `services/orchestrator/orchestrator/tools_workspace.py` (`L443-L447,493-L497`) — agent workspace command execution
- [ ] `services/orchestrator/orchestrator/tools_types.py` (`L15`) — replace `_DEFAULT_WORKSPACE_IMAGE` with default pack ID
- [ ] `services/orchestrator/orchestrator/agent_tools.py` (`L29`) — tool export wiring
- [ ] `services/orchestrator/orchestrator/epic_orchestrator.py` (`L57,758,771`) — **only caller** of `run_compose_spec_in_sandbox`; port to multi-service disposable job VM (up to 6 services × 512 MB = 3 GiB RAM, internal DNS, zero egress)
- [ ] `services/orchestrator/orchestrator/merge_queue.py` (`L255`) — pre-merge verification run
- [ ] `services/orchestrator/orchestrator/baseline_verification.py` (`L19,369,613,773`) — baseline capture & `evaluate_preservation_gate` (`L762`)
- [ ] `services/orchestrator/orchestrator/equivalence_execution.py` (`L142-L149`) — replace `check_docker_available(docker_bin)` gate with runner capability probe
- [ ] `services/orchestrator/orchestrator/equivalence_contract_runner.py` (688 lines) — differential contract runner
- [ ] `services/orchestrator/orchestrator/equivalence_drivers.py` (566 lines) — per-language harness drivers
- [ ] `services/orchestrator/orchestrator/nightshift_jobs.py` (`L28,260-L264`) — replace unpinned `node:22-slim`/`python:3.12-slim` and `docker_bin`
- [ ] `services/orchestrator/orchestrator/testdata_agent.py` (`L234-L237`) — synthetic testdata vector execution
- [ ] `services/orchestrator/orchestrator/workflow_playwright.py` — isolated browser replay via `browser` pack (keep preview ticket model; zero desktop credentials)
- [ ] `services/orchestrator/orchestrator/mission_flow_v2/delivery_artifacts.py` (`L509,587`) — delivery verification artifact builders
- [ ] `services/orchestrator/orchestrator/mission_flow_v2/phases_delivery.py` (`L319`) — delivery phase execution check
- [ ] *(Companion updates)* `services/orchestrator/orchestrator/mission_flow_v2/runtime_qc_helpers.py` (`L311-L350`), `services/orchestrator/orchestrator/mission_flow_v2/delivery_docs_and_exports.py` (`L146-L205`), `services/orchestrator/orchestrator/deploy_exporter.py` (`L668-L791`, neutral default build/CI output; never delete customer Dockerfiles), and `services/orchestrator/orchestrator/repo_rules_ingestor.py` (`L47`).

### `docker_live` → `vm_live` Evidence & Legacy Preservation Checklist

Introduce `execution_type = "vm_live"` for all newly executed v4 disposable-guest checks while **preserving every historical PostgreSQL `mission_runtime_qc.execution_type = "docker_live"` row, receipt, and DSAR export verbatim**. Do not backfill or rewrite historical rows.

| File | Location | Required Change |
|---|---|---|
| `services/orchestrator/orchestrator/rqca_checks.py` | **Gate 1:** `L49-L78` (`_maybe_browser_smoke`) | Replace `_check_docker_available` (`L49`) and `!= "docker_live"` (`L72`) with runner capability probe & live-VM check (`"vm_live"`; keep `"docker_live"` read-only for legacy replay) |
| `services/orchestrator/orchestrator/rqca_checks.py` | **Gate 2 (previously uncited):** `L112-L151` (`run_typescript_compile_check`) | Replace `_check_docker_available` (`L113`, `"docker_unavailable"` `L114`) and `!= "docker_live"` (`L146`) with runner capability probe & `"vm_live"` check |
| `services/orchestrator/orchestrator/rqca_report_builders.py` | `L439` (`_timeout_report`) | Emit `"execution_type": "vm_live"` (include runner ID, pack digest, scope, input digest, exit code) |
| `services/orchestrator/orchestrator/storage_artifacts.py` | `L666,686,703,730,760` (`mission_runtime_qc.execution_type`) | Accept both `"vm_live"` (new writes) and `"docker_live"` (historical reads) without schema breakage or silent coercion |
| `services/orchestrator/orchestrator/compliance_dsar.py` | `L257` | Export stored `execution_type` verbatim (`"docker_live"` for v3 history, `"vm_live"` for v4) |
| `services/orchestrator/orchestrator/routes/missions_crud.py` | `L598` | Allow `"vm_live"` and historical `"docker_live"` in serialized mission QC payloads |
| `services/orchestrator/orchestrator/mission_flow_v2/lifecycle.py` | `L366` | Recognize `"vm_live"` alongside legacy `"docker_live"` in lifecycle gating |
| `services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py` | `L216,248` | Gate runtime QC phase on live VM execution (`"vm_live"`) |
| `services/orchestrator/orchestrator/rqca_repair.py` | `L234` | Recognize `"vm_live"` when triggering repair loops |
| `apps/mission-control/app/lib/types/analysis.ts` | `L258` | Widen union to `"vm_live" \| "docker_live" \| "dry_run" \| "skipped" \| string` |
| `apps/mission-control/app/(shell)/missions/detail/panels/intelligence/RuntimeQcPanel.tsx` | `L14,89` | Render `execution_type` verbatim (displaying `"vm_live"` for v4 runs and preserving `"docker_live"` label for legacy records) |
| `apps/mission-control/app/lib/requirement-receipts.test.ts` | `L67,286,367` | Add `"vm_live"` test cases and keep legacy `"docker_live"` deserialization tests |

### 4-Wave Positive / Negative Execution Matrix (20 Targets + Browser)

| Wave | Targets | Positive Live Fixture | Negative Live Fixture | Required Additional Proof |
|---|---|---|---|---|
| **A** | Python, JavaScript, TypeScript, Go + `browser` | Passing app/unit test suite (`pytest`, `vitest`, `tsc`, `go test`) + headless Chromium `visual-qc` / `workflow-replay` screenshot & assertion | Failing test / compile error + broken DOM selector blocking delivery | Repair an existing app, run a browser check isolated from desktop credentials, and compare a Python-to-Go port with both programs executed. Resolve TS Deno-vs-Node choice. |
| **B** | C#, Java, Kotlin, Scala, PHP, Ruby | Multi-file build + real framework test (`xUnit`, `JUnit 5`, `kotlin-test`/`JUnit`, `ScalaTest`, `PHPUnit`, `minitest`) from approved offline cache | Broken compile/syntax or failing framework assertion exiting non-zero | Verify zero network egress during test execution; validate offline cache digest. |
| **C** | C, C++, Rust, Zig, Haskell, OCaml | Compile, link, and execute binary returning expected stdout/exit 0 | (1) Broken compile/link AND (2) valid build producing an incorrect result | Confirm `/tmp` `exec` parity, zero swap, `ulimit` (`nofile`/`nproc`), bounded 4 MiB output cap, and explicit **`linux/x86_64 ELF`** target-OS labeling (`GAP-30`). |
| **D** | R, Julia, MATLAB *(Octave subset)*, Mathematica *(Mathics3 subset)* | Numerical fixture passing within documented tolerance (`testthat`, `Test`, Octave, Mathics3) | Tolerance violation / `Syntax::` failure (`rqca_agent.py:302`) | Label subset, alternative runtime (`octave`, `mathics`), and licensing limits precisely in receipts and UI. |

**Pass** • At least one positive and one negative live execution case per supported target (**≥ 40 language cases + browser positive/negative**). Record missing capabilities as `blocked`. No full-parity claim until all 20 targets + browser meet their published scope. **Recovery** • Withdraw only the failed signed pack and preserve the last verified pack version.

---

## Phase 07 — Single Signed Windows Installer, Upgrades & Maintenance

**Entry** • Data migration/recovery (Phase 05) and mission/language parity (Phase 06) proven.

Retain the existing NSIS installer (`electron-builder`) for the first release candidate. Keep Electron until measurements justify replacing it. Microsoft Store distribution remains a separate qualification decision.

> **NSIS vs MSIX Tradeoff Decision (`AUD-12`).** v4.0 RC retains **NSIS (`electron-builder`)** because bundling/registering an optional elevated Windows Service (`AD-2B`), managing persistent VHDX/data-disk paths outside MSIX VFS virtualization, and supporting `perMachine` custom-path enterprise deployments (`/S /allusers /D=`) are simpler and lower-risk under NSIS than packaged MSIX. Revisit **MSIX + Sparse Package / External Location** if a Microsoft Store listing without EXE/MSI hosting, automatic differential updates, or zero-footprint app-container identity becomes a mandatory GA requirement.

### Work orders

- [ ] **07.1  Build a complete package.** Bundle the desktop, required runtime, broker, minimal verified guest disks, interpreter, first supported toolchain, schemas and recovery utility. Exclude old Compose manifests, development secrets and Docker setup pages. Fail packaging on a missing component, unexpected binary, invalid signature or mismatched digest. Store release/pack signing keys in **HSM / cloud KMS / Azure Trusted Signing (Artifact Signing)** (deprecate `NoEncryption()` in `shared_runtime/crypto_signing.py:57` outside test fixtures), maintain offline root/intermediate vs release/pack key hierarchy with **annual rotation** and dual-trust overlap, and apply **RFC 3161 timestamping on ALL signed artifacts** (PE binaries, manifests, VHDX/rootfs, language packs, and compliance bundles — `AUD-05`).
- [ ] **07.2  Make first use predictable.** Before changing the machine, show edition (rejecting **ARM64** pre-download per `AUD-31`), hardware, policy, Defender/Dev Drive guidance (never silently disabling AV or excluding untrusted Job VM outputs — `AUD-02`), and free-space results. Explain any required Windows feature (`HypervisorPlatform`/`VirtualMachinePlatform`), UAC prompt and restart (`3010`). Preserve progress through reboot via a **signed/tamper-safe per-SID `RunOnce` resume token** cleared on cancel/complete/uninstall (`AUD-13`). Use a guided key entry or supported local provider, disclose where code travels, set a cap and run a small local verification before any billable call. **Enterprise proxy & custom root CA trust (`GAP-34`):** honor WinHTTP/PAC proxy settings (`HTTPS_PROXY`/`HTTP_PROXY`/`NO_PROXY`, authenticated proxy prompt where required) and Windows Root Certificate Store trust across Electron/`updater.ts` (`session.defaultSession.setProxy` + OS CA trust), Rust downloader (`rustls-platform-verifier`), and opt-in PEM CA export into the **Trusted VM** (`SSL_CERT_FILE`/`REQUESTS_CA_BUNDLE`/`NODE_EXTRA_CA_CERTS`, matching `dependency_provisioner_unpack.py:33-39`) — **never** into zero-egress **Job VMs** and **never** disabling TLS verification (`rejectUnauthorized: false` prohibited); emit distinct actionable errors for `407` proxy auth, untrusted MITM root CA, and DNS/firewall blocks. Meet **WCAG 2.1 AA / EN 301 549 Clause 11 & `en`/`es`/`fr`/`ar` RTL gate (`AUD-15`)** across `setup-wizard.html`, `starting.html`, prerequisite/UAC/reboot-resume screens, `RuntimeEnginePanel.tsx`, and NSIS MUI language tables (see gate below).
- [ ] **07.3  Protect upgrades.** Start with signed manual updates, the current product model. Validate publisher, **signed CRL/JSON revocation blocklist**, **monotonic anti-rollback versioning**, release manifest, and schema compatibility before staging a side-by-side update (`AUD-05`), honoring the corporate proxy/CA contract (`GAP-34`). Detect any colliding **HKCU↔HKLM** install (`v3.1.1` `perMachine: false` → `v4.0` `perMachine: true` or vice versa), warn before duplicate installation, preserve shared data via Phase 05 migration, and remove the superseded install only after reconciliation succeeds (`AUD-30`). Test **Mark-of-the-Web (MotW / `Zone.Identifier`)** browser download behavior and **`v3.1.1 NotSigned → v4.0 Signed`** publisher-change in-place upgrade (`AUD-11`). Preserve user data, check readiness after switching and fall back only when data compatibility permits. Document the security update process.
- [ ] **07.4  Replace maintenance commands.** Use **Windows Restart Manager (`RmStartSession`/`WM_QUERYENDSESSION`)** / graceful-shutdown checks before replacing binaries or removing VMs (`AUD-13`). Stop owned services, remove owned registrations and dispose of the correct VM resources. **VHDX lifecycle, quota & compaction policy (`GAP-33`):** enforce explicit virtual size caps (Trusted VM data disk default **40 GiB**, configurable; Job VM ephemeral scratch disk **10–20 GiB**, destroyed per job — never compacted), configure periodic guest **`fstrim`** (or `discard`), expose **"Reclaim Disk Space"** (`Optimize-VHD -Mode Full` / `diskpart compact vdisk` for Hyper-V, or equivalent sparse-punch for WHPX) requiring clean stop + backup check, enforce **two-tier host free-space guards** (**warn at `10 GiB` free**, **pause new Job VMs / WAL-intensive missions at `5 GiB` free**, before the `< 2 GiB` critical alert at `09.1`), and document moving the data disk off `C:` (separate NTFS/Dev Drive volume). Preserve user data on silent uninstall. Offer an explicit separate erase action subject to retention rules. Do not uninstall Docker, Windows features or another product’s VM.

### NSIS Payload Budget & Delivery Modes (`GAP-32`)

**Hard Gate: Single NSIS `.exe` ≤ `1.80 GiB` compressed** (headroom below NSIS 32-bit internal ~2 GiB archive ceiling):

| Bundled Core Component | CI Size Cap | Notes |
|---|---:|---|
| Electron + standalone Next.js UI | `≤ 260 MB` | Host desktop shell |
| Rust `supervisor` / `broker` + recovery utility | `≤ 60 MB` | Native x64 binaries |
| Trusted VM kernel + minimal `glibc` base rootfs | `≤ 400 MB` | Direct-boot kernel + Debian/Ubuntu slim |
| `company-lite` data-plane binaries | `≤ 450 MB` | Postgres 16, Redis/Valkey, Qdrant, PgBouncer |
| Python runtime + pinned wheels | `≤ 300 MB` | Includes `tree-sitter` wheel (`GAP-31`) |
| Schemas, UI & static assets | `≤ 80 MB` | Zero Compose/Docker files |
| **Core EXE Total Target** | **`≤ 1.55 GiB`** | **Headroom below `1.80 GiB` gate / `2.00 GiB` NSIS limit** |

- Do **not** embed language or browser packs inside the NSIS EXE. Ship two modes: **(a) Standard Online Installer** (Core EXE `≤ 1.80 GiB` + opt-in post-install pack download per `GAP-29`) and **(b) Enterprise Offline Sidecar Bundle** (same Core EXE + signed sibling `packs\*.tfpack` + manifest + SHA-256 sums; evaluate Inno Setup/MSI external-CAB only if single-file offline packaging `> 2 GiB` is ever required).

### File-Level Packaging, Installer & Maintenance Changes

| File | Current Audited Behavior & Bugs | Required v4 Change |
|---|---|---|
| `apps/mission-control/build/installer.nsh` (297 lines) | Hardcodes Docker Desktop prereq page (`L45-L129`). `FactoryDockerState` (`L87-L94`) dead branch (`L112-L113`). **ARP bug (`L150-L152`, `AUD-14`):** deletes `HKLM\...\Uninstall\${UNINSTALL_APP_KEY}` whenever `$PROGRAMFILES64\${PRODUCT_NAME}\${APP_EXECUTABLE_FILENAME}` is absent, breaking custom-path installs. **Desktop shortcut bug (`L141-L147`, `AUD-41`):** creates both app and `Uninstall` `.lnk` in **both** `$DESKTOP` and `$PROFILE\Desktop`. **Purge bug (`L244-L263`):** leaves `%LOCALAPPDATA%\theFactory\Engine` orphaned. `nsDialogs` pages (`L45-L85,L189-L215`) English-only without explicit `WS_GROUP`/`TABSTOP` & radio descriptions (`L199,L204`, `AUD-15`). | Replace Docker prereq page with Windows edition / firmware virt / `HypervisorPlatform`+`VirtualMachinePlatform` vs HCS vs `WHPX` / disk-space preflight. Fix `L150-L152` ARP check (`$installMode != "all"` + own `InstallLocation`). Remove Desktop `Uninstall ${SHORTCUT_NAME}.lnk` & deduplicate `$DESKTOP` vs `$PROFILE\Desktop`. Remove dead `FactoryDockerState` logic. Update `purge` to clean owned roots (incl. legacy `%LOCALAPPDATA%\theFactory\Engine` when marker matches) while keeping `/S` uninstall non-destructive. Add NSIS MUI language tables & `WS_GROUP`/`TABSTOP` accessibility (or document English-only installer exception). |
| `apps/mission-control/package.json:33,42-95` | `extraResources` (`L42-L58`) bundles `../../deploy` (incl. Compose files), `.env.example`, and `dist/maintenance` — no guest disks or Rust supervisor/broker. `copyright` (`L33`, `AUD-32`) says `"Copyright © 2026 Kevin Herrera"`. `win.signtoolOptions` (`L68-L71`) sets only `publisherName: "Kevin Herrera"` with **no signing cert configuration**. `nsis` (`L74-L92`) sets `"perMachine": false` (`L89`), `"allowElevation": true` (`L90`), `"runAfterFinish": true` (`AUD-42`), `"warningsAsErrors": true` (`L91`). Scripts (`L15-L17`) set `NEXT_BUILD_TARGET=docker`. | Resolve `AD-2` privilege model (`perMachine: true` in `%ProgramFiles%` for elevated broker or WHPX user-mode VMM). Remove Compose/Docker assets; bundle verified guest images, Rust supervisor/broker, Python runtime, schemas, and recovery utility. Update copyright year (`L33`) to **`2026–2027`**. Add **Azure Trusted Signing** or OV/EV HSM signing + RFC 3161 config (`AUD-05`, `AUD-11`), matching ARP `Publisher` == cert Subject (`AUD-12`). Verify `FactoryStartApp` / `runAfterFinish` spawns **zero Electron UI processes under `/S`** (`L159-L166`, `AUD-42`). Rename `NEXT_BUILD_TARGET` once Phase 08B aligns. |
| `apps/mission-control/scripts/build-electron.mjs:139-148` | Copies only `maintenance.js` and `factory-stack.js` into `dist/maintenance` (run outside `app.asar` via `ELECTRON_RUN_AS_NODE=1`). | Replace `factory-stack.js` bundle dependency with the v4 Rust supervisor/broker maintenance client (or typed IPC/CLI bridge); verify `dist/maintenance` contains zero Docker/WSL code and passes digest manifest check during packaging. |
| `apps/mission-control/electron/updater.ts` (328 lines) | Read-only GitHub release check + `verifyReleaseSha256` only. No auto-update, **no Authenticode/PE signature verification**, **no release-manifest validation**, and **no DB schema compatibility check**. | Retain signed manual updates for RC. Before staging a side-by-side update, validate (1) Authenticode / PE publisher signature, (2) signed immutable release manifest & component digests, and (3) DB/data schema range compatibility. Perform post-switch readiness check; allow rollback only when schema compatibility permits. |
| `apps/mission-control/electron/maintenance.ts:62-152` | Contains `dockerRunner` (`L62-L73`), `describe()` (`L76-L87`), `runMaintenance()` (`L89-L138`), and `wslDockerRunner` (`L140-L152`). **Bug:** passes raw Windows `deployDir`/`envPath` to `wslDockerInvocation` (`L120-L125,L140-L152`) without `windowsPathToWslMount()` or ownership-marker validation. | Replace `dockerRunner` and `wslDockerRunner` with installation-ID-scoped supervisor/broker teardown commands (`stop`, `unregister`, `dispose-owned-vms`). Preserve user data on silent uninstall; gate explicit `purge` on retention/legal-hold flags. Never touch Docker Desktop, WSL distributions, Windows optional features, or foreign VMs. |

*(Companion files to clean in Phase 07: `apps/mission-control/electron/setup-wizard.html:122`, `apps/mission-control/electron/starting.html`, `apps/mission-control/electron/diagnostics.ts`, `apps/mission-control/electron/preload.ts:71-79` → `apps/mission-control/app/lib/electron-bridge.ts`, `apps/mission-control/app/(shell)/settings/components/RuntimeEnginePanel.tsx`, `apps/mission-control/app/(shell)/settings/page.tsx:503-509`, `apps/mission-control/app/(shell)/databases/page.tsx:240,253,324`, `apps/mission-control/app/lib/i18n-slices/nightshift-runtime.ts:31,66,101,136` — **update stale `"~2.7 GB"` / `"~5.4 GB"` / `"~2.6 GB"` idle RAM copy across all 4 locales (`en`/`es`/`fr`/`ar`) to Phase `01.4` measured RSS values (`AUD-32`)** — and `apps/mission-control/app/lib/api/http.ts:63,359,408`.)*

### Installer Exit-Code & Enterprise Silent Deployment Contract (`AUD-13`, `AUD-14`, `AUD-42`)

| Scenario / Flag | Contract / Exit Code | Notes |
|---|---|---|
| Interactive or `/S` success | **`0`** | Zero spawned Electron UI processes after `/S` install completes (`runAfterFinish` / `FactoryStartApp` suppressed — `AUD-42`) |
| Feature enablement requires reboot | **`3010`** (`ERROR_SUCCESS_REBOOT_REQUIRED`) | Propagated from DISM/CBS (`HypervisorPlatform` / `VirtualMachinePlatform`); **never force reboot in `/S`** (`1641` interactive-only if consented) |
| Failure (preflight / ACL / corrupt) | **`1`** or documented non-zero | Never return `0` on failure; emit structured redacted log |
| Silent uninstall (`/S`) | **`0`** (data-preserving) | Uses Restart Manager (`RmStartSession`/`WM_QUERYENDSESSION`) before removing files; never deletes user data unless explicit `purge` |
| Enterprise install scope & path | **`/S /allusers`** or **`/S /currentuser`**, unquoted trailing **`/D=<abs_path>`** | Fix `installer.nsh:150-152` custom-path ARP deletion bug; validate **`winget`** (`InstallerType: nullsoft`, stable `appId`, immutable `artifactName`) and **Intune `.intunewin` / SCCM** detection rule (`DisplayVersion` + stable `appId`) |

### Air-Gapped Offline Bundle & Import Contract (`GAP-35`)

- **Portable bundle layout (`thefactory-offline-<ver>-x64\` `(proposed)`):** Core installer `.exe`, signed `packs\*.tfpack`, optional `deps\` offline cache snapshot, signed `release-manifest.json`, **bundled timestamped CRL/revocation snapshot**, `THIRD_PARTY_NOTICES.txt` + GPL source-offer metadata, and `SHA256SUMS` + detached signature.
- **Import commands:** Support both UI import (**Settings → Offline Bundle**) and silent CLI (`theFactory.exe --import-offline-bundle <path> --verify-only|--apply`).
- **Air-gapped CRL staleness policy:** Accept the bundled CRL + offline RFC 3161 timestamps up to the configured max age; **warn rather than brick** when online OCSP/CRL endpoints are unreachable, while **never** bypassing signature or SHA-256 digest checks.

### Accessibility & Localization Acceptance Gate (`AUD-15` · WCAG 2.1 AA / EN 301 549 Cl. 11)

- **Target surfaces & concrete defects to fix:**
  1. `apps/mission-control/electron/setup-wizard.html`: replace hardcoded `<html lang="en">` with `en`/`es`/`fr`/`ar` + `dir="rtl"`, add `:focus-visible`, `forced-colors: active`, and `aria-describedby` on disabled `Continue` (`L121`).
  2. `apps/mission-control/electron/starting.html`: replace hardcoded `lang="en"`, replace color/border-only `li .mark` status (`L19-L24,L68-L73`) with text/icon cues, add `tabindex="0"` to scrollable `<pre id="log">` (`L53`), and add `forced-colors: active`.
  3. `apps/mission-control/app/(shell)/settings/components/RuntimeEnginePanel.tsx`: localize hardcoded English bypassing `tn(...)` (`L118,L122,L134,L148,L152,L195-L210`).
  4. `apps/mission-control/build/installer.nsh`: add NSIS MUI language tables (or documented English-only installer exception) and explicit `WS_GROUP`/`TABSTOP` + accessible radio descriptions (`L199,L204`).
- **Verification required:** **Narrator / UIA**, keyboard-only navigation, **Windows High Contrast (`forced-colors: active`)**, **125% / 150% / 200% DPI** scaling, RTL layout (`ar`), and **`@axe-core/playwright`** (`apps/mission-control/package.json:145`) with **zero critical/serious violations**.

### Microsoft Store EXE/MSI Submission Checklist (Policies `10.2` / `10.3`)

- [ ] **Standalone installer (Policy `10.3`):** Self-contained signed EXE (NSIS) or MSI package — zero silent dependency auto-downloads (Docker, WSL, Python, Node.js, or compilers); deferred language packs strictly opt-in post-install.
- [ ] **Silent & ARP contract (`AUD-12`, `AUD-14`, `AUD-42`):** Verified `/S /allusers` and `/S /currentuser` + trailing `/D=<abs_path>`, exit codes (`0`, **`3010`**, non-zero), zero spawned UI processes under `/S`, data-preserving silent uninstall, and full ARP metadata (`DisplayName`, `DisplayVersion`, **`Publisher` == Authenticode cert Subject CN/O**, `InstallLocation`, **`EstimatedSize`**, `UninstallString`, **`QuietUninstallString`**).
- [ ] **Trusted PE signatures & SmartScreen (`AUD-05`, `AUD-11`):** Authenticode PE signing via **Azure Trusted Signing (Artifact Signing)** or **OV/EV HSM cert** + **RFC 3161 timestamping on ALL signed artifacts** (PE, manifests, VHDX/rootfs, language packs, compliance bundles). **Post-2024 rule:** EV certs do **not** bypass SmartScreen instantly — plan SmartScreen reputation ramp-up. Verify **Mark-of-the-Web (MotW / `Zone.Identifier`)** browser download and **`v3.1.1 NotSigned → v4.0 Signed`** in-place upgrade.
- [ ] **Immutable versioned HTTPS URL:** Package hosted at a stable, versioned, immutable HTTPS download URL matching the Store manifest digest.
- [ ] **Prerequisite & optional download disclosure:** Clearly state Windows 11 x64 edition/hardware virtualization requirements (`HypervisorPlatform`/`VirtualMachinePlatform`, HCS/`WHPX` Home status, **ARM64 out-of-scope**), any UAC/reboot prompt (`3010`), and sizes/versions of deferred language packs prior to download.
- [ ] **Store policy `10.2` / `10.3` & offline verification:** Confirm installer completes with network disconnected, exposes no credentials/private repo content in diagnostics, and meets [Microsoft MSI/EXE app package requirements](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msi/app-package-requirements).

**Pass** • Interactive and silent installs succeed on clean machines with zero external dev tools. Offline install, online provider selection, deferred pack import, reboot persistence, repair, upgrade, offline launch, and non-destructive uninstall all pass. **Recovery** • Retain a known-good signed package and compatible snapshot; halt rollout on failed repair, lost settings, orphaned VMs, or unapproved downloads.

---

## Phase 08 — Docker Retirement Split into `08A` (Shipped Product) & `08B` (CI/OCI/Helm)

**Entry** • Installable release candidate (Phase 07) passes smoke checks.

Do not retire any existing check until its replacement produces equivalent verified evidence on the same candidate build.

> **Decision gate — `08A` vs. `08B` scope split**
> - **`08A` (Mandatory for v4.0 GA):** Zero Docker, Compose, Moby, WSL, or container-socket dependencies in the **shipped Windows product**, installer, runtime supervisor/broker, maintenance helper, Electron client, and generated default project templates.
> - **`08B` (Owner-gated decision):** Whether to **also** remove Docker/OCI from **internal Linux CI artifact builders and optional server/K8s deployments** (`docker-build`, `publish-images`, `dr-drill.yml`'s `services.postgres`, `dast.yml`'s `zaproxy/action-baseline`, `qualification.yml`, `NEXT_BUILD_TARGET: docker`, and 18 Helm/K8s files). Removing OCI from Linux CI delivers zero Windows customer benefit unless Linux/K8s/Helm deployments are also being retired.
> - **Disposition of Dedicated-Agent / Dedicated-Manager Topologies (`GAP-37`):**
>   - **`full-dedicated-agents` (37 `agent-*` processes in `deploy/docker-compose.full-dedicated-agents.yaml`):** **Retire from v4 desktop (`08A`)**; serve all 70 registry roles via the condensed 4-pod worker model (`CONDENSED_POD_AGENT_IDS`, matching `deploy/docker-compose.yaml` default). Retain the Compose file only under `08B` (frozen v3 reference / Linux server optional) or archive to `deploy/legacy/` `(proposed)` upon `08A` completion.
>   - **4 Dedicated Manager Workers (`pod-{a,b,c,d}-dedicated-mgr-worker`, `+2.00 GB`):** Support solely as an **optional `32 GB+` supervised-process profile** (`full-6db` / `dedicated-mgr` config flag, disabled by default on 16 GB `company-lite`). Update `Makefile:28-38` so `make up` no longer defaults to `full-dedicated-agents`.

### Work orders

- [ ] **08.1  Replace build and release checks.** Build Windows artifacts and guest disks using native tools, locked packages (`cargo build --locked`, `pip install --require-hashes`, `npm ci` — `AUD-34`), and reproducible manifests (double-build SHA-256 equality check — `AUD-18`). Test the installed stack on disposable, **`--ephemeral`** virtualization-capable runners (`AUD-09`). Replace container scans with **concrete scanners (`AUD-46`)**: **`trivy rootfs`**, **`cargo-deny`/`cargo-audit`**, **`pip-audit`**, **`npm audit --omit=dev`**, and **`gitleaks`**, with **max 30-day waiver expiry** (auto-fails CI after expiry) and CVE SLAs (**`CRITICAL ≤ 7d`, `HIGH ≤ 30d`, `MEDIUM ≤ 90d`**). Emit signed dual **SPDX 2.3+ (or 3.0) and CycloneDX 1.6 JSON** SBOMs per artifact — Windows binaries, Rust crates (**`cargo-auditable`** + `Cargo.lock`), Python wheels, Node/Electron/Chromium, **guest OS packages + Linux kernel**, and all **21 language/browser packs** — paired with signed **VEX** statements and a CI allowlist/denylist license policy gate (`AUD-18`). Enforce **SLSA v1.0 Build L2 minimum (target L3 ephemeral isolated builders)**: eliminate the private-repo provenance skip (`.github/workflows/ci.yml:705-737`, `release.yml:156-217`, `attestation_verified=false`) using GitHub Org/public attestations or KMS/HSM-signed cosign/in-toto DSSE SLSA provenance — **fail closed if absent** (`AUD-05`). Pin every new/edited GitHub Actions `uses:` to a **full 40-char commit SHA** (with version comment, incl. `Swatinem/rust-cache`), set `permissions: contents: read` (isolating `id-token: write`/`attestations: write` to `release-trust`), set `persist-credentials: false`, and expand **`windows-latest` (`ci.yml:869`)** to run Rust `--locked` + full desktop coverage parity (`AUD-34`).
- [ ] **08.2  Remove obsolete dependencies.** Retire runtime selectors, Docker CLI calls, WSL/Moby provisioning, Compose startup, socket proxies, image pulls and tagging, image build jobs, active Dockerfiles, installer cleanup and Docker-only diagnostics. Audit scripts, Make targets, environment defaults, CI service containers, container-based actions, developer setup and generated templates. **Contributor local dev continuity contract (`GAP-36` | `Makefile:28-38,76-94,104-149`):** separate **host-native unit/lint/UI targets** (`make validate`, `make test`, `make test-ui`, `make lint` — **zero Docker/VM required**, identical across Windows, Linux, and macOS) from **runtime stack targets**: add `make dev-up-v4` / `make dev-down-v4` (native Rust supervisor + local/VM stack on Windows), keep `make up-compose-*` / `make compose-validate` aliased as optional legacy/`08B` server-dev targets, switch default `make up` away from `full-dedicated-agents` only at `08A` exit after documenting Windows/Linux/macOS loops in `CONTRIBUTING.md`. Review optional deployments separately and retire or decouple any Docker requirement.
- [ ] **08.3  Replace regression coverage.** Port hardening, equivalence, sandbox, maintenance and workflow tests. Require a signed native build and real execution evidence before promotion. Enforce the **Mandatory `v3.1.1` → `v4.0` Quantitative QA & Security Non-Regression Floor (`AUD-10`)** below. Keep the earlier checks on the frozen v3 reference only. Rehearse the release-only inventory restore and promotion without publishing.
- [ ] **08.4  Enforce removal.** Check source dependencies, installed file lists, guest package manifests and generated projects. Monitor process creation, named pipes, sockets, registry requests and network destinations across the entire lifecycle. Require a documented reason for each residual textual reference.

### Mandatory `v3.1.1` → `v4.0` Quantitative QA & Security Non-Regression Floor (`AUD-10`)

| Area | `v3.1.1` Floor / Baseline (Must Not Regress) |
|---|---|
| **Python coverage** | Global **≥ 85% L / ≥ 80% B** (target **≥ 93.13% L / ≥ 81.76% B / 90.48% mixed**), **8/8 package floors ≥ 80%**, **115/115 module floors** (1:1 replacement mapping for moved/retired modules) |
| **Mutation testing** | **≥ 14 mutation targets** (`--min-score 80`) + Rust/IPC critical paths via **`cargo-mutants`** |
| **Mission Control UI** | **≥ 80% stmts / branch / funcs / lines** (`apps/mission-control/vitest.config.mts:55-59`, 783 Vitest baseline) + **0 ESLint / TSC errors & warnings** |
| **E2E & A11y** | **53+ Playwright E2E** (incl. WCAG 2.1 AA / `@axe-core/playwright` 0 critical/serious) |
| **Static / Audit** | **0 `mypy` (341 files) / `ruff` errors**; `scripts/production_review_audit.py` **100% pass (23/23)** |
| **Security Scanners** | **0 open CodeQL, Bandit (`-ll`), Trivy (`HIGH,CRITICAL`), `pip-audit`, `npm audit --omit=dev`, `cargo-deny`/`cargo-audit`, or `gitleaks` findings** without owner-signed **≤ 30-day** waiver (`AUD-46`) |

### Quantified Docker / OCI Footprint (Tracked Files)

Measured via `git ls-files` (excluding `node_modules/`, `dist/`, `.claude/worktrees/`; regex `\b(docker|compose|dockerfile|ghcr\.io|buildx|containerd|moby|podman)\b`):

| Category / Directory | Tracked Count | Hits | Scope Bucket | Key Files & Couplings |
|---|---:|---:|---|---|
| **Dockerfiles** | **20** | — | Split (`08A` bundled / `08B` server OCI) | `7` `services/*/Dockerfile`, `1` `apps/mission-control/Dockerfile`, `12` `deploy/sandbox-images/*/Dockerfile` |
| **Compose YAML** | **8** | — | `08A` (shipped) / `08B` (CI) | `deploy/docker-compose*.yaml` (base, `company-lite`, `prod`, `dev`, `staging`, `installer`, `full-dedicated-agents`, `monitoring`) |
| **Helm / K8s files** | **18** | — | **`08B` (owner-gated)** | `16` under `deploy/helm/thefactory/` (`values.yaml:7-8,155-359` pulls `ghcr.io/kherrera6219/thefactory-*`), `scripts/validate_helm_chart.py`, `tests/services/test_phase4_helm_and_pss_validation.py`; gated by `ci.yml:69` (`--require-helm`) |
| **`.github/workflows/`** | **5 / 8** files | **180** | **`08B`** (except Windows gate) | `ci.yml` (67), `release.yml` (51), `dast.yml` (30), `live-stack-gate.yml` (17), `qualification.yml` (15) — see workflow table below |
| **`Makefile`** | 1 (279 lines) | **98** | Split (`08A` / `08B`) | `promotion-gate` at `L173` calls `export_agent_model_inventory.py` |
| **`scripts/`** | **29 / 73** files | **295** | Split (`08A` / `08B`) | Top hits: `production_review_audit.py` (52), `run_automated_dr_drill.py` (27), `force_stop.py` (27), `compose_topology.py` (24), `manage_topology.py` (20) |
| **`tests/`** | **43 / 381** files | **383** | Split (`08A` / `08B`) | Includes `tests/services/test_compose_hardening.py` (221 lines) & `tests/services/test_phase4_helm_and_pss_validation.py` |
| **`deploy/`** | **15 / 86** files | **156** | Split | Compose files, `sandbox-images/`, Helm chart |
| **`services/`** | **48 / 398** files | **270** | **`08A`** | Includes `services/orchestrator/tests/test_sandbox_hardening.py` (517 lines) & `docker.sock` refs |
| **`apps/mission-control/`** | **36 / 451** files | **230** | **`08A`** | `electron/runtime-external-docker.ts`, `runtime-embedded-wsl2.ts`, `factory-stack.ts`, `installer.nsh`, UI copy |
| **`shared_runtime/`** | **1 / 24** files | **1** | **`08A`** | Review during `08.4` residual audit |

### CI Workflow & Specific Gate Couplings

| Workflow / File | Lines / Coupling | Bucket | Retirement Prerequisite |
|---|---|---|---|
| `.github/workflows/ci.yml` | `release-trust` (`L603-L865`, inventory export `L792-L795`); `NEXT_BUILD_TARGET: docker` (`L159,L166,L177,L559`); Helm gate (`L69`); `perf-smoke` (`L322-L378`); `sandbox-images` (`L383-L421`); `docker-build` + Buildx + Trivy (`L423-L526`); `anchore/sbom-action` (`L578,L587`); `sigstore/cosign-installer` (`L761`) | `08A` (release-trust/Windows) + `08B` (OCI/Helm) | Native Windows build/sign/SBOM jobs live; rename `NEXT_BUILD_TARGET` in lockstep with `apps/mission-control/package.json:15-17` |
| `.github/workflows/release.yml` | `staging-live-gate` (`L41-L45` → calls `live-stack-gate.yml`); `publish-images` (`L47-L166`, 20-image matrix); `release.needs` (`L168-L170`); GHCR comment (`L196-L200`) | `08A` (release gate) + `08B` (GHCR matrix) | Signed native Windows installer + pack manifest publishing verified |
| `.github/workflows/live-stack-gate.yml` | `L55-L85` — Compose stack start/teardown | `08A` replacement gate | **Self-hosted Hyper-V runner required** (see below) |
| `.github/workflows/qualification.yml` | 180 lines, 15 hits — weekly full Compose + `--profile dedicated-agents` (`L82-L88,L180`) | `08B` / `08A` equivalent | **Self-hosted Hyper-V runner required** (see below) |
| `.github/workflows/dr-drill.yml` | `L19-L30` — GitHub Actions `services.postgres` (`postgres:16@sha256:8c56...`) | `08B` | Only remove if replacing with host-installed PostgreSQL service on CI runner |
| `.github/workflows/dast.yml` | `L45-L50,68,167,171` — Compose stack + `zaproxy/action-baseline` container action | `08B` | Replace ZAP container action with native ZAP install only if `08B` approved |
| `.github/workflows/security.yml` | `L84-L100` — job `container-security` runs `aquasecurity/trivy-action` with **`scan-type: fs`** (filesystem scan, **not** an image scan) | `08B` (rename only) | Keep `fs` vulnerability scan; rename job from `container-security` to avoid confusion |
| `.github/workflows/load-test.yml` | **0 Docker/OCI hits** (`--in-process` ASGI) | Clean | Retain as-is |
| `scripts/production_review_audit.py` | `L506,L513` (`REL-002`) — hard-asserts `"export_agent_model_inventory.py" in ci_text` | `08A` | Update simultaneously if inventory export moves out of `ci.yml` |
| `tests/services/test_compose_hardening.py` | 221 lines — locks `sandbox-runner` seccomp mount, `SANDBOX_ALLOW_IMAGE_PULL`, `docker-proxy`, `provisioner-net`, `mem_limit`, digest pins | `08A` (port) / `08B` (keep for v3/Helm) | Port assertions to v4 VM/guest manifest hardening test suite before retiring |
| `services/orchestrator/tests/test_sandbox_hardening.py` | 517 lines — locks exact 11-flag `SANDBOX_SECURITY_FLAGS` tuple & blocked syscalls | `08A` (port) | Port syscall/seccomp/RO/tmpfs/ulimit/output-cap assertions to v4 disposable-guest boundary tests |

> **Critical CI infrastructure & runner-isolation blocker — Self-hosted Hyper-V runner requirement (`AUD-09`).** Standard GitHub-hosted `ubuntu-latest` and `windows-latest` runners do **not** expose Hyper-V nested virtualization. **`live-stack-gate.yml` and `qualification.yml` must NOT be retired** until budgeted **self-hosted Windows Hyper-V (or nested-virtualization-capable) CI runners** are provisioned, passing the v4 stack qualification suite cleanly, and hardened as follows:
> 1. **Ephemeral single-use VMs (`--ephemeral`):** auto-destroyed VM image after **1 job** (zero cross-job persistence).
> 2. **Fork-PR exclusion & approval gates:** never triggered by untrusted fork PRs (`push` to `main`/`v*`, `schedule`, `workflow_dispatch`, and maintainer-approved `pull_request` via **GitHub Environments *Required reviewers*** + *"Require approval for all outside collaborators"*).
> 3. **Least-privilege tokens & credentials:** `permissions: contents: read`, `persist-credentials: false`, non-admin OS runner identity, and **zero signing certs or LLM secrets** accessible on PR jobs.
> 4. **Network isolation:** dedicated **egress-restricted VLAN / vSwitch** blocking LAN and host metadata access.

**Exit test (`08A`)** • Install, launch, build, verify, preview, export, repair, update, and uninstall on a clean Windows PC with Docker, Compose, WSL, and container daemons absent. Repeat with unrelated Docker tooling installed and confirm zero interaction (process creation, named pipes, sockets, registry, and network audit).

**Allowed residual textual references** • Historical records, legacy `docker_live` receipt readers, migration notes, negative independence tests, and user-supplied project Dockerfiles. **Frozen v3 backup retention** • Keep GitHub `origin/backup/main` (`d701c8c9`), tag `v3.0.0`, and the Phase 00 frozen `v3.1.1` backup branch (e.g., `backup/v3.1.1-docker`) intact so the complete original Docker code and CI checks remain permanently accessible for reference, comparison, and recovery. **Recovery** • Reject the candidate and reopen the responsible phase; keep branch protection intact and never substitute a skipped job for an equivalent check.

---

## Phase 09 — Qualification, Controlled Docs & Microsoft Partner Demo

**Entry** • All replacement checks (Phase 08A, plus 08B if elected) pass on the exact candidate build.

> **Microsoft Partnership Make-Ready List (`2027-01-01` owner decision).** While active development and testing proceed locally on Windows 11 Home x64 under `D0-Provisional` (Tier 1 + Tier 2 Debian 12 `glibc` WHPX already passed), the external Windows SKU matrix (Pro x64, Enterprise x64 w/ Credential Guard, Smart App Control ON, 16 GB RAM host), clean-install/UAC/signing gates, and enterprise compliance/demo items are tracked together in [CURRENT_TODO.md — Microsoft Partnership Make-Ready List](CURRENT_TODO.md#microsoft-partnership-make-ready-list-deferred-pre-ship--enterprise-gates).

### Work orders

- [ ] **09.1  Validate the release candidate.** Repeat the release acceptance matrix checks against the exact signed build. Include restart recovery, provider outage, loss of disk space and a 72-hour supervised soak with capped or simulated spending. Record failures, repair attempts and repeated observations. Complete an independent review of privileged operations and guest isolation before broad distribution.
- [ ] **09.2  Update controlled documentation.** Update AGENTS.md, README, setup instructions, supported Windows editions, threat model, service diagrams, data flows, operator recovery, language maturity, changelog and handoff. Preserve document IDs. Regenerate the register, master index and revision history using the next available release. Run documentation, factual, architecture and base-revision checks.
- [ ] **09.3  Package the evidence.** Link every product claim to a commit, signed build, reproducible procedure, result, date and limitation. Include measured cost per accepted mission with retries, failed and blocked attempts. Review distribution rights for third-party packages and commercial rights under the current license before an enterprise pilot.
- [ ] **09.4  Decide and record.** Start with internal testing, then an opt-in Windows pilot. General availability requires the supported matrix, reviewed security boundary and demonstrated restore. Pause rollout on data loss, unexpected egress, false verification, uncontrolled spending or a broken update path.

### 72-Hour Supervised Soak (`09.1`)

- **Wall-clock rule:** Additional swarm agents **cannot** compress the 72-hour soak; schedule it as a dedicated calendar window on the exact signed release candidate.
- **Fault injections required during soak:** service restart recovery, simulated AI provider outage/429s, low-disk-space threshold handling, cancelled mission cleanup, and interrupted background task recovery.
- **Objective 72-hour soak pass/fail thresholds (`AUD-28`):**
  - **Memory leak slope:** **`≤ 0.5 MB/hr`** post-6h warmup (**`0`** OOM kills).
  - **Handle / socket drift:** **`≤ 1%`** Windows handle/socket drift across hours 6–72.
  - **Redis PEL lag:** PEL age **`p99 ≤ 30s`** (returns to **`0`** within **`120s`** post-recovery).
  - **Reliability & hygiene:** **`0`** panics/segfaults, **`0`** orphaned Job VMs **`> 60s`**, unexpected `5xx` **`< 0.1%`**, **`0`** `ambiguous` spend rows at exit (`llm_cost_ledger.py:624-652,739-788`).
  - **Recovery & disk:** service restart readiness **`≤ 60s`**; low-disk alert fires before **`< 2 GiB`** free.
- **Independent security sign-off:** Separate reviewer audits privileged Rust broker IPC, VM ownership enforcement, guest isolation (zero egress, no host credentials, clean teardown), and signed update verification before opening the external pilot.

### Licensing, GPL/LGPL Source-Offer & Commercial Rights Review (`09.3` · `AUD-07`, `AUD-44`)

- **Repository license:** `LICENSE` and `apps/mission-control/package.json:6` are **`PolyForm Noncommercial License 1.0.0`** (`https://polyformproject.org/licenses/noncommercial/1.0.0`). Before any commercial enterprise pilot, Microsoft Store listing, or paid customer distribution, legal/owner review must confirm commercial licensing terms (dual-license, commercial exception, or license change). PolyForm **cannot** impose further restrictions on GPLv2/v3 components; enforce strict **mere aggregation** over documented IPC/network/VM boundaries (`06.1`).
- **Signed `THIRD_PARTY_NOTICES.txt` & 3-year Written Offer (`AUD-07`):** Ship a signed `THIRD_PARTY_NOTICES.txt` plus per-release corresponding-source archive (or **3-year Written Offer** per GPLv2 §3(b) / GPLv3 §6(b)) covering: **Linux guest kernel (GPLv2)**, **glibc (LGPLv2.1+)**, **BusyBox / GNU userland**, **Neo4j Community Edition 5.26 (GPLv3 — `full-6db` opt-in pack only)**, **GNU Octave 9.2.0 (GPLv3)**, and **Mathics3 (GPLv3)**. Prohibit static linking of GPL/AGPL code into the Rust supervisor/broker or proprietary desktop UI.

| Component | SPDX License | Redistribution / Notice / Patent Check (`AUD-44`) |
|---|---|---|
| **Linux guest kernel** | `GPL-2.0-only` | `THIRD_PARTY_NOTICES.txt` + build scripts + 3-year Written Offer / corresponding source |
| **glibc** | `LGPL-2.1-or-later` | Dynamic linking / VM mere aggregation + corresponding source / offer |
| **BusyBox / GNU userland** | `GPL-2.0-only` / `GPL-3.0-or-later` | Notices + corresponding source / 3-year Written Offer |
| **Neo4j Community Edition 5.26** (`docker-compose.yaml:185`) | **`GPL-3.0-only`** (`full-6db` opt-in only) | Mere aggregation across VM/network boundary + notice + corresponding source / 3-year Written Offer |
| **GNU Octave 9.2.0** (`matlab-subset`) | `GPL-3.0-or-later` | Pack boundary notice + corresponding source / 3-year Written Offer |
| **Mathics3** (`wolfram-language-subset`) | `GPL-3.0-or-later` | Pack boundary notice + corresponding source / 3-year Written Offer |
| **`redis:7.2-alpine`** | `BSD-3-Clause` | Pre-7.4 RSALv2/SSPLv1/AGPLv3 license change; **evaluate Valkey (`BSD-3-Clause`)** upgrade path for maintenance horizon and **align guest image to a `glibc` build** (not Alpine/`musl` per `GAP-12`) |
| **`postgres:16`** | `PostgreSQL` | Ship copyright/license notice |
| **`pgbouncer`** | `ISC` | Ship copyright/license notice |
| **`qdrant` / `milvus` / `seaweedfs` / `jaeger` / `playwright-core`** | `Apache-2.0` | Preserve and ship upstream **`NOTICE`** files (`Apache-2.0 §4(d)`) |
| **Chromium** (`browser` pack) | `BSD-3-Clause` (+ component notices) | Confirm **OSS-only codec build** (no unlicensed proprietary `H.264`/`AAC` codec redistribution) |
| **Guest OS & toolchain packs** | Mixed (`.NET`, Temurin JDK, Go, Rust, GCC, etc.) | Dual **SPDX 2.3+/CycloneDX 1.6** SBOMs + VEX + CI license allowlist/denylist gate (`AUD-18`) |

### `v3.1.1` Deprecation & Support-Window Policy (`GAP-40`)

- **Overlap / Migration Window:** Keep `v3.1.1` in **security-only maintenance** for **90 days post-v4.0 GA** (critical CVEs + migration blocker fixes only; zero new features).
- **End-of-Support (EoS) Notice:** Publish deprecation notice + `v3.1.1 → v4.0` migration guide (covering `perMachine` transition, `docker_live` read-only history, optional `company-lite` vs `full-6db`, and manual rollback snapshot instructions) at **v4.0 RC** and again via in-app release banner (`updater.ts`) on GA.
- **Post-EoS:** Archive `v3.1.1` binaries as unsupported frozen reference (`backup/v3.1.1-docker`, `v3.1.1` tag); keep the `v3→v4` **migration tool** supported for at least **2 minor v4 releases (or 12 months)** so late upgraders are never stranded.

### Controlled Documentation Regeneration (`09.2`)

Follow `docs/DOCUMENTATION_STANDARDS.md:123-144` and `AGENTS.md` using `scripts/document_control.py` (439 lines). Preserve existing `TF-XX-XXX` document IDs:

1. Update source docs in the same release SHA: `AGENTS.md`, `README.md`, `docs/CURRENT_TODO.md`, `docs/IMPLEMENTATION_STATUS.md`, supported Windows editions guide, threat model, service diagrams, data flows, operator recovery, language maturity, and handoff docs.
2. Regenerate derived navigation and control files via `scripts/document_control.py` for the next release version:
   - `docs/document-register.json`
   - `docs/MASTER_INDEX.md`
   - `docs/DOCUMENTATION_CHANGELOG.md`
3. Run repository documentation, factual, architecture, and base-revision checks so every controlled document binds to the exact signed candidate commit SHA.

### Eight-Minute Microsoft Partner Demo Script (`09.3` / Partner Review)

| Time | Show the Reviewer | Evidence to Hand Over |
|---|---|---|
| **0–2 min** | Launch on a clean supported Windows 11 PC (Docker/WSL absent). Show edition/virtualization prerequisites, BYOK provider choice, and spending limit cap. | Full uncut install recording, signed release manifest, PE signature verification output |
| **2–5 min** | Import an existing repository, capture the baseline, and show a deliberately failing test blocking delivery (`vm_live` receipt). | Scope manifest, test IDs, failure receipt, and budget ledger snapshot |
| **5–7 min** | Repair, verify (`vm_live`), and build/run the exported project independently outside theFactory. | Patch diff, accepted artifact digest, and independent test output |
| **7–8 min** | Walk through the immutable review trail, recovery drill, and remaining pilot limits (e.g., Windows Home `WHPX`/emulation status, subset languages, PolyForm commercial terms). | Security controls summary, restore drill report, pilot scope, and open risk register |

**Partner ask** • Request Windows packaging feedback and an opt-in technical pilot. Preserve BYOK. Position consumption-based Azure integration and a Marketplace VM as future options (neither is a prerequisite for v4.0 GA). **Recovery** • Withdraw the affected candidate, retain incident logs, and offer only a qualified prior release with a compatible data path.

---

---

## Appendix A — Code-Validated Service & Data Map

Account for every definition in `deploy/docker-compose.yaml` (37 total: 21 unprofiled, 12 sandbox image builders, 4 dedicated managers). All corrections below were verified directly against the local checkout.

| Existing Definitions | Proposed v4.0 Replacement | Data / Behavior to Verify & Code Corrections |
|---|---|---|
| `postgres`, `pgbouncer` | Private Trusted VM processes with bundled server + pooler (keep pooling until measured otherwise) | Projects, audits, V016 `REVOKE` / V017 immutability triggers, versions, permissions, advisory locks. Apply schema migrations (`V001`..`V021`) in **one direct PostgreSQL session** (`settings.py:212-214`, `MIGRATION_ADVISORY_LOCK_ID=12345678` in `migrations.py:24,87,143`); keep `prepare_threshold=None` (`storage_core.py:135`). |
| `redis` (`redis:7.2-alpine`) | Private service with durable persistence (`appendonly yes`, `appendfsync everysec`, RDB snapshots already in `deploy/redis/redis.conf:12-17`) | **License correction:** Current `redis:7.2-alpine` is **BSD-3-Clause** (*pre-*7.4 RSALv2/SSPLv1 change); review redistribution terms only if upgrading to 7.4+ or substituting a non-7.2 build. **Config bug:** `redis.conf:22` sets `maxmemory 3gb` (`noeviction`) — lower for `company-lite`'s `1g` limit. Verify streams, `reclaim_intake_pel` (`runtime_intake_helpers.py:249-308`; `L228-L246` is DLQ+`xack` in `handle_intake_entry`), leases, replay protection, DLQ, and restart recovery. |
| `qdrant`, `milvus`, `neo4j` | Standalone services in opt-in `full-6db` (32 GB+); Qdrant only in `company-lite` (16 GB) | PostgreSQL owns `mission_knowledge` (`knowledge_lake.py:1-20`). **Neo4j correction:** `neo4j_store.py:479-561` stores `workspace_code_graph` with **no** PostgreSQL mirror — treat as non-PG-backed (export via `neo4j-admin`) or explicitly rebuildable from workspace Git trees. Export unique collections, edges, and access scopes separately. |
| `object-store` (`chrislusf/seaweedfs:4.47`) | Retain SeaweedFS (`chrislusf/seaweedfs:4.47`, legacy `minio` alias at `docker-compose.yaml:312-313`) for first migration; qualify `local_artifact_store.py` separately for `company-lite` | Artifact SHA-256, Object Lock `COMPLIANCE`/`GOVERNANCE`, legal holds, large objects, tenant isolation. Preserve undeclared `minio-data` (`docker-compose.yaml:1507-1508`). Close `local_artifact_store.py:31-38` (`_STRICT_ENVIRONMENTS`) and `L72-L77` (`chmod 0o444`) gaps before claiming prod/hold parity. |
| `jaeger` (`jaegertracing/all-in-one:1.59`) | Supervised telemetry with configurable sink/retention | **Persistence correction:** Today Jaeger runs with **`--memory.max-traces=5000`** (`docker-compose.yaml:354`; `1000` in `company-lite.yaml:34-36`) — **strictly in-memory; traces do NOT survive restarts.** Add Badger disk backend or external OTLP sink if restart-persistent traces are required. Gate `probe_jaeger()` (`app_lifecycle.py:188-193`) and `shared_runtime/tracing.py:66` by config. |
| `orchestrator`, `api-gateway`, `protocol-bus-mcp` | Bundled Python services on private authenticated loopback/VM endpoints | Mission state, single-specialist routing, audit, durable PostgreSQL/Redis spend reservations (`llm_cost_ledger.py`), and EDCP contracts. Zero `/app` or container DNS defaults. |
| `dashboard`, `mission-control` | Preserve dashboard & embedded Electron/Next.js UI; consolidate to one authoritative server after route parity | Session isolation, preview tickets, vault ownership, origin checks, and strict desktop auth interceptor. |
| `pod-{a,b,c,d}-worker`, `pod-{a,b,c,d}-dedicated-mgr-worker`, `audit-worker` | Supervised processes with per-role config (`full-dedicated-agents` 37 `agent-*` containers retired from `08A` per `GAP-37`) | Unique consumers, exact pod assignments, audit hash-chain continuity, crash recovery. Validate optional dedicated-manager mode (`+2.00 GB`, `32 GB+` profile only per `GAP-37`) without duplicate consumers. |
| `docker-proxy`, `sandbox-runner`, `dependency-provisioner` | **Retire `docker-proxy`.** Replace with restricted Job VM Broker + offline dependency fetcher/shared cache | Zero raw Docker socket or general host command channel. Enforce Phase 04 VM Isolation Parity Contract + offline `:ro` `/deps` staging. |
| 12 `thefactory/sandbox-*` definitions | Signed language & browser packs (Phase 06) | **11 language packs + 1 non-language `browser` runner** (`playwright-core` 1.66.1 + `esbuild`); 8 of 20 target languages run from pinned upstream images today and need packs too. |

### 16 GB vs 32 GB Memory Limit Comparison Table

Computed directly from `deploy/docker-compose.yaml` and `deploy/docker-compose.company-lite.yaml` (`mem_limit` declarations):

| Profile / Component | Service Count | Base `mem_limit` Sum | Lite Override Delta | Actual Sum | 16 GB Host Verdict | 32 GB+ Host Verdict |
|---|---:|---:|---:|---:|---|---|
| **Base 6-DB stack** (7 data/bouncer = 11.25 GB + 4 telemetry/control = 2.25 GB + 10 core/workers = 8.50 GB) | 21 | 22,528 MB (**22.00 GB**) | — | **22.00 GB** (22,528 MB) | **Does not fit** with Windows (~3–4 GB) + Job VM | Fits with headroom (opt-in tier) |
| **`company-lite` (base limits)** — drops `milvus` (1,536 MB), `neo4j` (1,024 MB), `object-store` (512 MB) | 18 | 19,456 MB (**19.00 GB**) | — | **19.00 GB** (19,456 MB) | **Does not fit** without overrides | Fits comfortably |
| **`company-lite` (with lite overrides)** — `postgres` 4g→2g (−2,048 MB), `redis` 3g→1g (−2,048 MB), `jaeger` 512m→256m (−256 MB) | 18 | 19,456 MB | −4,352 MB (−4.25 GB) | **14.75 GB** (15,104 MB)\* | **Very tight — requires Phase 01 tuning** (lowering Python service limits + fixing `redis.conf` `maxmemory 3gb`) | Fits comfortably |
| Dedicated managers (optional additive) | +4 | +2,048 MB (**+2.00 GB**) | — | **+2.00 GB** (512 MB each) | Disable on 16 GB | Optional on 32 GB+ |
| Multi-service Epic Job VM (`sandbox_runner_compose.py`) | up to 6 | 6 × 64..512 MB | — | **up to 3.00 GiB** (3,072 MB) | Must be budgeted *alongside* Trusted VM + host OS | Fits concurrently |

> **\*Arithmetic discrepancy flagged for coordinator / owner review:** Earlier audit `#8` and plan draft v2.1 cited `company-lite` w/ overrides as **`11.75 GB` (12,032 MB)** — that figure accidentally subtracted the 3,072 MB (`milvus` 1,536 MB + `neo4j` 1,024 MB + `object-store` 512 MB) *twice*. The true sum of declared `mem_limit` values in `deploy/docker-compose.yaml` + `deploy/docker-compose.company-lite.yaml` is **15,104 MB = 14.75 GB** (leaving only ~1.25 GB of nominal headroom on a 16 GB machine *before* Windows OS, Hyper-V overhead, or a Job VM). **Resolved in v4.2 (`GAP-23`):** see [Concrete 16 GB `company-lite` Tuning Budget](#concrete-16-gb-company-lite-tuning-budget-gap-23) in Phase `03.2` downsizing those 18 services to **`5,184 MB` (`5.06 GB`)** + `512 MB` kernel/PID 1 + `192 MB` buffer = **`5,888 MB` (`5.75 GB`) cap** (`16.00 GB` total host budget with `2.50 GB` free headroom).

#### Per-Service Base `mem_limit` Breakdown (21 Unprofiled Services = 22,528 MB / 22.00 GB)

| Group | Services (`mem_limit`) | Subtotal |
|---|---|---:|
| Data & pooler (7) | `postgres` (`4g` → `2g` lite), `redis` (`3g` → `1g` lite), `milvus` (`1536m`, dropped lite), `qdrant` (`1g`), `neo4j` (`1g`, dropped lite), `object-store` (`512m`, dropped lite), `pgbouncer` (`256m`) | 11,520 MB (11.25 GB) |
| Telemetry & control (4) | `jaeger` (`512m` → `256m` lite), `docker-proxy` (`256m`, retired v4), `sandbox-runner` (`512m`, replaced v4), `dependency-provisioner` (`1g`) | 2,304 MB (2.25 GB) |
| Core apps & workers (10) | `orchestrator` (`2g`), `api-gateway` (`768m`), `protocol-bus-mcp` (`768m`), `dashboard` (`512m`), `mission-control` (`768m`), `pod-a-worker` (`768m`), `pod-b-worker` (`768m`), `pod-c-worker` (`768m`), `pod-d-worker` (`768m`), `audit-worker` (`768m`) | 8,704 MB (8.50 GB) |
| Optional dedicated managers (4) | `pod-{a,b,c,d}-dedicated-mgr-worker` (`512m` each) | +2,048 MB (+2.00 GB) |
| Sandbox definitions (12) | `thefactory/sandbox-*` (no `mem_limit`/`cpus` declared in base Compose) | unset |

*Note:* Retiring `docker-proxy` (`256m`) and replacing `sandbox-runner` (`512m`) in v4.0 recovers `768m` of declared limit before Rust supervisor / VM overhead is added; actual working-set RSS must be measured in Phase 01.4 rather than estimated from Compose limits alone.

---

## Master Execution Governance

### Wave 0 → Wave 9 PR & Milestone Roadmap

Expands the initial 5-PR sequence through v4.0 GA. Proposed new repository paths are marked **`(proposed)`**. Each PR runs on an isolated branch/worktree with a single write owner and an independent verifier who reproduces checks on the combined integration SHA.

| Wave | PR / Milestone | Dispatch Groups / Work Orders | Key Write Boundaries (Repo Paths) | Depends On | Exit Gate |
|---|---|---|---|---|---|
| **0** | **PR #1 · Repair #852 & Baseline Sync** | `A–C` (`00.1–00.4`) | `scripts/export_agent_model_inventory.py`, `.github/workflows/ci.yml` (`release-trust`), `Makefile:173`, `docs/` baseline reconciliation (`origin/main` `768027d2`) | Approval of Gate D0 | Clean standalone export emits **70/70** agents (`blocked: 0`); artifact restored on separate runner; `REL-002` green; baseline fixtures frozen |
| **1** | **PR #2 · Reference Fixtures & Audit Baseline** | `B–C` (`00.4`) | `tests/fixtures/baseline/` `(proposed)`, sanitized service/timing inventory report | Wave 0 (`00.1`) | Reproducible baseline traces (build, repair, port, cancel, blocked) + known v3 bugs logged |
| **2** | **PR #3 · Windows Isolation Prototype** | `D–F` (`01.1–01.4`) | `experiments/windows-runtime/` `(proposed)` — zero customer defaults modified | Wave 1 + **Windows 11 Pro/Ent/Home VMs** | Pro/Ent Hyper-V + Home `WHPX` matrix measured (16 GB `company-lite` vs 32 GB 6-DB + 3 GiB Job VM); written Go/No-Go decision |
| **3** | **PR #4 · Runtime Lifecycle Contract** | `G` (`02.1`) | `contracts/runtime/` `(proposed)` (**JSON Schema Draft 2020-12**, replay fixtures, `apps/mission-control/app/lib/types/runtime.gen.ts` `(proposed)`); fix `runtime-provider.test.ts:201-206`, `ipc-handlers.ts:34-57` & `electron-bridge.ts` typing | Wave 2 | Frozen versioned contract (`N`/`N-1`, `1 MiB` max frame, `deny_unknown_fields`); CI drift check + replay parity green |
| **4** | **PR #5 · Rust Workspace & Windows Broker** | `H–I` (`02.2–02.4`) | `runtime/{Cargo.toml,Cargo.lock,rust-toolchain.toml}` `(proposed)`, `runtime/crates/{runtime-core,runtime-windows,supervisor,broker}` `(proposed)`, Electron IPC adapter | Wave 3 | `cargo fmt/clippy --pedantic/test --locked` on `windows-latest`, `cargo-deny`/`audit`/`vet`, SHA-pinned GHA actions, SDDL/`FIRST_PIPE_INSTANCE`/`SERVICE_SID_TYPE_RESTRICTED`, panic-free/`unsafe` lints, wrong-user/stale-lock/crash tests pass |
| **5** | **PR #6 · Compose-Free Services & Job Isolation** | `J–M` (`03.1–03.4`, `04.1–04.4`) | `services/` (`/app` & DNS decoupling, `redis.conf:22`, `local_artifact_store.py`, durable spend ledger), `sandbox_exec.py`, `sandbox_runner_compose.py`, `rqca_sandbox_commands.py`, `dependency_provisioner*.py` | Wave 4 | Dependency-ordered startup without Compose; isolated Job VM enforces RO inputs, zero egress, `ulimit`, 4 MiB cap, teardown & orphan reap |
| **6** | **PR #7 · Data Migration & 20-Target + Browser Packs** | `N–Q` (`05.1–05.4`, `06.1–06.3`) | `scripts/backup_full_stack.py` (transport refactor + encryption), reuse `run_dr_drill.py`/`verify_backup_artifacts.py`/`migrate_object_store.py`; `packs/` `(proposed)`; all 16+ execution callers; `vm_live` gates & `RuntimeQcPanel.tsx` | Wave 5 | Empty/standard/large/interrupted/idempotent restore reconciled; **≥ 40 live target cases + browser** pass; legacy `docker_live` rows preserved verbatim |
| **7** | **PR #8 · Signed Windows Installer & Maintenance** | `R–S` (`07.1–07.4`) | `apps/mission-control/build/installer.nsh`, `package.json`, `apps/mission-control/scripts/build-electron.mjs`, `electron/updater.ts`, `electron/maintenance.ts`, UI copy / i18n cleanup | Wave 6 + **PE Signing Certs** | Clean offline/online/silent install, `perMachine`/broker privilege verified, side-by-side signed upgrade + rollback, purge removes owned roots only |
| **8** | **PR #9 · `08A` Retirement (& Optional `08B`)** | `T–U` (`08.1–08.4`) | Active Docker/WSL paths, `production_review_audit.py:506,513`, ported hardening tests (`test_compose_hardening.py` / `test_sandbox_hardening.py` equivalents), CI workflows (`08B` gated separately) | Wave 7 + **Self-Hosted Hyper-V Runner** | Zero Docker/WSL runtime deps verified via static + proc/pipe/socket/network audit on clean PC and PC with unrelated Docker installed |
| **9** | **PR #10 · Qualification, Docs & Pilot Gate** | `V–W` (`09.1–09.4`) | `docs/` (via `scripts/document_control.py`), `AGENTS.md`, `README.md`, release evidence bundle, partner demo kit | Wave 8 + **72-Hr Soak + Legal Review** | `Q01`–`Q10` green on exact signed SHA, independent security sign-off, PolyForm commercial review closed, Kevin GA/pilot decision recorded |

### Standardized Per-Phase Exit Artifact Manifest (`GAP-39`)

Before advancing from Wave `N` to Wave `N+1`, require a verifier-signed JSON manifest archived at **`reports/phase-exits/phase-<NN>.json` `(proposed)`** containing: `phase`, `candidate_sha`, `verdict` (`pass | blocked | fail`), `author`, `independent_verifier`, `timestamp_utc`, `work_orders` (IDs + check status), `artifacts[]` (path, SHA-256, CI run URL), `known_limitations[]`, `waivers[]` (expiry `≤ 30d`), and `rollback_ref`. Minimum mandatory artifacts:

- **Phase 00 / 00.5:** `agent-model-inventory.json` (70/70) + `00.5e` Pillar 1–7 sanity log + baseline fixtures (`00.4` w/ `LIVE_STACK_REQUIRED=1`).
- **Phase 01:** `ADR-0001..0004` (`D0-Ratified`) + RSS/latency/Defender matrix + `WHvGetCapability` logs.
- **Phase 02:** `contracts/runtime/` `(proposed)` schema + broker anti-LPE test log + `runtime-endpoints.json` `(proposed)` port-collision test.
- **Phase 03–04:** isolation/egress/IMDS/quarantine logs + sibling-VM transfer & Live Preview proxy logs.
- **Phase 05:** encrypted DR drill (`run_dr_drill.py`) + cross-tenant matrix + `v3.1.0` state/cold-recovery rehearsal logs.
- **Phase 06:** 40+2 live target receipts (`vm_live`) + signed pack digests + `target_os` ELF labeling proof.
- **Phase 07:** signed installer (`≤ 1.80 GiB`) + exit-code (`0`/`3010`)/MotW/upgrade/proxy/offline-bundle/A11y logs.
- **Phase 08:** static + runtime zero-Docker audit + `AUD-10` quantitative QA/security floor report.
- **Phase 09:** 72h soak log + independent security/legal sign-offs + `docs/document-register.json`.

### Appendix B — Release Acceptance Matrix (`Q01`–`Q10`)

These are proposed acceptance gates for theFactory v4.0 (not observed results or Microsoft certification claims). For every check, record build digest, environment, fixture, threshold, owner, status (`pass | fail | blocked | untested`), expected vs. actual result, reviewer, and evidence link (`AUD-45`).

| ID & Trial | Acceptance Condition (Code-Validated Targets) | Threshold | Owner | Status | Required Evidence |
|---|---|---|---|---|---|
| **Q01 · Install** | 3 clean installs per claimed Windows 11 x64 edition (`Pro`, `Enterprise`, `Home` probing **`HypervisorPlatform` + `VirtualMachinePlatform` + `bcdedit`** & **HCS `computecore.dll`**). Reject **ARM64** pre-download (`AUD-31`). Zero shell commands or external prerequisite installs; no silent OS policy changes. | 3/3 clean installs/SKU; 0 ARM64 false-starts | Desktop Lead | `untested` | Uncut install logs, `WHvGetCapability` output, user actions, download sizes, UAC & `3010` reboot records |
| **Q01b · Accessibility & i18n/RTL** | **WCAG 2.1 AA / EN 301 549 Cl. 11** + full `en`/`es`/`fr`/`ar` (`dir="rtl"`) across `setup-wizard.html`, `starting.html`, `RuntimeEnginePanel.tsx`, and NSIS MUI (`AUD-15`). Verify Narrator/UIA, keyboard-only, High Contrast (`forced-colors: active`), and 125%/150%/200% DPI. | **0** critical/serious `@axe-core/playwright` violations; **0** hardcoded English bypasses | Desktop / QA Lead | `untested` | Axe report, Narrator transcript, High Contrast & 125–200% DPI + RTL screenshots |
| **Q02 · Resources** | 5 cold launches on fixed hardware (16 GB & 32 GB tiers), incl. **VBS/HVCI/Credential Guard/SAC** matrix & **Defender real-time ON** (`AUD-02`). Benchmark **`company-lite` (14.75 GB limits)** vs. **full 6-DB (22.00 GB limits)** + **multi-service Job VM (up to 3 GiB)**; confirm `redis.conf:22` `maxmemory` ≤ service limit. | Fail if **`< 2 GB`** OS/UI headroom on 16 GB or **`> 10%`** unwaived regression vs v3 (`AUD-28`) | Runtime Lead | `untested` | Raw samples, median/range, VM worker RAM, Defender contention delta, disk footprint, CPU |
| **Q03 · Missions** | Repeat clean build, repair, port, cancellation, and blocked fixtures. Zero new false successes. Exact match on accepted outputs, test IDs, and state transitions. Verify **70/70** agent inventory integrity (`blocked: 0`) and `v3.1.1` regression floors (`AUD-10`). | 100% fixture parity; **≥ 85% L / ≥ 80% B** (target 93.13/81.76), **115/115** module floors, **≥ 14** mutation targets | Orchestrator Lead | `untested` | Baseline diff, receipt IDs, coverage report, agent inventory JSON + digest |
| **Q04 · Isolation** | Verify denied host writes, hostile **NTFS/archive quarantine** fixtures (zip-slip, symlink, hardlink, ADS, DOS device names, `< 240` chars, case collision — `AUD-04`), absent host secrets, zero default egress, **loopback/link-local/IMDS (`169.254.169.254`)/external DNS** negative probes (`AUD-16`), **cgroups v2 + `rlimit` (`RLIMIT_CORE=0`, `RLIMIT_FSIZE ≤ 64 MiB`) + `CLONE_NEWTIME` (`0x80`) + `TIOCSTI`** (`AUD-17`), 4 MiB pipe cap, timeout, and disposal. Zero host-process fallback. | Teardown **`≤ 15s`** (cancel **`≤ 10s`**); **0** egress/escape/fallback hits (`AUD-28`) | Isolation / Security Lead | `untested` | Policy test logs, hostile-archive fixtures, IMDS/DNS probe logs, seccomp/VM config, orphan reaper logs |
| **Q05 · Data** | Reconcile PG (`V001`–`V021`), artifacts/holds, Redis streams/PEL, and Neo4j `workspace_code_graph` policy. Verify **streaming AEAD encrypted backup/restore** (`AUD-08`), **application-consistent quiesce barrier** (`AUD-21`), **hash-chain continuity + `V016`/`V017` pre-write + `V3_TO_V4_MIGRATION_COMMITTED` tombstone** (`AUD-22`), **DSAR Redis Streams/DLQ erasure + signed receipt + Art. 17(3)(e) notice + DEK crypto-shredding/tombstone replay** (`AUD-24`), and **6-store + Windows SID cross-tenant negative test matrix** (`AUD-38`). | CI DR **`RTO ≤ 15 min` / `RPO = 0`**; Desktop **`RTO ≤ 30 min`** (`RPO ≤ 24h` or `≤ 15m` WAL); Enterprise **`RTO ≤ 60 min` / `RPO ≤ 5 min`**; **0** cross-tenant reads | Data Lead | `untested` | Record counts, SHA-256 manifests, hash-chain proof, DSAR receipt, cross-tenant matrix, `run_dr_drill.py` RTO log |
| **Q06 · Spending** | Stress concurrent write-ahead reservations (`llm_cost_ledger.py:624-652,739-788`, `AUD-23`), timeout, crash/restart, and replay. Verify durable PG `INSERT ... ON CONFLICT` reservations: zero unapproved retries, duplicate charges, or cap overrides. | **`≥ 20`** concurrent capped reservations across **2 processes**; **0** duplicate charges; **0** `ambiguous` rows at exit (`AUD-28`) | Orchestrator Lead | `untested` | Provider fixture logs, concurrency test trace & ledger reconciliation |
| **Q07 · Language Scope** | **≥ 40 live target cases** (working + broken per each of **20 languages**) **+ `browser` pack** positive/negative cases. Verify `vm_live` receipts for new runs and verbatim preservation of legacy `docker_live` DB rows. Track `octave`/`mathics` subset labels and skips separately. | **40/40** language + **2/2** browser live cases pass; **0** rewritten `docker_live` rows | Packs Lead | `untested` | Versioned 20+1 per-target matrix & sample receipts |
| **Q08 · Lifecycle** | Interrupt upgrade and repair; reboot mid-work; test **`v3.1.1 NotSigned → v4.0 Signed`** upgrade (`AUD-11`), **HKCU↔HKLM** collision/cleanup (`AUD-30`), **`3010` / Restart Manager** (`AUD-13`), **Intune/SCCM/`winget` `/S /allusers\|/currentuser /D=`** (incl. custom-path `installer.nsh:150-152` fix, zero spawned UI under `/S` — `AUD-14`, `AUD-42`), data-preserving `/S` uninstall, and `purge` (owned roots only). | Reboot-resume **`≤ 90s`** (`AUD-28`); **0** lost data or orphaned owned roots; **0** UI spawns in `/S` | Desktop / Packaging Lead | `untested` | Before/after filesystem, ARP/registry, service & VM inventory, exit-code log |
| **Q09 · Independence** | Zero required Docker/Compose/Moby/WSL binaries, CLI calls, image pulls, sockets, or daemon connections across shipped Windows app, installer, maintenance, and generated defaults (`08A`). Document any retained `08B` CI/OCI/Helm builders separately. | **0** Docker/WSL runtime deps or interactions (clean PC + PC with unrelated Docker) | Release Lead | `untested` | Static footprint audit + runtime proc/pipe/socket/network capture |
| **Q10 · Release** | Valid PE/Authenticode signatures (Azure Trusted Signing or OV/EV HSM + **RFC 3161** on ALL artifacts) + MotW check + **CRL** (`AUD-05`, `AUD-11`); fail-closed **SLSA L2/L3** provenance (`AUD-05`); **dual SPDX 2.3+/CycloneDX 1.6 SBOMs + VEX + license gate** (`AUD-18`); **GPL/LGPL `THIRD_PARTY_NOTICES.txt` + 3-yr Written Offer** (incl. **Neo4j GPLv3**, `AUD-07`); `00.5d-1` (`pillow>=13.1.0`) & `00.5d-2` (`P24-10`/`P24-11`) **closed** (`AUD-46`); all **`AUD-10`** floors green; **72-hour soak** (`AUD-28`) & independent security review signed off; `document_control.py` clean; PolyForm 1.0.0 commercial review closed. | **0** unwaived `CRITICAL`/`HIGH` alerts; **≤ 30d** max waiver; **100%** soak thresholds (`≤ 0.5 MB/hr`, `≤ 1%` handles, `p99 ≤ 30s` PEL, `5xx < 0.1%`, `0` panics/orphans/ambiguous); rollback **`≤ 10 min`** pre-cutover | Release Lead / Owner | `untested` | Signed release record, SLSA attestations, dual SBOMs/VEX, GPL source bundle, soak log, `00.5d-1`/`00.5d-2` closure proof |

**Decision rule** • Mark every item `pass`, `fail`, `blocked`, or `untested`. Block release on any failed mandatory control. Disclose pilot limits clearly. No skipped check counts as success.

### Autonomous Swarm vs. Human-Provided Infrastructure Matrix

| Groups | Phases / Work Orders | Autonomous `/swarm` Now? | Required Human-Provided Infrastructure / Decisions |
|---|---|---|---|
| **A–C** | Phase `00` (`00.1–00.4`) | **Yes — immediately** | None for code fixes (`export_agent_model_inventory.py`, `ci.yml`, `Makefile:173`, checkout sync to `768027d2`); GitHub Actions runner access needed only to confirm live CI run |
| **D–F** | Phase `01` (`01.1–01.4`) | **Blocked after planning** | Clean **Windows 11 Pro, Enterprise & Home VMs** with **nested virtualization**, interactive/reboot/UAC test access, and explicit hardware-tier specs (16 GB & 32 GB) |
| **G–H** | Phase `02` (`02.1–02.2`) | **Yes — immediately** *(in parallel after design freeze)* | None — contract schemas (`contracts/runtime` `(proposed)`), replay fixtures, Rust workspace scaffolding, unit tests, and `cargo` lints run locally without VMs |
| **I** | Phase `02` (`02.3–02.4`) | **Partial** (unit/mock IPC yes; live broker no) | Windows VM with UAC + Hyper-V/WHPX & multi-user accounts to validate privileged broker & named-pipe isolation end to end |
| **J–M** | Phases `03–04` (`03.1–03.4`, `04.1–04.4`) | **Partial** (Python decoupling, `redis.conf`, `local_artifact_store.py`, durable ledger, unit tests yes) | Virtualization-capable Windows host/VM to verify real Trusted Service VM + Disposable Job VM lifecycle, egress blocking, and orphan reaping |
| **N–Q** | Phases `05–06` (`05.1–05.4`, `06.1–06.3`) | **Partial** (`backup_full_stack.py` refactor, `vm_live` wiring, pack manifests, consumer conversions yes) | Disposable v3 data copy for migration rehearsal; virtualization-capable runner to execute all **40+ live language + browser fixtures** |
| **R–S** | Phase `07` (`07.1–07.4`) | **Partial** (`installer.nsh`, `package.json`, `build-electron.mjs`, `updater.ts`, `maintenance.ts`, UI copy yes) | **PE / Authenticode code-signing certificate** (EV/OV HSM or cloud signing), clean Windows 11 VMs for offline/UAC/reboot/upgrade/uninstall tests, and Microsoft Store Partner Center access |
| **T–U** | Phase `08` (`08.1–08.4`) | **Partial** (footprint audit, `08A` code/template removals, test ports yes) | **Owner decision on `08B`** (keep or retire Linux CI/OCI/Helm) + **budgeted self-hosted Windows Hyper-V CI runners** before retiring `live-stack-gate.yml` / `qualification.yml` |
| **V–W** | Phase `09` (`09.1–09.4`) | **Partial** (doc updates, `scripts/document_control.py`, evidence index yes) | **72-hour soak window** on signed candidate, independent human security review, **PolyForm Noncommercial 1.0.0** legal/commercial decision, and Microsoft partner demo scheduling |

### Program Cost & External-Dependency Budget (`GAP-38`)

Complete and approve this budget table at Gate `D0-Provisional` / `D0-Ratified` so Day-1 procurement does not stall downstream waves:

| Cost Item | Type | Purpose / Phase | Procurement Lead-Time | Est. Budget / Cap | Approved? |
|---|---|---|---|---|---|
| Self-hosted Windows Hyper-V CI runner(s) (nested virt, `--ephemeral`) | Recurring OpEx | `08A` `live-stack-gate` / `qualification` | 1–2 wks | `$TBD/mo` | `[ ]` |
| Clean Win 11 Pro / Ent / Home test VMs (16 GB & 32 GB) | One-time / OpEx | `01.1–01.4`, `07`, `Q01–Q08` | 3–5 days | `$TBD` | `[ ]` |
| Azure Trusted Signing (Artifact Signing) or OV/EV HSM cert | Recurring | `07.1`, `Q10` | 1–3 wks (identity vetting) | `$TBD/yr` | `[ ]` |
| Pack CDN / object storage egress (21 signed packs + deltas) | Recurring OpEx | `06.1`, `GAP-29` | 1–2 days | `$TBD/mo` | `[ ]` |
| Independent external security review (Rust broker IPC + VM isolation) | One-time | `09.1`, `Q10` | 2–4 wks lead | `$TBD` | `[ ]` |
| Legal review (PolyForm 1.0.0 commercial terms + GPLv2/v3 source offer) | One-time | `09.3`, `Q10` | 1–3 wks | `$TBD` | `[ ]` |

### First 5 Immediate Actions Checklist (Day 1 After Gate D0 Approval)

1. [ ] **Reconcile checkout & preserve local work (`00.1`):** Back up untracked root files and `M apps/mission-control/next-env.d.ts`, archive/tag superseded `docs/EMBEDDED_ENGINE_PLAN.md` (WSL2/Moby draft), and fast-forward local `main` from `0fe81d3e` to `origin/main` (`768027d2`) so PR #853 doc preimages align cleanly.
2. [ ] **Fix standalone inventory export (`00.2` / `00.3`):** Update `scripts/export_agent_model_inventory.py` to add repo root + `shared_runtime` to `sys.path` (and pin `httpx` in `ci.yml` `release-trust` `L792-L795`), fix `Makefile:173`, keep `scripts/production_review_audit.py:506,513` (`REL-002`) green, and verify **70/70** agents export cleanly + restore on a separate runner.
3. [ ] **Dispatch autonomous parallel prep (`02.1–02.2`, `05.2`, `06.3` prep):** Without waiting for Windows VMs, open isolated branches for (a) fixing `runtime-provider.test.ts:201-206` & `electron-bridge.ts` IPC typing + drafting `contracts/runtime/` `(proposed)`, (b) scaffolding `runtime/` `(proposed)` Rust workspace, and (c) planning `redis.conf:22` / `local_artifact_store.py` / `backup_full_stack.py` refactors.
4. [ ] **Provision human-gated Windows infrastructure & decisions:** Request (a) clean Windows 11 **Pro, Enterprise, and Home** test VMs with nested virtualization (16 GB & 32 GB profiles), (b) a **PE / Authenticode signing certificate**, (c) budget/specs for **self-hosted Hyper-V CI runners**, and (d) Kevin's explicit call on **Phase `08B`** (Linux CI/OCI/Helm retention vs. retirement), **installer privilege model** (`perMachine: true` vs. split broker), and **PolyForm 1.0.0 commercial rights**.
5. [ ] **Freeze baseline & publish Wave 0 report (`00.4`):** Record sanitized baseline fixtures (build, repair, port, cancel, blocked) + known v3 bug list on the reference commit, capture initial swarm spend/runner metrics, and deliver the Day-1 status report authorizing Wave 2 (`experiments/windows-runtime/` `(proposed)`).
