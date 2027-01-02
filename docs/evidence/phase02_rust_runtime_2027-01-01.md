# Phase 02 Rust Runtime Control & Authenticated Local IPC Evidence (2027-01-01)

Document version: 1.0.0
Last updated: 2027-01-01
Status: Draft
Audience: Maintainers, swarm coordinators, implementation agents and reviewers

- **Branch / Base Commit:** `v4/phase-2-rust-runtime` (base `HEAD` `eb30d90f50b59e3d31c15916556311b7cbe6802a`, `pyproject.toml` version `3.1.1`)
- **Work Orders Covered:**
  - `02.1` — Private versioned JSON Schema Draft 2020-12 IPC contract (`contracts/runtime/`) + deterministic Python generator & drift checks (`AUD-29`)
  - `02.2` — Small Rust workspace (`runtime/`, 4 crates: `runtime-core`, `runtime-windows`, `supervisor`, `broker`) with zero C#/C++ (`AUD-26`, `AUD-27`, `GAP-17`, `GAP-18`)
  - `02.3` — Staged shadow-mode TypeScript client (`apps/mission-control/electron/runtime-supervisor-client.ts`) behind `THEFACTORY_USE_RUST_SUPERVISOR=1` (default OFF), plus `diagnostics.ts` redaction (`AUD-20`), `output-folders.ts` fail-closed Windows path guard (`GAP-19`), `window-lifecycle.test.ts` invariants (`AUD-19`), and `ci.yml` `rust-runtime` job
  - `02.4` — Win32 user-SID ACL'd named pipe IPC, exclusive OS lock, DPAPI secret storage, caller identity checks, live dynamic loopback port allocation (`GAP-18`), and detached daemon lifecycle (`GAP-17`)
- **Companion Machine-Readable Artifacts:**
  - `docs/evidence/phase-02-exit.json`
  - `reports/phase-exits/phase-02.json` (gitignored mirror at `.gitignore:62`, byte-identical to `docs/evidence/phase-02-exit.json`)
  - Prior phase baseline: [phase01_windows_feasibility_2027-01-01.md](phase01_windows_feasibility_2027-01-01.md)

---

## 1. Deliverables Summary (`02.1`–`02.4`)

### 1.1 Versioned Runtime IPC Contract (`02.1`, `AUD-29`)

- `contracts/runtime/v1/runtime-ipc.schema.json` — Draft 2020-12 single source of truth (`x-protocol` version `1.0`, `max_frame_bytes: 1048576`, `pipe_prefix: "\\\\.\\pipe\\thefactory-runtime-"`).
  - Covers all 8 verbs: `probe`, `install`, `start`, `status`, `stop`, `repair`, `remove`, `cancel`.
  - Enforces 15 typed error codes, loopback-only `RuntimeEndpoints`, `additionalProperties: false` on `RuntimeRequest`, `RuntimeResponse`, and all 8 verb payloads, and `allOf` `if`/`then` verb-to-payload discrimination.
- `contracts/runtime/README.md` — contract documentation and versioning rules.
- `scripts/gen_runtime_contract.py` — pure stdlib deterministic LF generator with `--check` drift detection.
- `apps/mission-control/app/lib/types/runtime.gen.ts` — generated TypeScript types and constants (135 lines).
- `tests/scripts/test_gen_runtime_contract.py` — 6 passing tests.

### 1.2 Rust Runtime Workspace (`02.2`, `02.4`, `AUD-26`, `AUD-27`, `GAP-17`, `GAP-18`)

- `runtime/rust-toolchain.toml` — pinned `1.101.0`, `rustfmt`, `clippy`, `x86_64-pc-windows-msvc`.
- `runtime/deny.toml` — `cargo-deny` v0.22 policy (allowlist, `private.ignore = true`, `allow-wildcard-paths = true` for workspace path deps).
- `runtime/Cargo.toml` + `runtime/Cargo.lock` — resolver 2, edition 2021, workspace lints (`unsafe_op_in_unsafe_fn = "deny"`, clippy `all`/`pedantic`/`unwrap_used`/`expect_used`/`panic` = `deny`, `indexing_slicing = "warn"`), thin-LTO release profile, exact audited deps, minimal `windows-sys` 0.59 features only, zero C# or C++.
- Four crates:
  - **`runtime-core`** (`#![forbid(unsafe_code)]`): `protocol.rs` (Draft 2020-12 DTOs, 15 `ErrorCode`s, 8 verbs, `#[serde(deny_unknown_fields)]`, 4-byte BE 1 MiB framing, `negotiate_version`), `state_machine.rs` (single-owner `installation_id`, monotonic `fencing_epoch`, SHA-256 manifest digest check, fail-fast non-retryables, bounded 3-in-300s crash-restart -> `Degraded`, graceful `stop`/`cancel`), `redaction.rs` (`AUD-20` secret/PII scrubber + `Zeroizing<String>`), `endpoints.rs` (`127.0.0.1` validation, `netsh` excluded-range parser incl. `*` rows, dynamic port allocator `8100`/`8101`/`8102`/`47631`/`48000`), `probe_diff.rs` (shadow-mode comparator).
  - **`runtime-windows`** (`#![deny(unsafe_op_in_unsafe_fn)]`, `// SAFETY:` on every `unsafe` block): `pipe.rs` (overlapped Win32 named pipe with `FILE_FLAG_FIRST_PIPE_INSTANCE`, `PIPE_REJECT_REMOTE_CLIENTS`, SDDL `D:P(A;;GA;;;SY)(A;;GRGW;;;<owner-SID>)`, PID/SID/image caller verification, `FlushFileBuffers` before `DisconnectNamedPipe`, `WaitNamedPipeW` retry on `ERROR_PIPE_BUSY`), `lock.rs` (`dwShareMode = 0` OS exclusive lock), `dpapi.rs` (`CRYPTPROTECT_UI_FORBIDDEN`, app entropy, `Zeroizing<Vec<u8>>`), `whpx_probe.rs` (native `WinHvPlatform.dll!WHvGetCapability` + `vmcompute.dll` check + `GlobalMemoryStatusEx` + `GetDiskFreeSpaceExW` + Windows path sanitizer blocking POSIX/UNC/`..`), `ports.rs` (live TCP bind probe, `netsh` query, atomic temp+sync+rename `runtime-endpoints.json`).
  - **`supervisor`** (`#![forbid(unsafe_code)]`, binary `thefactory-supervisor.exe`): `--probe-json` and `--serve --install-id <id> --data-dir <dir> [--pipe-name <name>]`, detached daemon surviving client disconnect, graceful `stop` releasing lock.
  - **`broker`** (`#![deny(unsafe_op_in_unsafe_fn)]`, `// SAFETY:` on every `unsafe` block): fixed 4-verb allowlist, strict `%ProgramFiles%\theFactory\templates\<install_id>\...` validator, `harden_dll_search_path`, `strip_impersonate_privilege`, `restricted_service_sid_type`.

### 1.3 Electron / Mission Control Client, Hardening & CI (`02.3`, `AUD-19`, `AUD-20`, `AUD-40`, `GAP-19`)

- `apps/mission-control/electron/runtime-supervisor-client.ts` (new) — imports IPC types/constants strictly from `../app/lib/types/runtime.gen`; exports `isRustSupervisorEnabled`, `encodeRuntimeFrame`, `decodeRuntimeFrame` (`1 MiB` cap), `validateResponseVersion`, `defaultSupervisorPipeName`, `sendSupervisorRequest`, `runSupervisorProbeOnce` (`shell: false`), `compareShadowProbe`, and `RuntimeSupervisorError`.
- `apps/mission-control/electron/runtime-supervisor-client.test.ts` (new) — 15 tests covering feature gate, framing roundtrip & `> 1 MiB` rejection, version validation, pipe ID validation, local pipe send/timeout/oversized/bad-version, shadow-mode comparator (`x86_64`/`x64` normalization), and `diagnostics.ts` constants/redaction.
- `apps/mission-control/electron/diagnostics.ts` — exported `DIAGNOSTIC_BUNDLE_MAX_BYTES` (`50 MiB`), `DIAGNOSTIC_RETENTION_DAYS` (`14`), `redactDiagnosticText`, `redactDiagnosticPayload`; applied redaction in `writeCrashReport` and `recordProcessIncident`.
- `apps/mission-control/electron/window-lifecycle.test.ts` — added `AUD-19` invariants for hardened `webPreferences` on all `new BrowserWindow(...)` calls in `window-lifecycle.ts`, zero `<webview` tags in `electron/*.html` and non-test `electron/*.ts`, and `isTrustedIpcSender` fail-closed checks.
- `apps/mission-control/app/api/local/_lib/output-folders.ts` + `output-folders.test.ts` — added `isPosixGuestPath` / `assertHostCompatibleOutputPath` fail-closed guard wired into `missionOutputRoot`, `resolveMissionOutputFolder`, and `resolveRealOutputDirectory` (returns `null` on `win32`).
- `.github/workflows/ci.yml` — added `Verify runtime IPC contract types are in sync` step in `lint-test` and added `rust-runtime` job (`windows-latest`, pinned `actions/checkout` SHA + `rustup` `1.101.0`, `fmt`/`clippy`/`test`/`build`); `export-model-inventory`, `verify-model-inventory-handoff`, and `release-trust` untouched.

---

## 2. Automated Verification Gates

### 2.1 Contract Generator (`02.1`)

| Gate | Result | Exit Code |
| --- | --- | --- |
| `scripts/gen_runtime_contract.py --check` | Up to date, zero drift | `0` |
| `ruff check scripts/gen_runtime_contract.py tests/scripts/test_gen_runtime_contract.py` | All checks passed (`0` errors) | `0` |
| `pytest tests/scripts/test_gen_runtime_contract.py -q --no-cov` | `6 passed` | `0` |
| `npx tsc --noEmit` (contract stage) | Strict TS clean | `0` |

### 2.2 Rust Workspace (`02.2`, `02.4`)

| Gate | Result | Exit Code |
| --- | --- | --- |
| `cargo fmt --manifest-path runtime/Cargo.toml --all -- --check` | Clean | `0` |
| `cargo clippy --manifest-path runtime/Cargo.toml --workspace --all-targets -- -D warnings` | Clean (`pedantic`, `unwrap_used`, `expect_used`, `panic` = `deny`) | `0` |
| `cargo test --manifest-path runtime/Cargo.toml --workspace --locked` | **`38 passed, 0 failed`** (`runtime-core` 23 incl. `proptest`, `runtime-windows` 7 live Win32, `supervisor` 5 integration, `broker` 3) | `0` |
| `cargo build --manifest-path runtime/Cargo.toml --workspace --locked` | Clean (`runtime/target/debug/thefactory-supervisor.exe`) | `0` |
| `cargo deny --manifest-path runtime/Cargo.toml check` | `advisories ok, bans ok, licenses ok, sources ok` (warnings only for unused allowed licenses and transitive `syn` 2/3) | `0` |
| `cargo audit --file runtime/Cargo.lock` | `96` dependencies scanned, **`0` vulnerabilities** | `0` |

### 2.3 Electron / TypeScript & Audit Gates (`02.3`)

| Gate | Result | Exit Code |
| --- | --- | --- |
| `npm run lint` (`tsc --noEmit` + `tsc -p electron/tsconfig.json --noEmit` + `eslint app electron`) | `0` errors (1 pre-existing warning in generated `runtime.gen.ts:1:1` unused `eslint-disable`) | `0` |
| `npx tsc -p electron/tsconfig.test.json --noEmit` | Clean | `0` |
| `npm test` (Vitest) | **`134 passed (134)` files, `833 passed (833)` tests** | `0` |
| CI YAML check (`.github/workflows/ci.yml`) | `CI_YAML_OK 12` (`rust-runtime` present) | `0` |
| `scripts/production_review_audit.py` | **`23/23` checks passed** | `0` |

---

## 3. Live Cross-Runtime TypeScript <-> Rust E2E Verification (Windows 11 Home x64)

Executed on `2027-01-02T01:27:33.388Z` using Node `v26.1.0` (`win32`, `x64`) running the exact `apps/mission-control/electron/runtime-supervisor-client.ts` module (bundled to scratch via `esbuild` in `6 ms`) against the compiled `runtime/target/debug/thefactory-supervisor.exe`. No files were added to the repository; temporary data directories were deleted after verification; zero usernames, SIDs, or user-profile paths were recorded (`sanitized: true`).

### 3.1 Test A — One-Shot Probe (`--probe-json`) & Shadow-Mode Comparator

- `runSupervisorProbeOnce` completed in **`67.59 ms`** (`protocol_version: "1.0"`, `status: "ok"`, `error_code: "none"`).
- Live probe snapshot fields:
  - `os_caption`: `"Microsoft Windows (windows)"`
  - `arch`: `"x86_64"` (normalized to `"x64"` by `compareShadowProbe`)
  - `is_admin`: `false`
  - `whpx_available`: `true`
  - `hcs_status`: `"available"` *(see follow-up nuance below)*
  - `hyperv_wmi_status`: `"skipped_native_whpx"`
  - `recommended_backend`: `"whpx"`
  - `free_ram_mb`: `26676.7`
  - `free_disk_gb`: `168.93`
  - `port_conflicts`: `[8100, 8101, 8102]` (correctly detected live `v3.1.1` stack listeners!)
  - `excluded_port_range_count`: `9` (live `netsh int ipv4 show excludedportrange tcp` ranges)
- `compareShadowProbe` against recorded Win 11 Home baseline (`kind: "whpx"`, `ready: true`, `arch: "x64"`, without strict OS edition string): **`matched: true`, `diffs: []`**.
- `compareShadowProbe` with exact edition caption `os_caption: "Microsoft Windows 11 Home"`: **`matched: false`**, 1 diff:
  - `os_caption mismatch: ts=Microsoft Windows 11 Home rust=Microsoft Windows (windows)`

### 3.2 Test B — Live Win32 ACL'd Named Pipe RPC (`\\.\pipe\thefactory-runtime-p2-e2e-verify`)

Spawned `thefactory-supervisor.exe --serve --install-id p2-e2e-verify --data-dir <temp_dir>` (pipe ready in **`105.08 ms`**):

| Step | Request | Observed Result |
| --- | --- | --- |
| 1 | `probe` (`v1.0`, `fencing_epoch: 0`) | `status: "ok"`, `error_code: "none"`, `state: "stopped"`, `whpx_available: true`, `recommended_backend: "whpx"` |
| 2 | `status` (`v1.0`, `fencing_epoch: 0`) | `status: "ok"`, `error_code: "none"`, `state: "stopped"`, `fencing_epoch: 0` |
| 3 | `probe` (unsupported `protocol_major: 2, protocol_minor: 0`) | `status: "rejected_version"`, `error_code: "unsupported_protocol_version"`, `retryable: false`, `response_protocol_major: 1`, diagnostic `"unsupported protocol version 2.0; supported: 1.0"` |
| 4 | `start` (`v1.0`, `fencing_epoch: 5`, `company-lite`, valid 64-hex `manifest_sha256`) | `status: "ok"`, `error_code: "none"`, `state: "running"`, `fencing_epoch: 5`; dynamically avoided busy `8100`/`8101`/`8102` and allocated loopback URLs `api_gateway_url: http://127.0.0.1:8103`, `orchestrator_url: http://127.0.0.1:8104`, `protocol_bus_url: http://127.0.0.1:8105`, `embedded_ui_url: http://127.0.0.1:47631`, `live_preview_ephemeral_base: http://127.0.0.1:48000`; `runtime-endpoints.json` written atomically and matched response byte-for-byte (`endpoints_file_matched: true`) |
| 5a | `status` (stale `fencing_epoch: 4 < 5`) | `status: "error"`, `error_code: "stale_fencing_epoch"`, `retryable: false`, `state: "running"`, `fencing_epoch: 5` |
| 5b | `stop` (stale `fencing_epoch: 4 < 5`) | `status: "error"`, `error_code: "stale_fencing_epoch"`, `retryable: false`, `state: "running"`, `fencing_epoch: 5` (no state mutation or shutdown) |
| 6 | Detached lifecycle (`GAP-17`) | Client sockets closed; supervisor process stayed alive after `300 ms` (`detached_after_disconnect_alive: true`) |
| 7 | Reconnect + `stop` (`fencing_epoch: 5`, `drain_timeout_ms: 2000`) | `status: "ok"`, `error_code: "none"`, `state: "stopped"`, clean process exit **`exit_code: 0`**, `stdout_empty: true`, `stderr_sanitized: ""`, `temp_dir_cleaned: true` |

### 3.3 Honest Probe Refinements Deferred to Phase 03/04

Two non-blocking fidelity gaps were observed during live cross-runtime E2E (intentionally not patched in `runtime/` during Phase 02 Stage 3):

1. **`hcs_status` DLL loadability vs. live API query:** `runtime-windows/src/whpx_probe.rs` currently reports `hcs_status: "available"` by testing `LoadLibraryW("vmcompute.dll")` rather than calling `computecore.dll!HcsEnumerateComputeSystems`. Phase 01 empirically proved `HcsEnumerateComputeSystems` returns `0x8037011b` (`access_denied`) unprivileged on Windows 11 Home. **Follow-up (Phase 03/04):** invoke `HcsEnumerateComputeSystems` (or return `"dll_present_unprobed"` when skipped) so HCS status matches Phase 01 truth.
2. **`os_caption` edition specificity:** `runtime-windows/src/whpx_probe.rs` currently emits `"Microsoft Windows (windows)"` rather than reading the OS edition caption (e.g. `"Microsoft Windows 11 Home"` from the registry/WMI). **Follow-up (Phase 03/04):** populate exact edition caption so strict `compareShadowProbe` passes with `os_caption` set.

---

## 4. Safety & Strangler-Fig Rollback Notes

- **Feature gate default OFF:** `isRustSupervisorEnabled()` checks `THEFACTORY_USE_RUST_SUPERVISOR === "1"`. Leaving the variable unset keeps the existing TypeScript runtime control path active with zero behavioral change for users.
- **No Docker fallback in production `v4.0`:** Rust supervisor errors fail closed with typed `ErrorCode` values (`virtualization_disabled`, `ownership_lock_conflict`, `stale_fencing_epoch`, `digest_mismatch`, `unsupported_protocol_version`, etc.).
- **Zero C# / C++ added:** All native Windows API integration is implemented directly in Rust via `windows-sys` 0.59 behind `#![deny(unsafe_op_in_unsafe_fn)]` with `// SAFETY:` comments, while `runtime-core` and `supervisor` enforce `#![forbid(unsafe_code)]`.
- **Single-owner cutover scope:** Phase 02 delivers `02.3` shadow-mode parity and the authenticated IPC plane on Windows 11 Home x64. Full cutover from Docker Compose occurs in Phases 03 and 08A.
- **Deferred external gates:** Multi-SKU Windows validation (Pro/Enterprise/SAC ON/16 GB RAM), privileged broker multi-user UAC/code-signing tests, and PE signing remain tracked on the Microsoft Partnership Make-Ready List in [CURRENT_TODO.md](../CURRENT_TODO.md).
