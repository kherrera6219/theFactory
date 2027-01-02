# Phase 04 Disposable Job VM & Dependency Intake Isolation Evidence (2027-01-01)

Document version: 1.0.0
Last updated: 2027-01-01
Status: Draft
Audience: Maintainers, swarm coordinators, implementation agents and reviewers

- **Branch / Base Commit:** `v4/phase-4-job-vm-isolation` (base `HEAD` `1ecb7a0e84264f6aaa9c0fbaa427bfdc1755bdb1`, `pyproject.toml` version `3.1.1`)
- **Prior Merged Checkpoints:**
  - **PR #859 (`db9dbeb4c77c8300d8f12b7ac03e990f95e98d9a`):** Phase 02 Rust runtime control & authenticated local IPC merged.
  - **PR #860 (`1ecb7a0e84264f6aaa9c0fbaa427bfdc1755bdb1`):** Phase 03 supervised trusted services + Phase 0/2/3 audit remediation merged (**33/33 CI green**).
- **Work Orders Covered:**
  - `04.1` — Draft 2020-12 disposable Job VM contract (`sibling_vm`), Rust/Python validators, broker validation, and `supervisor --validate-job` live Python→Rust cross-check
  - `04.2` — Separated offline dependency intake (`10`-host HTTPS allowlist, locked versions + SHA-256, `no_scripts=True`, `/deps:ro` staging, `intake-manifest.json`)
  - `04.3` — Guest seccomp hardening (`CLONE_NEWTIME`, `TIOCSTI`/`TIOCLINUX`, residual syscall audit), `sandbox_compose.py` `ulimits` parity, and `GAP-26` exact-origin inspector bridge + loopback-only live preview proxy
  - `04.4` — `AUD-04` pure-Rust safe USTAR quarantine extractor, `JobVmRegistry` + `4 MiB` stream truncator + crash-safe orphan reconciliation, `supervisor --extract-quarantine` / `--reconcile-orphans`, and **live WHPX isolation probe (7/7 PASS)**
- **Companion Machine-Readable Artifacts:**
  - [phase-04-exit.json](phase-04-exit.json)
  - [experiments/windows-runtime/results/phase4_job_vm_isolation_2027-01-01.json](../../experiments/windows-runtime/results/phase4_job_vm_isolation_2027-01-01.json)
  - Prior phase baseline: [phase03_supervised_services_2027-01-01.md](phase03_supervised_services_2027-01-01.md)

> **Honest scope note:** All Phase 04 deliverables and the live WHPX isolation probe (**7/7 PASS**) were executed on the primary **Windows 11 Home x64** development PC with zero Docker, zero WSL, and zero host Python substitution. **The external Windows SKU matrix (`Windows 11 Pro`, `Enterprise` with Credential Guard ON, `Smart App Control ON`, `16 GB RAM host`) and multi-host vSwitch matrix are NOT claimed tested here and remain tracked on the Microsoft Partnership Make-Ready List in [CURRENT_TODO.md](../CURRENT_TODO.md).**

---

## 1. Deliverables Summary (`04.1`–`04.4`)

### 1.1 Job VM Contract & Cross-Language Validation (`04.1`, `GAP-24`, `AUD-16`)

- `contracts/runtime/v1/job-contract.schema.json` (documented in `contracts/runtime/README.md`) — Draft 2020-12 strict schema (`additionalProperties: false`), enforcing `sibling_vm` topology, resource/rlimit parity floors, `AUD-16` deny CIDRs, `GAP-26` preview metadata, and `JobResult`.
- `runtime/crates/runtime-core/src/job_contract.rs` — matching serde types, `canonical_multi_service_deny_cidrs`, `parse_job_descriptor`, `validate_job_descriptor`, and unit tests (**zero `unsafe` in `runtime-core`, zero new crates**).
- `runtime/crates/broker/src/lib.rs` — added `BrokerError::InvalidJobContract`, `validate_job_vm_descriptor`, and `validate_job_vm_json` (existing `BrokerVerb` unchanged).
- `runtime/crates/supervisor/src/{lib.rs,main.rs}` — added `validate_job_file` and strict CLI verb `--validate-job`.
- `services/orchestrator/orchestrator/job_vm_contract.py` (`628` lines) — frozen dataclasses (`JobDescriptor`, `JobResourceBudget`, `JobNetworkPolicy`, `JobServiceSpec`, `LivePreviewSpec`, `JobResult`, `JobValidationError`), `validate_job_descriptor()`, `build_single_service_job()`, `build_multi_service_job()`, `REQUIRED_DENY_CIDRS` (`AUD-16`, incl. `169.254.169.254/32`, `fd00:ec2::254/128`, `168.63.129.16/32`), and `to_schema_dict()` matching the schema 1:1 (default `subnet_cidr="172.31.250.0/24"` for `multi_service`).
- `services/orchestrator/orchestrator/job_vm_runner.py` (`304` lines) — `truncate_output_stream()` (`4 MiB` cap + `\n[sandbox output truncated at 4 MiB]\n`), `verify_runner_capabilities()` (no Docker required; never falls back to host execution), and list-argv `shell=False` timeout-bounded `subprocess.run` bridges (`validate_job_via_supervisor`, `extract_quarantine_via_supervisor`, `reconcile_orphans_via_supervisor`).
- **Live Python→Rust cross-check:** Both `single_service` and `multi_service` Python-generated descriptors passed compiled `runtime/target/debug/thefactory-supervisor.exe --validate-job` with exit `0` (`--bad-flag` and missing-arg exited `2`).

### 1.2 Offline Dependency Intake (`04.2`)

- `services/orchestrator/orchestrator/dependency_intake_offline.py` (`482` lines) — zero `subprocess` import; enforces:
  - `10`-host HTTPS-only `APPROVED_OFFLINE_REGISTRIES` (rejects IP literals, credentials, ports, queries, fragments, and path traversal).
  - Locked versions and required `sha256:<64 hex>` digests with per-artifact, bundle, and count caps.
  - Strict `no_scripts=True` (fails closed on `allow_scripts=True`).
  - Symlink/regular-file checks, `/deps:ro` staging compatible with `dependency_provisioner_shared_cache.py`, and hashed `intake-manifest.json` writer/verifier.

### 1.3 Seccomp Hardening, Compose Parity & `GAP-26` Preview Isolation (`04.3`, `AUD-17`, `AUD-43`, `GAP-26`)

- **`deploy/sandbox-seccomp.json` (`7` rules updated):**
  - Removed `adjtimex`, `fanotify_mark`, and `modify_ldt`.
  - Retained `memfd_create` (documented rationale in `test_sandbox_hardening.py`: required by glibc/Python/JIT runtimes in read-only zero-NIC sandbox).
  - Updated `clone` mask from `2114060288` (`0x7e020000`) to **`2114060416` (`0x7e020080`)**, adding **`CLONE_NEWTIME`**.
  - Added `SCMP_ACT_ERRNO` (`errnoRet: 1`) deny rules on `ioctl` (`index: 1`, `SCMP_CMP_EQ`) for **`21522` (`TIOCSTI`)** and **`21532` (`TIOCLINUX`)**, leaving normal `ioctl` allowed.
- **`services/orchestrator/orchestrator/sandbox_compose.py` (`444` lines):** `memswap_limit == mem_limit` already enforced on `main`; added `ulimits` parity (`nofile: {soft: 1024, hard: 2048}`, `nproc: {soft: 512, hard: 512}`) on every multi-service entry (`test_compose_hardening.py`).
- **`GAP-26` Mission Control Preview Isolation (`6` modified / `2` created TS files):**
  - `apps/mission-control/app/api/local/_lib/preview-inspector-bridge.ts` — added `validatePreviewTargetOrigin` (rejects `"*"`, `"null"`, credentials, paths/queries/fragments, non-`http:`/`https:`, non-canonical origin), made `targetOrigin` required in `buildPreviewInspectorBridgeScript(bridgeNonce, targetOrigin)`, replaced wildcard `postMessage(..., "*")` with exact `TARGET_ORIGIN`, and enforced `event.origin !== TARGET_ORIGIN` on incoming parent→iframe messages.
  - `apps/mission-control/app/api/local/preview/[token]/[missionId]/[[...asset]]/route.ts` — derived exact `targetOrigin` via `resolveInspectorTargetOrigin(request)` using `request-origin-guard` helpers against loopback + `MISSION_CONTROL_ALLOWED_HOSTS`, rejecting spoofed Host headers/ports and untrusted origins with HTTP `403` while preserving loopback aliases.
  - `apps/mission-control/app/api/local/_lib/preview-sessions.ts` & `preview/route.ts` — added `PreviewSessionKind = "static" | "live_vm"`, tagged `startPreviewSession` as `"static"`, normalized legacy shared-store records to `"static"`, and serialized `kind`.
  - `apps/mission-control/app/api/local/_lib/live-preview-proxy.ts` (new) — reusable Node `http` loopback-only reverse proxy (`createLivePreviewProxy`) binding strictly to `127.0.0.1:0`, validating loopback-only upstream (`127.0.0.1`/`::1`) and ports `1024..65535`, enforcing 64-hex token via `crypto.timingSafeEqual` (path prefix stripped before upstream, or `x-live-preview-token`), enforcing TTL `<= 15m` with idempotent single-shot `onTeardown` on stop/expiry/fatal error, stripping `X-Desktop-Auth`/`Authorization`/`Cookie`/`Proxy-Authorization`/`X-Live-Preview-Token` on HTTP and WS upgrades, injecting strict CSP (`sandbox allow-scripts allow-forms allow-pointer-lock allow-modals`, `frame-ancestors <exact allowedHostOrigin>`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`, guarding WS upgrades on exact `Origin` + token, returning non-leaking `502` JSON on upstream failure, and destroying all sockets cleanly on `stop()`.
  - `apps/mission-control/app/api/local/_lib/preview-inspector-bridge.test.ts`, `preview/route.test.ts`, and `live-preview-proxy.test.ts` (new, `5` real-loopback-socket tests).

### 1.4 Quarantine Extractor (`AUD-04`), Job Lifecycle & Supervisor Verbs (`04.4`)

- `runtime/crates/runtime-core/src/quarantine.rs` — pure-Rust USTAR tar reader & safe extractor into an empty non-symlink directory, rejecting special/link/GNU/PAX entry types, traversal/absolute/UNC/drive/ADS/DOS device names/trailing dot-space/control chars/collisions/duplicates/bad checksums/truncated archives/trailing smuggling/depth/count/size limits/paths `>= 240` chars, with rollback, `symlink_metadata` checks, and SHA-256 manifest receipt.
- `runtime/crates/runtime-core/src/job_lifecycle.rs` — `JobVmRegistry` with validated state transitions and atomic JSON persistence, `truncate_job_stream` matching `sandbox_exec.py`'s `4 MiB` marker (`\n[sandbox output truncated at 4 MiB]\n`), and crash-safe symlink-free `reconcile_orphan_jobs`.
- `runtime/crates/supervisor/src/{lib.rs,main.rs}` — added `extract_quarantine_file`, `reconcile_orphans_dir`, `--extract-quarantine`, and `--reconcile-orphans` (with `3` new integration tests in `runtime/crates/supervisor/tests/integration.rs`).

---

## 2. Live WHPX Isolation Probe (`04.4`, 7/7 PASS)

Executed via `experiments/windows-runtime/phase4_job_vm_isolation_probe.py` against real QEMU `program_files` + WHPX + `.cache/guest/` Debian 12 Bookworm `glibc 2.36` (kernel `6.1.0-61-cloud-amd64`), recorded in [phase4_job_vm_isolation_2027-01-01.json](../../experiments/windows-runtime/results/phase4_job_vm_isolation_2027-01-01.json).

- **Integrity & mode:** `status: "PASS"`, `execution_mode: "qemu_whpx_debian12_bookworm_glibc"`, `qcow2_overlay_used: true`, `docker_used_at_runtime: false`, `host_python_substituted_for_guest: false`, `guest_exit_code: 0`, `isolation_run_ms: 1912.139`
- **Base image digest unchanged:** `base_image_sha256_before` == `base_image_sha256_after` == `6738d297949813ca7e3b9613b98115517c5c0122ca697457c69c5a6f13c53348` (`base_image_unmodified: true`)

| Check | Result | Measured Evidence |
| --- | --- | --- |
| `ro_root_blocks_writes` | PASS | `root_ro: true`, `write_blocked: true`, `errno: "EROFS"` |
| `tmp_writable_and_exec` | PASS | `writable: true`, `tmp_bytes: 67108864` (`64 MiB`), `exec_rc: 0`, `exec_stdout: "TMP_EXEC_OK"` |
| `zero_host_drives_or_secrets` | PASS | `leaked_env: []`, `visible_host_paths: []` |
| `outbound_egress_blocked` | PASS | `net_ifaces: ["lo"]` (`-nic none`), `1.1.1.1:443`: `ENETUNREACH`, `169.254.169.254:80`: `ENETUNREACH` |
| `posix_rlimits_enforced` | PASS | `nofile: [1024, 2048]`, `nproc: [512, 512]`, `core: [0, 0]`, `fsize: [67108864, 67108864]`, `fsize_exceed_blocked: true` |
| `output_cap_4mib_truncated` | PASS | `raw_bytes_seen: 4259840`, `bounded_length: 4194304`, `max_output_bytes: 4194304`, `truncated: true`, `marker_present: true`, `duration_ms: 1582.314` |
| `overlay_disposed_and_orphan_reaped` | PASS | `total_disposed: 5`, `active_remaining: 0`, `leftover_files: []`, `all_deleted: true`, `orphan_reconcile.reaped_dirs: ["job-orphan-sim"]`, `remaining_entries: []` |

---

## 3. Automated Verification Gates

### 3.1 Rust Workspace (`runtime/`)

| Gate | Result | Exit Code |
| --- | --- | --- |
| `cargo fmt --manifest-path runtime/Cargo.toml --check` | Clean | `0` |
| `cargo clippy --manifest-path runtime/Cargo.toml --workspace --all-targets --locked -- -D warnings` | Clean | `0` |
| `cargo test --manifest-path runtime/Cargo.toml --workspace` | **`92 passed, 0 failed`** (`broker`: `3`, `runtime-core`: `61`, `runtime-windows`: `15`, `supervisor` bin: `1`, `supervisor` integration: `12`, doc-tests: `0`) | `0` |
| `cargo deny --manifest-path runtime/Cargo.toml check` | `advisories ok, bans ok, licenses ok, sources ok` (existing unused license allowance & `syn` 2/3 warnings only) | `0` |
| `cargo audit -f runtime/Cargo.lock` | `96` deps, `1729` advisories loaded, **`0` vulns** | `0` |

### 3.2 Python (`services/orchestrator/`, `tests/`, `experiments/`)

| Gate | Result | Exit Code |
| --- | --- | --- |
| `ruff check` (`8` created/modified Python files) | Clean | `0` |
| `mypy` (`4` production Python files) | `Success: no issues found in 4 source files` | `0` |
| `pytest` (`4` targeted files incl. `test_enterprise_structural_guards.py`) | **`85 passed, 0 failed`** | `0` |
| `run_mutation_check.py --min-score 80 --max-mutants-per-file 6` | **`67/79 = 84.8%` PASS** | `0` |
| JSON parse (`deploy/sandbox-seccomp.json` + probe result JSON) | OK | `0` |
| Live Python→Rust `--validate-job` cross-check | `single_service` + `multi_service` PASS | `0` |

### 3.3 TypeScript (`apps/mission-control/`)

| Gate | Result | Exit Code |
| --- | --- | --- |
| `vitest` (`7/7` files) | **`29/29 passed`** (`preview-inspector-bridge.test.ts` `4`, `live-preview-proxy.test.ts` `5`, `preview/route.test.ts` `4`, `local-routes.test.ts` `8`, `usePreviewInspectorBridge.test.ts` `1`, `LivePreviewPane.test.tsx` `3`, `company-ui.test.ts` `4`) | `0` |
| `tsc --noEmit` | Clean | `0` |
| `eslint --max-warnings=0` (`8` created/modified TS files) | Clean | `0` |

---

## 4. Remaining External Scope

- External Windows SKU matrix (`win11_pro`, `win11_ent_cg`, `win11_sac_on`, `win11_16gb`) and multi-host vSwitch matrix remain tracked on the **Microsoft Partnership Make-Ready List** in [CURRENT_TODO.md](../CURRENT_TODO.md).
- Production code signing, clean-install VM verification, 72-hour soak, independent security review, and Partner Demo rehearsal remain deferred per that list.
