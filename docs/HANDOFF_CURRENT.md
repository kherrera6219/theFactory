# Current Handoff

Document version: 2026.12.31
Last updated: 2026-12-31
Status: Canonical
Audience: Maintainers, operators, and AI coding agents

[Document ID TF-25-002](MASTER_INDEX.md#section-25)

**Documentation handoff for Gemini and contributors.** Use the [master index](MASTER_INDEX.md) for permanent IDs. Keep filenames stable. When changing a tracked guide, follow the [revision workflow](DOCUMENTATION_STANDARDS.md#maintainer-workflow) and commit the updated register, index and change log with the guide. Avoid mixing unrelated pending edits into a release. Knowledge pack manifests remain under the existing ingestion process.

**Source review follow-up — resolved (`dbf115c5`).** Both items were implemented and verified: `_advance_verified_to_complete` in `mission_flow_v2/lifecycle.py` now forces refreshed post-repair equivalence and security-compliance reports (`force_refresh=True` in `phases_delivery.py`) and enforces both readiness flags via `_record_verified_gate_block()`, and `protocol_bus_producer.py` signs messages with per-agent HMAC (`X-Agent-Signature`) when `AGENT_HMAC_SECRET_<NORM>` is configured. See [mission flow](MISSION_FLOW_V2.md) and [protocols](PROTOCOL_ENVELOPES.md).

> **Licensing transition — 2026-12-21.** The owner approved PolyForm Noncommercial 1.0.0 for current first-party material and separate commercial licensing. See [LICENSE_STRATEGY.md](LICENSE_STRATEGY.md). Preserve earlier MIT grants, third-party licenses, and historical notes. Future contributions use the current CLA. Existing installers need rebuilding before distribution under the new terms.

> **Knowledge Lake ownership - 2026-12-23.** All `33/33` packs (`500` playbooks) are ingested and live-verified at `$0.00` (`12/12` `knowledge/ingestion-acceptance.json` queries, `KL-01` offline preview, `KL-02` draft isolation, `KL-11` >200-row legacy keyword fallback across `294` rows, and `KL-12` language-neutral Go query). Optional lookup handling, offline precedence, and role-only matches are documented in [local test results](knowledge/V3_QC_RETEST.md). Remaining follow-ups: confirm DISA release versions for `P24-10`/`P24-11` and optional matched V2 vs V3 comparison.

> **Documentation handoff · 2026-12-20** — The [handbook](HANDBOOK.md) and [documentation plan](ENTERPRISE_DOCUMENTATION_PLAN.md) now cover all 12 phases. Independent qualification is pending. The [benchmark note](engineering-drafts/BENCHMARKS.md) records the 06:46 UTC snapshot and three unresolved results without attributing a cause. No new benchmark, code change or deployment is requested by this documentation work.

---

## Start here (2027-01-01) - `v4.0` Phase 5 Reversible State Migration & Recovery (`v4/phase-5-reversible-state-migration`)

- **Prior checkpoints merged to `main`:** PR `#860` (`1ecb7a0e`, Phase 03 + Phase 0/2/3 audit fixes, **33/33 green**), PR `#861` (`0948a6fd`, Phase 04, **33/33 green**), PR `#862` (`bce3c37b`, 49 Phase 3/4 audit fixes, **33/33 green**), PR `#863` (`abe44279`, 7 final Phase 4 fixes, **33/33 green**).
- **Phase 5 local deliverables, interop & PG16 rehearsal complete (`05.1`–`05.4`):** See [phase05_state_migration_2027-01-01.md](evidence/phase05_state_migration_2027-01-01.md) and [phase-05-exit.json](evidence/phase-05-exit.json).
  - **Inventory & quiesce barrier (`05.1`, `GAP-27`, `AUD-21`, `AUD-24`):** `state_migration.py` (`889` lines) covering Pillar 1–7 (`V018`–`V021`) + `V022` `llm_spend_reservations`, Git bare hubs + worktree `.git` pointer refusal, `%APPDATA%\theFactory Mission Control\` (`vault/vault.json`, `vault/vault-admin-key.dpapi` `same_user_dpapi_only: true`, `backend.env`, `embedded-port.json`, `bound-repos.json`), `minio-data`, `postgres-wal-archive`, Neo4j `workspace_code_graph` (`dump`/`rebuild_from_git`), `AUD-21` quiesce barrier blocking ambiguous spend, and `AUD-24` `DSAR_MISSION_ERASED` tombstone replay + `MissionDekRegistry` crypto-shredding.
  - **Encrypted streaming snapshot (`05.2`, `AUD-08`):** `shared_runtime/backup_encryption.py` (`827` lines, `TFBENV01` 64 KiB streaming `AES-256-GCM` + `Argon2id` `>= 65536 KiB` / `3` / `4` + raw KEK + live Windows DPAPI wrap/unwrap via `supervisor`) and `scripts/backup_full_stack.py` (`897` lines, `--transport {compose,direct}`, `--consistency`/`--snapshot-epoch`/`--pg-lsn`, `--minio-data-dir`/`--wal-archive-dir`, `--encrypt`, env-var secrets only).
  - **Restore, state machine & fencing (`05.3`, `AUD-35`, `AUD-40`):** Draft 2020-12 `contracts/runtime/v1/migration-state.schema.json`, `migration_state.rs` (`1089` lines), `dpapi.rs` (`610` lines), and `supervisor` 4 CLI verbs (`--validate-migration-state`, `--check-workspace-fence`, `--wrap-dek-dpapi`, `--unwrap-dek-dpapi`). Enforces `MigrationPhase` + `ConsistencyLevel` (`crash_consistent` rejected for live cutover), `AUD-35` `WorkspaceFenceLock`, `AUD-40` `cutover_committed_at` point-of-no-return, pre-restore disk/schema/digest/consistency gates, and idempotent double-import.
  - **Reconciliation, cold recovery & CLI (`05.4`, `AUD-22`, `GAP-28`):** `state_migration_reconcile.py` (`766` lines) + `scripts/migrate_v3_to_v4.py` (`373` lines, 8 dry-run-default subcommands) covering counts/cost totals, SHA-256 hash chains (`agent_action_events`, `mission_audit_reports`, `llm_usage_events`), PG sequence checks, `V016`/`V017`/`V021` trigger verification, `V3_TO_V4_MIGRATION_COMMITTED` tombstone, and `GAP-28` cold/offline recovery (`crash_consistent`).
  - **Gates & interop fixes (`#294` → `#296`):** Rust (`fmt`/`clippy --locked -D warnings`/`deny`/`audit` `96` crates / `0` vulns, **`118/118` tests**), Python (`ruff=0`, `mypy` Win32 + Linux = `0`, offline pytest **`32 passed`** targeted interop + **`62 passed`** full Phase 5 offline suite, mutation **`66/79 = 83.5%`**, disposable PG16 `V001`–`V022` **`41 passed, 0 skipped`** incl. `test_live_pg16_phase5_migration_rehearsal`, `0` leftover containers, `0` secret hits). Live Python↔Rust cross-checks (`--validate-migration-state`, `--check-workspace-fence` matrix `v4` `0`/`4`/`5`/`6` + `v3` `0`/`5`, Windows DPAPI wrap/unwrap round-trip) all **PASS** after fixing positional hex CLI args and inverted `min_epoch` predicate.
  - **Honest scope note:** Live customer `v3` Docker Desktop volume migration rehearsal and Enterprise KMS/TPM hardware escrow remain deferred to real deployment / Microsoft Partnership Make-Ready testing in [CURRENT_TODO.md](CURRENT_TODO.md).

## Earlier (2027-01-01) - `v4.0` Phase 4 Disposable Job VM & Dependency Intake Isolation (`v4/phase-4-job-vm-isolation`)

- **Prior checkpoints merged to `main`:** PR `#859` (`db9dbeb4`, Phase 02) and PR `#860` (`1ecb7a0e`, Phase 03 + Phase 0/2/3 audit remediation, **33/33 CI green**).
- **Phase 4 local deliverables & live WHPX isolation probe complete (`04.1`–`04.4`):** See [phase04_job_vm_isolation_2027-01-01.md](evidence/phase04_job_vm_isolation_2027-01-01.md), [phase-04-exit.json](evidence/phase-04-exit.json), and [phase4_job_vm_isolation_2027-01-01.json](../experiments/windows-runtime/results/phase4_job_vm_isolation_2027-01-01.json).
  - **Job contract & cross-language validation (`04.1`, `GAP-24`, `AUD-16`):** Draft 2020-12 `contracts/runtime/v1/job-contract.schema.json`, `job_contract.rs`, `job_vm_contract.py` (`628` lines), `job_vm_runner.py` (`304` lines), `broker` `BrokerError::InvalidJobContract`, and `supervisor --validate-job` (cross-checked live Python→Rust for `single_service` and `multi_service`, exit `0`).
  - **Offline dependency intake (`04.2`):** `dependency_intake_offline.py` (`482` lines, zero `subprocess` import): 10-host HTTPS allowlist, locked versions + `sha256`, `no_scripts=True` (fail-closed on `allow_scripts=True`), `/deps:ro` staging, and `intake-manifest.json`.
  - **Seccomp, compose parity & `GAP-26` preview isolation (`04.3`, `AUD-17`, `AUD-43`):** `deploy/sandbox-seccomp.json` (`clone` mask `0x7e020080` incl. `CLONE_NEWTIME`, `ioctl` blocks `TIOCSTI`/`TIOCLINUX`, removed `fanotify_mark`/`adjtimex`/`modify_ldt`, documented retaining `memfd_create`), `sandbox_compose.py` `ulimits` parity (`nofile` `1024:2048`, `nproc` `512:512`), exact-origin `preview-inspector-bridge.ts` (`403` on spoofed Host/port), and new loopback-only `live-preview-proxy.ts` (`127.0.0.1:0`, 64-hex timing-safe token, TTL `<= 15m`, stripped auth headers, strict CSP, WS origin+token guard, idempotent `onTeardown`).
  - **Quarantine extraction, lifecycle & live WHPX probe (`04.4`, `AUD-04`):** Pure-Rust USTAR `quarantine.rs`, `job_lifecycle.rs` (`JobVmRegistry`, `4 MiB` truncator, crash-safe orphan reconciliation), and `supervisor --extract-quarantine` / `--reconcile-orphans`. Live WHPX Debian 12 `glibc 2.36` probe **7/7 PASS** (`1912.139 ms`, base image SHA-256 unchanged, `RO` rootfs `EROFS`, `64 MiB` exec `/tmp`, `0` leaked env/host paths, `-nic none` `ENETUNREACH` incl. IMDS `169.254.169.254:80`, POSIX rlimits enforced, `4 MiB` truncation at `4194304` bytes, `5/5` disks disposed + `job-orphan-sim` reaped).
  - **Gates:** Rust (`fmt`/`clippy`/`deny`/`audit` `96` deps / `0` vulns, **`92/92` tests**), Python (`ruff`/`mypy` `0`, **`85/85` pytest**, mutation **`67/79 = 84.8%`**), TypeScript (`tsc`/`eslint` `0`, **`29/29` Vitest** across `7/7` files).
  - **Honest scope note:** External Windows SKU matrix (`Pro`, `Enterprise` w/ Credential Guard, `Smart App Control ON`, `16 GB` host) and multi-host vSwitch matrix remain on the **Microsoft Partnership Make-Ready List** in [CURRENT_TODO.md](CURRENT_TODO.md) and are not claimed tested here.

## Earlier (2027-01-01) - `v4.0` Phase 3 Supervised Trusted Services Without Compose (`v4/phase-3-supervised-services`)

- **Phase 3 local deliverables complete & verified (`03.1`–`03.4`; live multi-service Trusted VM boot & build/repair traversal pending Phase 04):** See [phase03_supervised_services_2027-01-01.md](evidence/phase03_supervised_services_2027-01-01.md) and [phase-03-exit.json](evidence/phase-03-exit.json) (mirrored byte-for-byte to gitignored `reports/phase-exits/phase-03.json`).
  - **Service manifests & determinism (`03.1`, `AUD-18`, `GAP-20`/`22`/`23`):** Draft 2020-12 `service-manifest.schema.json`, `company-lite` (`14` resident / `13` enabled / **`5,888 MB <= 6,144 MB`**), `full-6db` (`17` resident / `17` enabled / **`10,304 MB <= 12,288 MB`**), both `hermetic_verified: true` with `orchestrator` owning migrations/scheduling. `scripts/generate_service_configs.py --verify-deterministic`: **`30` files SHA-256 verified** (exit `0`).
  - **Python packaging, PKI & service hardening (`03.2`, `AUD-06`/`37`, `GAP-06`/`21`):** `pyproject.toml` `[build-system]` builds `thefactory-3.1.1-py3-none-any.whl` cleanly; `shared_runtime/paths.py` (`95%` cov), `shared_runtime/pki_bootstrap.py` (`92%` cov, 12-service ECDSA P-256 Root CA `0600` + dual-EKU/SAN leaves + dual-CA overlap), `tracing.py` forced failure spans + `flush_traces`, decoupled `app_lifecycle.py`/`proxy_helpers.py` optional-store probes, `local_artifact_store.py` desktop opt-in + HMAC + strict perms (`sec_17a4_compliant: false`), and `adapters_ollama.py` loopback guard. Gates: `ruff` `0`, `mypy` (`31` files) `0`, `130` pytest passed.
  - **Durable spend reservations (`03.3`, `AUD-23`/`38`/`40`):** Additive `V022_durable_spend_reservations.sql` + `spend_reservations_db.py` (`97.39%` cov, PgBouncer-safe `prepare_threshold=None`, `Decimal`, `pg_advisory_xact_lock`, flag `DURABLE_SPEND_RESERVATIONS_ENABLED` default `false`). Live disposable PG16: `8/8` passed in `2.77s`, incl. **20-way 2-process × 10-thread barrier concurrency** under `$1.00` cap (`10` admitted, `10` blocked, sum `$1.00`) and `ambiguous` cutover gate.
  - **Rust services, probe fixes & ordered drain (`03.4`, `AUD-36`):** `54/54` tests (`fmt`, `clippy::pedantic`, `deny`, `audit` `96` deps / `0` vulns). Closed both Phase 02 probe follow-ups: `--probe-json` now reports **`os_caption: "Microsoft Windows 11 Home"`** and **`hcs_status: "access_denied"`** (`whpx_available: true`, `recommended_backend: "whpx"`). Added `SetConsoleCtrlHandler`, `--validate-manifest`, and `--plan-drain` (`5` phases, **`30,000 ms`**, `pgbouncer` before `postgres`).
  - **Honest next step:** Full multi-service Trusted VM guest boot and build/repair mission traversal inside the guest (incl. populating drain phase 3 `job_vm_drain_and_destroy`) await **Phase 04** Job VM integration.

## Earlier (2027-01-01) - `v4.0` Phase 2 Rust Runtime Control & Authenticated Local IPC (`v4/phase-2-rust-runtime`)

- **Phase 2 complete (`02.1`–`02.4`: shadow-mode parity & live TS↔Rust Win32 named-pipe E2E PASSED on Win 11 Home x64):** See [phase02_rust_runtime_2027-01-01.md](evidence/phase02_rust_runtime_2027-01-01.md) and [phase-02-exit.json](evidence/phase-02-exit.json) (mirrored to gitignored `reports/phase-exits/phase-02.json`).
  - **Contract (`02.1`, `AUD-29`):** `contracts/runtime/v1/runtime-ipc.schema.json` (Draft 2020-12, `1.0`, `1 MiB` frame cap, 8 verbs, 15 error codes) + `scripts/gen_runtime_contract.py --check` (exit `0`, `ruff` clean, `6/6` pytest) + `apps/mission-control/app/lib/types/runtime.gen.ts`.
  - **Rust workspace (`02.2`, `02.4`, `AUD-26`/`27`, `GAP-17`/`18`):** `runtime/` (`1.101.0`, zero C#/C++, 4 crates: `runtime-core`, `runtime-windows`, `supervisor`, `broker`). All gates exit `0`: `fmt`, `clippy::pedantic`, **`38/38` tests** (`proptest` + live Win32 + detached integration), `build`, `cargo deny`, and `cargo audit` (`96` deps, `0` vulns).
  - **Electron client, hardening & CI (`02.3`, `AUD-19`/`20`, `GAP-19`):** `runtime-supervisor-client.ts` behind `THEFACTORY_USE_RUST_SUPERVISOR=1` (default OFF), `diagnostics.ts` redaction, `output-folders.ts` POSIX path guard on `win32`, `window-lifecycle.test.ts` `AUD-19` invariants, and `.github/workflows/ci.yml` `rust-runtime` (`windows-latest`) job + IPC drift check. Gates: `134/134` Vitest files (`833/833` tests), `lint` `0` errors, `production_review_audit.py` `23/23`.
  - **Live TS↔Rust E2E (`Node v26.1.0` ↔ `thefactory-supervisor.exe`):** `--probe-json` (`67.59 ms`, `whpx_available: true`, `recommended_backend: "whpx"`, `port_conflicts: [8100, 8101, 8102]`, `9` `netsh` ranges, `compareShadowProbe` matched without exact edition string) + live ACL'd named pipe (`105.08 ms` ready, `probe`/`status` OK, v`2.0` → `rejected_version`, `start` epoch `5` dynamically routed `8103`/`8104`/`8105`/`47631`/`48000` with atomic `runtime-endpoints.json`, stale epoch `4` rejected on `status` & `stop`, detached after disconnect, clean `stop` exit `0`).
  - **Honest Phase 03/04 follow-ups:** `runtime-windows/src/whpx_probe.rs` checks `vmcompute.dll` loadability (`hcs_status: "available"`) instead of `computecore.dll!HcsEnumerateComputeSystems` (`0x8037011b` unprivileged in Phase 01), and emits generic `os_caption: "Microsoft Windows (windows)"` instead of `"Microsoft Windows 11 Home"`. Full cutover from Docker Compose occurs in Phases `03`/`08A`.

## Earlier (2027-01-01) - `v4.0` Phase 1 Windows Isolation & WHPX Feasibility (`v4/phase-1-windows-feasibility`)

- **Phase 1 empirical feasibility recorded (`01.1`–`01.4`: Tier 1 + Tier 2 Debian 12 `glibc` **PASSED** on Win 11 Home x64; external SKU matrix pending; `D0-Provisional` retained):** See [phase01_windows_feasibility_2027-01-01.md](evidence/phase01_windows_feasibility_2027-01-01.md) and [phase-01-exit.json](evidence/phase-01-exit.json) (`experiments/windows-runtime/`).
  - **Live 3-way backend probe (Win 11 Home `10.0.26300` x64, 64 GB, VBS+HVCI ON, Defender RTP ON, SAC OFF, `IsUserAnAdmin=false`):** WHPX (`WinHvPlatform.dll`) **`available`** unprivileged (`Features=0x2ff`, `ExtendedVmExits=0x7fff`, `intel`, create/delete `0x00000000`); HCS (`computecore.dll`) **`access_denied`** (`0x8037011b`); Hyper-V WMI v2 **`excluded_on_edition`** (`0x80131500`).
  - **Two probe-logic discoveries:** (1) `PF_VIRT_FIRMWARE_ENABLED=false` under VBS — **`WHvGetCapability(HypervisorPresent) == 1` is authoritative**; (2) build `26300` reported `HypervisorPlatform=disabled` + `VirtualMachinePlatform=enabled`, yet live `WinHvPlatform.dll` and Tier 1 vCPU execution passed unprivileged (`uac_prompts=0`).
  - **Tier 1 native WHPX vertical slice (`passed`):** `OK`+`HLT` (`5.102 ms`), `ERR`+`AX=0xDEAD`+`UD2` (`exception_type=6`, `1.059 ms`, `host_impact="none"`), `JMP $` cancel (**`0.101 ms`**), and 5× cold-start/teardown (**`1.024 ms` median**, `+4.0 KiB` RSS delta, `20.45 MiB` peak WS, `5/5` clean).
  - **Tier 2 live Debian 12 Bookworm `glibc` Linux guest on WHPX (`PASS`):** QEMU `11.2.0` (`-accel whpx`, `-nic none`, zero Docker/WSL/UAC at runtime, Defender RTP ON, SHA-256 verified): `pass_python` (`2,758.746 ms`, `glibc 2.36`, kernel `6.1.0-61-cloud-amd64`, Python `3.11.2`, `net_ifaces=["lo"]`, RO root, `64 MiB` exec `/tmp`), `fail_python` (`1,281.958 ms`, exit `42`), `cancel_long_python` (**`30.655 ms` cancel latency**), 5× cold-start median **`2,044.602 ms`** (min `1,591.615 ms`, max `3,667.612 ms`), Defender-ON scratch write `0.769 ms` / dispose `1.070 ms`, `8/8` disks disposed.
  - **Pre-Phase-02 readiness:** Rust `1.101.0` (`clippy`, `rustfmt`, `cargo-deny 0.22.3`, `cargo-audit 0.23.0`) + VS 2022 C++ Build Tools installed locally; `scripts/write_ci_env.sh` updated to pre-create `0777` `.sandbox-workspace` directories fixing `perf-smoke` UID `10001` permission error.
  - **Owner decision (`2027-01-01`) — external gates deferred to Microsoft Partnership Make-Ready List:** Local development/testing continues on this Windows 11 Home x64 PC under `D0-Provisional`; the 4 external Windows SKUs (Pro x64, Enterprise x64 w/ Credential Guard, Smart App Control ON, 16 GB RAM host), clean-install VM/UAC/code-signing gates, DISA `P24-10`/`P24-11`, 72-hour soak, security/license reviews, and partner demo rehearsal are tracked under **Microsoft Partnership Make-Ready List** at the top of [CURRENT_TODO.md](CURRENT_TODO.md).
- **Next steps:** Begin **Phase 02** (`02.1` IPC contract, `02.2` Rust workspace `runtime-core`/`runtime-windows`/`supervisor`/`broker`, `02.4` ACL'd named pipe) on this PC immediately under `D0-Provisional`. Complete the Microsoft Partnership Make-Ready List before public distribution or Microsoft Partner Demo.
- **Frozen `v3.1.1` baseline preserved:** Local `backup/v3.1.1-docker` and annotated tag `v3.1.1` point to `768027d2`.
- **Master plan & Gate `D0-Provisional` ADRs registered:** [theFactory v4.0 Master Execution Plan (`TF-26-007`)](theFactory_v4_Master_Plan.md) and [ADR-0001](adr/ADR-0001-windows-virt-backend.md)..[ADR-0004](adr/ADR-0004-docker-retirement-scope.md) (`Status: Provisional`, authorizing Phase `01.1`–`01.4` measurements; `D0-Ratified` follows Tier 2 + remaining SKU matrix).
- **Phase 0 complete with only external/human gates deferred (`v4/wave-0-foundation` `3a3f9e2e`):** Recorded in [v311_baseline_2027-01-01.md](evidence/v311_baseline_2027-01-01.md) and [phase-00-exit.json](evidence/phase-00-exit.json) (mirrored in gitignored `reports/phase-exits/phase-00.json`):
  - **`00.1` GitHub rulesets (active):** `31062740` (`protect-backup-branches`: `refs/heads/backup/*` — `deletion`, `non_fast_forward`) and `31062741` (`protect-v3-tags`: `refs/tags/v3.*` — `deletion`, `non_fast_forward`, `update`), no bypass actors.
  - **`00.3` Live GitHub Actions fresh-runner handoff PASS:** Draft PR `#854`, run `53214193204`, jobs `164789742726` & `164789815745` (`ubuntu-26.04`), zip `sha256: 5d6215f3746388959acb88fdcf5989ca36605c90584bb8a46a18f1ed3accfc4a` matched, remote LF JSON `26,502` bytes `sha256: 23bfc44122409e67fc0424fae09c17310f680ca2f699c7989906ad5abb5a7327`, `70/70` `stable` agents, `blocked_agent_count=0`, `secret_hits=0`. (Earlier local Windows CRLF rehearsal was `27,390` bytes `sha256: 64102426032d5f589ed8d3fbcc33ab82c2095359e9947840f65f145ba86306da` — different OS line endings/timestamp, not byte-identical across OSes; each matched its own upload/copy digest.)
  - **`00.4` Live read-only + deterministic `$0.00` mission baseline PASS:** `21` `thefactory-app-*` containers (`2,107.78 MiB` / `22,528.0 MiB` idle RSS), `11/11` HTTP `200`, and **`248 passed / 0 failed / 0 skipped`** across all 5 provider-fixture scenarios (`new_build` 148, `repair` 23, `port` 6, `cancel` 12, `blocked_quarantine` 59) in `20.026s` (`paid_llm_calls: 0`).
  - **`00.5d-1` Pillow PyPI recheck:** `13.0.0` still latest on `2027-01-01` (`13.1.0` absent); 30-day waiver expires `2027-01-31`.
  - **`00.5e` Pillar 1–7 + disposable PostgreSQL 16.16 `V001`–`V021` dry-run PASS:** `92 passed` offline unit tests + live disposable PG16.16 (`499.14 ms` Pass 1 / `19.12 ms` Pass 2 idempotent, `39` tables, `6` non-internal triggers, `0` `NOT VALID` constraints, all 3 audit tables rejected `UPDATE`/`DELETE`/`TRUNCATE` with SQLSTATE `42501`, container removed, live stack untouched).
  - **Deferred external/human gates only:** `00.4` clean-install Windows VM verification & `00.5d-3` interactive UAC desktop uninstall/reinstall; `00.5d-2` DISA release confirmation for Knowledge Lake `P24-10`/`P24-11` (live paid-LLM runs remain optional / not executed at `$0.00` budget).
  - **Host virt discovery context (pre-Phase 01, expanded in Phase 01 above):** Win 11 Home `10.0.26300`, VBS+HVCI ON, Defender ON, SAC OFF, WHPX `WinHvPlatform.dll` PASS unprivileged, HCS `0x8037011b` denied, WMI v2 invalid namespace.
- **Active Wave 0 tracking:** See top of [CURRENT_TODO.md](CURRENT_TODO.md). Phase 5 (`GAP-07`) already landed in commit `81cea1d3`.

## Earlier (2026-12-31) - review findings fixed on `claude/code-review-checklist-5962f6` (PR #850)

The 128 findings from the v3.1.0 review have been worked through on this branch, on top of `v3.1.1`. Read [the report](reviews/findings-2026-12-30.md) for each item's outcome.

- **Merged into `main` via pull request 850 (`74fb14aa`).** The branch includes `main` through `768027d2`.
- **Checks:** backend 4,137 passed with 9 skipped; Vitest 802 passed; Playwright 53 passed; coverage 93.13% line and 82.08% branch.
- **Run Playwright on its own.** Under heavy load, single tests with 5-second waits can fail. Two full runs without other work passed.
- **Not tested:** the live stack and real model calls. Run a sprint, merge, epic and CTO review on a live stack before turning those flags on.
- **Open decisions:** whether to ship the Docker Compose plugin in the orchestrator image (epic checks report `compose_unavailable` without it), and whether to write restore scripts for the Neo4j and Milvus exports.

## Start here (2026-12-30) - `v3.1.1` Release (Phases 1–5 Remediation & Final Quality Gates)

Use this section as the clean entry point on **`v3.1.1`** (Phases 1–5 shipped on `origin/main` through `81cea1d3`, bumped to `v3.1.1` for desktop & container rebuild).

- **Phase 1 (`c5e91d53`) — Security & Isolation Hardening:** Tenant ABAC across `v3.1.0` routes (`routes/_deps.py`), strict Pydantic `RepoBindingSyncBody` mass-assignment fix, Mission Control gateway proxy `redirect: "manual"` / `session.role` / header stripping / path decode / SSE timeout scope, dedicated `DEPENDENCY_PROVISIONER_API_KEY` + prod `SANDBOX_RUNNER_API_KEY:?` & `MISSION_VAULT_ENCRYPTION_KEY:?`, `GIT_BRIDGE_ALLOWED_ROOTS` + hardened flags + async `execFile`, Night Shift fail-closed HMAC + audit events, and `ruff I001` fixes.
- **Phase 2 (`6748d518`) — Data, Migrations (`V001`–`V021`) & AI Loops:** Transactional `migrations.py` (`-- notx` opt-out for `CONCURRENTLY`), additive `V021_v310_integrity_indexes_and_constraints.sql` (`NUMERIC(12,6)`, FKs, CHECKs, `BEFORE TRUNCATE` trigger, JSONB expression indexes), `upsert_audit_report` `DO NOTHING` + re-select, GDPR DSAR (`V018`–`V020` + `.artifact-store/`), real Neo4j/Milvus/Qdrant backups + safe `--seed-canary` DR drill, atomic WAL `archive_command`, DeepWiki & Postmortem `MissionRecord` fixes, tenant-scoped Knowledge Lake lesson retrieval (`knowledge_lake.py` + `knowledge_lake_scope.py`), `check_prompt`/`redact_pii` on KL writes, and primary-read cost ledger & AI safety gates.
- **Phase 3 (`b45035fc`) — Reliability, Recovery & Locks:** Intake PEL/DLQ isolation (`runtime.py` + `runtime_intake_helpers.py`), delayed terminal marker/vault deletion, OS advisory git locks (`fcntl.flock`/`msvcrt.locking`) + refcounted `KeyedThreadLockPool`, unified `lifecycle.py` block recorders, atomic `support_delta_verdicts`, non-blocking Redis breaker snapshot cache, sprint dispatch event-loop fix + worktree rollback + lease, `docker-proxy` `DOCKER_PROXY_ALLOW_NETWORKS` + orphan network reaper, fail-closed Epic E2E + `BLOCKED` deadlock fix + `persist_intake_mission`, fail-closed rebased Merge Queue + lease renewal + stale recovery, CTO review verdict/lock/rollback, and Night Shift real `record_support_agent_action` signature + exception `spent_usd` + leader lease renewal + atomic proposal claim + `POST /missions/{id}/push-local-branch/confirm` split audit.
- **Phase 4 (`6d7994f4`) — UX, Error Honesty & Accessibility:** New `NightShiftConsolePane.tsx` mounted in `/alerts?tab=nightshift`, honest HTTP `409` disabled notices in `SprintBoardView.tsx`/`MergeQueuePanel.tsx`/`ProjectEpicsTab.tsx`, inline approval confirmation & removed hardcoded `decided_by` in `DecisionInboxPanel.tsx`/`ExecutiveDecisionInboxCard.tsx`, read-only web `RuntimeEnginePanel.tsx` honesty, `/projects` `try/catch` + `useConfirm(dangerous:true)` + `?tab=` sync + keyboard row buttons, `RepoRulesSuggestionBanner.tsx` error honesty, `PushLocalBranchModal.tsx`/`SprintPlannerModal.tsx` focus traps + 20 languages, RFC 9457 `parseError`, 60s SSE recovery probe, Command Palette `v3.1.0` deep links, `setup-wizard.html` contrast/alert/form/Ollama note, and 4 previously uncovered Pillar 4 UI unit test suites.
- **Phase 5 (`81cea1d3`) — Observability, Perf & CI Gates:** `metrics_v310.py` Prometheus counters + spans/log context across `v3.1.0` workflows, `structured_logging.py` `project_id`/`sprint_id`/`epic_id` extraction, Promtail `correlation_id`/`agent_id` metadata, Grafana `mission-lifecycle.json` `"prometheus"` UID, `deepwiki_atlas.py` batched `git cat-file --batch` + 25 MB cap, streaming `workspace_archive.py`/`local_artifact_store.py`, cached `indexer_treesitter.py` parser lookups, **33** new `v3.1.0` CI `--module-threshold` floors (**115** total), **14** mutation targets (`+4`: `nightshift_budget`, `workspace_git_worktree`, `merge_queue`, `local_artifact_store`), **18** `v3.1.0` UI components added to `vitest.config.mts`, `create_autospec` mock hardening in `test_pillar{3,4}`, and `e2e/v310-coding-company.spec.ts`.
- **Verified Live Quality Gates (`v3.1.0`, Phases 1–5):** Backend pytest **3,939** passed (`9` skipped, `0` failed; **93.13%** L / **81.76%** B / **90.48%** M, **8/8** packages, **115/115** CI module floors passing), **14** mutation targets (`scripts/run_mutation_check.py`), **783** Mission Control Vitest tests (**129** files; **91.49%** stmts / **80.57%** branch / **92.92%** funcs / **92.93%** lines), **53/53** Playwright E2E tests (including `e2e/v310-coding-company.spec.ts` WCAG 2.1 AA checks), **341** service/shared `mypy = 0`, `ruff = 0`, Mission Control ESLint/TSC (`0` errors/warnings), `export_openapi.py --check` PASS, `production_review_audit.py` **23/23** PASS. Migrations: `V001`–`V021`.

## Start here (2026-12-28) - `v3.1.0`: Local-First Internal Coding Company (7 Additive Pillars)

Use this section for the initial `v3.1.0` pillar rollout (`aa7627ea..8b8e0246`; superseded for live status and current gate numbers by **Start here (2026-12-30)** above).

- **All 7 Additive Pillars Landed on `main` (`aa7627ea..8b8e0246`) with Zero Regressions:**
  - **Stage 0 (`aa7627ea`):** Extracted `api_gateway/routers/registry.py`, modularized 4-locale i18n into `apps/mission-control/app/lib/i18n-catalogs/{en,es,fr,ar}.ts`, upgraded `workspace_git.py` `_write_git_exclude` for `git worktree` pointer files, and reserved 16 additive `EventType` entries and safe opt-in `v3.1.0` feature flags.
  - **Pillars 1 & 2 (`c8870389`, `V018`):** Direct local Git bare-hub binding & gated host branch push (`workspace_binding_api.py`, `host-git-bridge.ts`, `PushLocalBranchModal.tsx`, `ProjectRepoBindingCard.tsx`); CEO Sprint Board, parallel `git worktree` squads, shared-by-manifest dependency cache, and serialized validated merge queue (`sprint_planner.py`, `sprint_dispatcher.py`, `workspace_git_worktree.py`, `dependency_provisioner_shared_cache.py`, `merge_queue.py`, `SprintBoardView.tsx`, `SprintPlannerModal.tsx`, `MergeQueuePanel.tsx`).
  - **Pillars 3 & 4 (`b02b96b7`, `V019`):** Contract-locked full-stack Epics (`epic_contracts.py`, `epic_orchestrator.py`, `storage_epics.py`, `routes/epics.py`, `ProjectEpicsTab.tsx`) + hardened compose sandbox (`sandbox_runner_compose.py`, `sandbox_compose.py`); CTO inline PR diff review/repair (`cto_review_repair.py`, `routes/missions_review.py`, `CtoDiffReviewPane.tsx`) + sandbox-safe Live Preview DOM picker & Playwright workflow recorder (`workflow_playwright.py`, `routes/workflows.py`, `LivePreviewPane.tsx`).
  - **Pillars 5 & 6 (`d7768b01`):** Anchor-based `workspace.edit_hunks` (`tools_edit_hunks.py`), 20-language `tree-sitter` + delta-sync workspace indexing (`indexer_treesitter.py`, `indexer_delta_sync.py`), and `sandbox.diagnostics` (`tools_diagnostics.py`); Neo4j `CodeModule` DeepWiki (`deepwiki_atlas.py`, `routes/deepwiki.py`, `DeepWikiTab.tsx`), Pod E business-rule atlas (`pod_e_business_atlas.py`), approval-gated `AGENTS.md` rule staging (`repo_rules_ingestor.py`), and postmortem House Playbooks (`knowledge_postmortem.py`, `routes/knowledge_postmortem.py`).
  - **Pillar 7 (`9b4ff3b0`, `V020`):** CFO-capped Night Shift scheduler (`nightshift_budget.py`, `nightshift_jobs.py`, `nightshift_scheduler.py`, `storage_nightshift.py`, `routes/nightshift.py`), Executive Decision Inbox & Night Shift Console (`DecisionInboxPanel.tsx`, `ExecutiveDecisionInboxCard.tsx`, `NightShiftConsolePane.tsx` in `/alerts?tab=nightshift`), `deploy/docker-compose.company-lite.yaml` + `local_artifact_store.py`, and Electron `RuntimeProvider` / embedded WSL2 abstraction (`electron/runtime-provider.ts`, `electron/runtime-embedded-wsl2.ts`).
  - **Stage A Verification Fixes (`fc0aca23`, `8b8e0246`):** Refreshed OpenAPI specs & generated TS types; fixed `entrypoint_sweep.py` `PYTHONPYCACHEPREFIX=/tmp/pycache` inside `--read-only` Docker sandboxes, `indexer_ast_extractors.py` Python syntax-error fallback, `test_phase6_sustained_load.py` xdist rate-limit isolation, Neo4j `codemodule_composite_unique` test, and deterministic `CommandPalette` focus under parallel Playwright load.
- **Verified Quality Gates (`v3.1.0`):** `ruff` clean (`0` issues), CI `mypy` clean (**338** source files, `0` errors), **3,823** backend pytest passed (`9` skipped, `0` failed) at **92.50%** L / **81.38%** B / **89.74%** M (**8/8** packages, **82/82** CI module floors passing), **730** Mission Control Vitest tests (**112** files), Mission Control ESLint/TSC (`0` errors/warnings), **49/49** Playwright E2E (**18** WCAG 2.1 AA routes), `export_openapi.py --check` PASS, `production_review_audit.py` **23/23** PASS.
- **Version bumped to `3.1.0`** across `pyproject.toml`, `apps/mission-control/package.json` + `package-lock.json`, `shell-footer.tsx`, `deploy/helm/thefactory/Chart.yaml` + `values.yaml`, `api-gateway`, OpenAPI specs, generated Mission Control API types, architecture atlas, and canonical docs.

## Start here (2026-12-27) - `v3.0.0`: Full-Stack Audit Remediation & Enterprise Hardening Release

Use this section as the clean entry point on **`v3.0.0`**.

- **All 7 Remediation Domains + Test Sync Merged to `main` (PRs #824–#827, #844–#847):**
  - **Phase 1 — Mission Control (`#824`):** Distributed Redis operator-session revocation across 16 protected routes; fail-closed production vault with `slotId` AES-GCM AAD; pooled Redis shared state with atomic Lua rate limits & shared TOTP replay; `MISSION_CONTROL_TRUST_PROXY_HEADERS` IP gating; no 403→internal-key escalation; prod CSP without localhost; Electron IPC origin verification, 10 MB log rotation, and SHA-256 release verification; removed surprise QC-blocked auto-redirect (top CTA banner), localized `ErrorRecoveryCard`, `SkeletonLoader` adoption, server-side review receipts, `Open in VS Code`, and Next.js `standalone` Docker runtime (`node server.js` PID 1).
  - **Phase 2 — Orchestrator Pipeline, Agents & QC (`#825`, `#847`):** Real vendored `sandbox-test-{python,node,go}:1` images and crash-capturing Python sweep in `entrypoint_sweep.py`; `AgentDefinition.execution_mode`, normalized `RoleContract.allowed_tools` with runtime enforcement, structured `AGENT-44-ARCHITECT` `architecture_blueprint.v1`, and blocking `AGENT-60-VALIDATOR`; `data_classification` ContextVar propagation, `asyncio.Lock` sliced state, rollback-safe RQCA/polish pipelines (`testdata_manifest` preserved on QC skip), non-rubber-stamp `PodAuditAgent`, fail-closed security QC, and lockfile copyleft scanning.
  - **Phase 3 — Data, RAG, DSAR & Audit Trail (`#826`):** Fixed GDPR Art. 15/17/20 DSAR tables, per-table savepoints, lesson purge across PG/Qdrant/Milvus, paginated object-store erasure with honest legal-hold reporting, and full filesystem erasure; added `V017_audit_immutability_and_retention_hardening.sql` (`BEFORE UPDATE OR DELETE` immutability triggers, `CHAIN_PRUNE_ANCHOR`, `ON DELETE RESTRICT`); primary-only recovery reads, `list_missions_summary`, `safe_pg_json_dumps`, bounded Neo4j traversal; tenant-partitioned Knowledge Lake lessons and fail-closed embeddings (`x-goog-api-key` header, no hash-noise fallback).
  - **Phase 4 — Orchestrator Runtime, Routes, Sandbox & Provisioner (`#827`, `#847`):** Optional mirror stores decoupled from `/readyz` 503; resilient intake/bus consumers (`"0"` PEL drain, cursor-advancing `XAUTOCLAIM`, `XPENDING` DLQ); bounded graceful shutdown and real task cancellation; fail-closed tenant ABAC, admin-only DSAR erasure with verified actor binding, and tenant-filtered DSAR exports; pooled async `httpx` remote `sandbox-runner` with 4 MiB output cap, fail-closed prod seccomp, 15s semaphore timeout (503), and age/state-gated orphan reaper; 6-ecosystem `dependency-provisioner` registry allowlists; tempdir `workspace_git` lock outside workspace trees.
  - **Phase 5 — LLM Platform, Prompts, Tools & Models (`#844`):** `current_data_classification` sovereignty enforcement in both `providers.py` and `ProviderAdapter.send()`; system+user prompt redaction, `<untrusted_external_content>` isolation, recursive tool-result scrubbing, and inbound hijack/exfil blocking; non-provider failures isolated from circuit breakers + `try/finally` half-open probe release; pooled `llm_cost_ledger` with single-query spend sums; multi-version `prompt_registry` rollback; pinned HTTPS MCP/research egress; canonical `gpt-6.1-terra`; 20-language behavioral cassettes.
  - **Phase 6 — Gateway, Protocol Bus, Workers & Shared Runtime (`#845`):** Caller-identity forwarding across all proxy routes, tenant-filtered SSE, async Redis JWT revocation, `HS*`/`none` OIDC rejection, staging startup guards, intake `PII_GUARD_MODE` + `source_code` scan, HMAC-keyed IP rate-limit buckets, bounded idempotency (413, no 401/403/429 caching); Protocol Bus auth/size caps before buffering, backpressure before dedup, prod HMAC envelope signing; resilient workers; `shared_runtime` trust-anchor pinning, AES-256-GCM mission vault envelope + `delete_vault()`, and PEM/Luhn/NFKC/Base64 guards.
  - **Phase 7 — Infrastructure, Helm, Observability & Scripts (`#846`):** Production Compose real orchestrator mTLS, `sslmode=verify-full`, PgBouncer `verify-ca`, active safety/prompt-guard flags, and `postgresql.prod.conf` WAL archiving; complete Helm templates (`sandbox-runner`, `dependency-provisioner`, `protocol-bus-mcp`, `audit-retention-cronjob`), mutually exclusive Deployment/Rollout, `sizeLimit` on all `emptyDir`s, and full `ExternalSecrets` keys; Loki↔Jaeger correlation and dedicated-agent Prometheus split; ECDSA-signed compliance bundles and 10-target mutation check.
- **Verified Quality Gates (`v3.0.0`):** `ruff` clean (`0` issues), CI `mypy` clean (**298** source files, `0` errors), **3,772** backend pytest passed (`9` skipped, `0` failed) at **93.20%** L / **82.08%** B / **90.59%** M (**8/8** packages, **82/82** CI module floors passing), **688** Mission Control Vitest tests (**101** files, **94.52%** L / **84.40%** B / **93.23%** stmts / **96.18%** funcs), Mission Control ESLint/TSC (`0` errors/warnings), **49/49** Playwright E2E (**18** WCAG 2.1 AA routes), `validate_helm_chart.py` PASS (`0` findings), `export_openapi.py --check` + `verify_openapi_contract.py` PASS, `production_review_audit.py` **23/23** PASS.
- **Version bumped to `3.0.0`** across `pyproject.toml`, `apps/mission-control/package.json` + `package-lock.json`, `shell-footer.tsx`, `deploy/helm/thefactory/Chart.yaml` + `values.yaml`, `api-gateway`, OpenAPI specs, generated Mission Control API types, architecture atlas, and canonical docs.

## Start here (2026-12-26) - `v2.9.0`: Enterprise 10/10 Hardening & Zero-Alert Security Release

Use this section as the clean entry point on **`v2.9.0`**.

- **Phases 1–6 Enterprise 10/10 Hardening:** All six enterprise phases shipped and verified:
  - **Phase 1 (`91d266b8`, `d715a7f9`):** Zero-trust OIDC/JWT + RBAC/ABAC tenant isolation, `token_revocation.py`, TOTP MFA (`totp.ts`), CSP violation reporting (`/api/security/csp-report`), internal mTLS/PgBouncer TLS overlays, and `scripts/check_secret_rotation.py`.
  - **Phase 2 (`7c61577a`):** Redis distributed leases (`shared_runtime/distributed_lock.py`), PostgreSQL read-replica routing, shared Mission Control state (`shared-state-store.ts`), and automated PITR/DR drill workflow (`scripts/run_dr_drill.py`, `.github/workflows/dr-drill.yml`).
  - **Phase 3 (`164797b9`):** RFC 9457 Problem Details, cursor pagination/filtering (`shared_runtime/pagination.py`), universal `Idempotency-Key` middleware, API versioning (`docs/API_VERSIONING.md`), and OpenAPI contract verifier (`scripts/verify_openapi_contract.py`).
  - **Phase 4 (`ffcfbec4`):** W3C `traceparent`/`tracestate` propagation across Redis Streams, Protocol Bus, and `sandbox-runner`; SRE golden-signal and LLM/data-plane Grafana dashboards; multi-window burn-rate SLO alerts; and Helm PSS `restricted` / Argo Rollouts canary / ExternalSecrets CI gate (`scripts/validate_helm_chart.py`).
  - **Phase 5 (`eee9378e`):** Full 4-locale (`en`/`es`/`fr`/`ar`) i18n/RTL switcher, `SkeletonLoader`/`ErrorRecoveryCard`, Lighthouse CI `>= 95` desktop accessibility/best-practices gates, and keyboard/RTL/reduced-motion Playwright E2E matrix.
  - **Phase 6 (`409c69df`):** Chaos resilience matrix (`tests/chaos/test_chaos_resilience_matrix.py`), stdlib AST mutation gate `>= 80%` (`24/30`, `scripts/run_mutation_check.py`), sustained load harness (`.github/workflows/load-test.yml`, `scripts/run_sustained_load_test.py`), and SHA-256 manifest-verified compliance bundle exporter (`scripts/export_compliance_bundle.py`).
- **GitHub Security, CodeQL & Container Closure (`52781c92`, `a19f4c3f`):** Closed GitHub Security/CodeQL alerts (**1,773 → 0** target, **0** Dependabot alerts), unified `_gemini_key_fingerprint()` domain-separated HMAC-SHA256 cache-key generation (fixing explicit-cache eviction regression caught by `sec-verifier`), polished `check_secret_rotation.py` taint flow, and upgraded `sandbox-browser` to digest-pinned `playwright:v1.66.1-noble` + `esbuild@0.28.2` with runtime `npm`/`npx` removed and offline OS SARIF routed to CI artifacts while all **7** production service images stay blocking and SARIF-uploaded (`0` alerts).
- **Verified Quality Gates (`v2.9.0`):** `ruff` clean (`0` issues), `mypy` clean (**293** service/shared + `6` script files, `0` errors), `bandit -ll` clean (`0` findings), **3,530** pytest passed (`9` skipped) at **93.42%** L / **82.48%** B / **90.81%** M (**8/8** packages, **82/82** module floors `>= 80%`, CI `85/80/85`), **642** Vitest tests (**94** files, **94.73%** L / **83.92%** B / **93.35%** stmts / **97.32%** funcs), **49** Playwright E2E tests (**18** WCAG 2.1 AA routes + keyboard/RTL/reduced-motion matrix), Lighthouse CI `>= 95`, AST mutation gate `>= 80%` (`24/30`), compliance bundle export/verify passing (`checked_artifacts=10`), and `production_review_audit.py` **23/23** passing.
- **Version bumped to `2.9.0`** across `pyproject.toml`, `apps/mission-control/package.json`, `apps/mission-control/package-lock.json`, `shell-footer.tsx`, `deploy/helm/thefactory/Chart.yaml`, `api-gateway`, OpenAPI specs, `README.md`, `CHANGELOG.md`, `AGENTS.md`, `COMPLIANCE_EVIDENCE_MAPPING.md`, and `TESTING_QUALITY_GATES.md`.
- **Remaining backlog:** Remove `--ignore-vuln CVE-2026-137940` from `.github/workflows/security.yml` once `pillow>=13.1.0` releases on PyPI.

## Start here (2026-12-25) - `v2.8.0`: Security, Error-Handling & Code-Standards Hardening Release

Use this section as the clean entry point on **`v2.8.0`**.

- **Security & Supply Chain (`46403383`):** Default-deny Moby-derived `deploy/sandbox-seccomp.json` allowlist (enabled by default on `sandbox-runner`, `clone3` `ENOSYS` glibc fallback), fail-closed sandbox mount containment + `validate_sandbox_base_image` + `SANDBOX_ALLOW_IMAGE_PULL=false`, `base_image` removed from LLM tool schemas, `provisioner-net` isolation + sanitized env (no `INTERNAL_SERVICE_API_KEY`) + manifest/`.npmrc` hardening + wheel zip-bomb cap, `workspace_git.py` root allowlist/SSRF/`http.followRedirects=false` + `allow_file_uri=False`, per-request nonce CSP (`proxy.ts` + dynamic `app/layout.tsx`, zero `'unsafe-inline'`/`'unsafe-eval'` in prod `script-src`), Live Preview `CSP: sandbox` + `Sec-Fetch-Dest: iframe` + Electron exclusion, `vault.ts` anti-wipe guard + `slot_id` regex + HashiCorp timeouts, `api-gateway` `pack_name` validation & rate-limit fix, `TIER_3_REGULATED`, `check_inbound_response()` wiring, Redis `0600` tmpfs config + `RS256` OIDC + `read_only` hardening, `docker:29-cli@sha256:` pin, `sandbox-browser` lockfile, blocking Trivy, and SHA-pinned `restore-full-readme.yml`.
- **Error Handling & Reliability (`46403383`):** Resilient worker Redis consumer loops (`pod-worker`, `agent-runtime`, `audit-worker`) with `/health`/`/readyz` `consumer_running` checks, single-pass `"0"` PEL drain + backoff, and 30s `xautoclaim`; unified PII-redacted JSON logging + `mission_log_context` across all services; global 500 `exc_info=exc`; `ProtocolBusConsumer` pending truthiness fix; Redis & Postgres timeouts; `sandbox_exec.py` reaping/`CancelledError` cleanup; `slice_quality_gate.py`/`security_engineering.py`/gap-analysis honest error markers; `AbortSignal` forwarding & bounded SSE retry in Mission Control hooks.
- **Code Standards & Gates (`46403383`):** Eliminated the 12-module `orchestrator/routes/*` circular import; added ESLint (`react-hooks`, `jsx-a11y`, `typescript-eslint`, `0` errors/warnings); fixed all 166 undefined CSS tokens + `design-tokens.test.ts`; consolidated `shared_runtime/{tracing,agent_auth,project_identity}.py`; expanded CI `mypy` to **285 source files** (entire `services/orchestrator/orchestrator` + all services, `0` errors); Vitest `.tsx` + 8/8 hook coverage (**383** tests); **16/16** WCAG 2.1 AA Playwright E2E routes blocking `moderate`, `serious`, and `critical` (`0` violations).
- **CI Fixes, Full Structural Refactor & Post-Audit Polish (`838cddc2`, `92f322fe`, `c4dc5066`):** Resolved Redis TLS `umask 022`, lazy `import yaml`, coverage floors, and Trivy CVEs (Stage-2 build-tool purge on 6 lean Python images, blocking Trivy on 7 prod service images, non-blocking on offline `sandbox-browser`). Decomposed all **18** Python and **8** Mission Control/Electron monoliths `< 1,000L` (`globals.css` `3,983L → 9L` manifest + 8 `< 800L` partials + 2 panel partials), eliminated all **46** `importlib.import_module(` shims (`→ 0`), all **196** prod `C901 > 10` functions (`→ 0`, permanently enforced in `pyproject.toml`), all **326** `orchestrator` `mypy` errors (`→ 0` across **285** files, enforced in `ci.yml`), all **7** CSS `!important` rules (`→ 0`), and all **88** hardcoded CSS hex/`rgba()` values (`→ 0`); reduced TSX inline `style={{...}}` **429 → 94** (`0` inline hex/`rgb`/`rgba`). Closed all High/Medium/targeted Low findings from the fresh 3-lens adversarial re-audit (`global-error.tsx` standalone CSS, `ProtocolBusConsumer` single-pass `"0"` PEL drain + `xautoclaim`, Electron wizard close cleanup & single-flight health polling, `app_lifecycle.py` shutdown isolation, `exc_info=True` across all 6 hotspot Python files, fail-closed `SANDBOX_ALLOW_IMAGE_PULL=false` & default bundled seccomp, hardened RQCA compose & `package-lock.json` checks, ZIP symlink skip, `force-dynamic` `layout.tsx`). All 4 GitHub Actions workflows green (`CI 51772247770`, `Security 51772247644`, `CodeQL 51772247210`, `Dependency Graph 51772252845`), all 9 local Docker service images rebuilt & tagged `:v2.8.0`, and `theFactory-MissionControl-Setup-2.8.0.exe` (`190.57 MB`) rebuilt & reinstalled per-user with vault intact (`46,918` bytes).
- **Independent Wave-3 Re-Audit (pre-final-polish):** Error Handling `A (93/100)` (up from `B / 83`), Security `A-` (up from `B-`), Code Standards `A- (92/100)` (up from `B+ / 86`) — all 3 residual Medium & quick Low gaps closed immediately afterward in `46403383`.
- **Version bumped to `2.8.0`** across `pyproject.toml`, `apps/mission-control/package.json`, `apps/mission-control/package-lock.json`, `shell-footer.tsx`, `README.md`, `CHANGELOG.md`, and `AGENTS.md`.
- **Enterprise Testing & 80%+ Coverage Across the Board:** Closed all post-refactor testing gaps with behavioral regression tests (`test_v280_post_audit_hardening.py`), permanent structural guards (`test_enterprise_structural_guards.py`, `app/lib/structural-guards.test.ts`), and unit tests driving **0** Python prod files `< 80%` line rate (**93.13%** line / **81.96%** branch / **90.46%** mixed, **8/8** `--package-threshold` floors `>= 80%`, **72** per-module floors incl. all 30 split submodules, CI gates raised to `85/80/85`) and **575** Vitest tests across **85** files (**95.40%** lines / **93.97%** stmts / **97.25%** funcs / **84.33%** branches, all 10 Electron modules + `global-error.tsx` included, thresholds raised to `80/80/80/80`).
- **14-Area Enterprise Hardening Upgrade:** Closed real bugs & enterprise gaps across all 14 areas — shared `redis_stream_consumer.py`, jittered retries, `audit_worker` DLQ ack fix, `ProtocolBusConsumer` group default, single-probe circuit breaker, pooled `httpx.AsyncClient`, unified JSON `"exception"` logging, content-negotiated RFC 9457 errors, `V016` audit immutability + `verify_audit_chain()`, `compliance_dsar.py` GDPR export/erasure, `feature_flags.py`, admin-only `prune-audit`, `TIER_3_REGULATED` local-only Ollama lock, `sandbox-runner` semaphore, `backup_full_stack.py`, typed `api-gateway` Pydantic v2 schemas, caller-scoped idempotency, SSE cap & fallback rate limiter, fixed Prometheus/Alertmanager/Promtail/Loki configs, Redis `noeviction` + tuned `postgresql.conf`, Compose `cpus:`/`stop_grace_period`/healthchecks, Helm chart (`deploy/helm/thefactory/`), Locust harness, GitHub CodeQL Default Setup (9 languages) + `dast.yml`, honest `--attestation-verified`, **75/75** module floors `>= 80%` (**93.17%** L / **82.05%** B / **90.52%** M), PR `electron-e2e`, `operator-session.ts` prod bypass guard, unlock rate limit, `ErrorBoundary`/`CommandPalette`/`CostPanel`/`/performance` fixes, light & `forced-colors` themes, `i18n.ts`, **44/44** E2E (**18/18** real WCAG 2.1 AA routes + open `CommandPalette`), and updated compliance/privacy/DR/ADR docs.
- **Phases 1–6 Enterprise 10/10 Hardening Summary:** Completed all 6 post-`v2.8.0` enterprise phases — **Phase 1** (`91d266b8`, `d715a7f9`): zero-trust OIDC/JWT + RBAC/ABAC tenant isolation, `token_revocation.py`, TOTP MFA (`totp.ts`), CSP violation reporting, prod mTLS/PgBouncer TLS overlays, and `check_secret_rotation.py`; **Phase 2** (`7c61577a`): Redis distributed leases (`distributed_lock.py`), Postgres read-replica routing, shared Mission Control state store (`shared-state-store.ts`), and PITR/DR drill workflow (`run_dr_drill.py`, `dr-drill.yml`); **Phase 3** (`164797b9`): RFC 9457 Problem Details, cursor pagination/filtering (`pagination.py`), universal `Idempotency-Key` middleware, API versioning (`docs/API_VERSIONING.md`), and OpenAPI contract verifier/fuzzer (`verify_openapi_contract.py`); **Phase 4** (`ffcfbec4`): W3C `traceparent`/`tracestate` propagation across Redis streams & `sandbox_runner`, SRE golden-signal & LLM/data-plane Grafana dashboards, multi-window burn-rate SLO alerts, and Helm ExternalSecrets/Argo Rollouts canary PSS `restricted` validation (`validate_helm_chart.py`); **Phase 5** (`eee9378e`): full 4-locale i18n/RTL (`en`/`es`/`fr`/`ar`) + `LocaleSwitcher`, `SkeletonLoader` & `ErrorRecoveryCard`, Lighthouse CI `>=95` gates, and keyboard/RTL/reduced-motion Playwright matrix (`49/49` E2E, `642/642` Vitest); **Phase 6**: chaos resilience matrix (`tests/chaos/test_chaos_resilience_matrix.py`), stdlib AST mutation gate (`scripts/run_mutation_check.py`), sustained load harness & CI workflow (`scripts/run_sustained_load_test.py`, `.github/workflows/load-test.yml`, `docs/evidence/sustained_load_latest.json`), and tamper-evident compliance bundle exporter/verifier (`scripts/export_compliance_bundle.py`).
- **Remaining backlog:** Remove `--ignore-vuln CVE-2026-137940` from `.github/workflows/security.yml` once `pillow>=13.1.0` releases on PyPI.

## Earlier (2026-12-25) - `v2.7.0`: A+ Industry Standards Hardening, Full QC Closure & Modularization

Use this section as the clean entry point on **`v2.7.0`**.

- **Security & Supply Chain (`0494d054`, `31502cda`):** Strict Electron URL/scheme navigation guard + OS `safeStorage` (DPAPI) vault-key wrapping (`electron/security.ts`), full baseline Next.js CSP (`next.config.mjs`), expanded OWASP LLM/PII secret scanning & universal `<untrusted_external_content>` brownfield wrapping (`tests/eval/test_llm_adversarial_safety.py`), all 8 remaining third-party Compose images `@sha256:` pinned + explicit `mem_limit`/heap caps (all 6 DBs always-on, `test_compose_hardening.py`), `deploy/sandbox-seccomp.json` + allowlisted `SANDBOX_RUNTIME` inside the single `sandbox_exec.py` path, SHA-pinned SLSA provenance (`actions/attest-build-provenance` v4.2.2 in `release.yml`), and `shared_runtime/structured_logging.py` wired across all 6 services + `mission_log_context(mission_id)`.
- **Live Preview, Quality Gates & Error Hygiene (`e34870db`, `9da50ab6`, `e338130e`, `d431e1bd`, `b8fc6feb`, `65bd8611`):** Fixed `visual-qc` 64 KiB stdout framing, added CSS import injection + `serveRoot` containment + CORS to Live App Preview, shrank Windows installer from `1.29 GB` → `191 MB` (`outputFileTracingExcludes`), expanded CI `mypy` to **53 source files** across 5 services, enforced Ruff `S110`/`S112`/`TRY400`/`PERF102` repo-wide, added WCAG 2.1 AA `@axe-core/playwright` E2E (`7/7` routes, `0` violations), added opt-in read-only release update checker (`electron/updater.ts`), bounded 6 Mission Control upstream API fetches (`upstream-fetch.ts`), fixed `workspace_git.py` unbounded git timeout & `pod-worker` positional route dispatch, deduplicated `summarize_value()`, and cleared all 17 silent catches & 12 `TRY400` traceback drops.
- **Modularization (`02048610`, `d431e1bd`, `b8fc6feb`, `65bd8611`):** Decomposed 16 oversized files (`api-gateway/main.py`, `phases_build.py`, `phases_runtime.py`, `knowledge_pack_service.py`, `rqca_agent.py`, `pod-worker/main.py`, `generators_artifacts.py`, `providers.py`, `adapters.py`, `agent_tools.py`, `workspace.py`, `workspace_indexer.py`, `routes/internal.py`, `phases_delivery.py`, `chat/page.tsx`, `missions/detail/page.tsx`) by **57%–92%** behind dynamic façades with byte-for-byte OpenAPI parity and `3,067` backend + `342` Vitest + `32` Playwright E2E tests passing.
- **Version bumped to `2.7.0`** across `pyproject.toml`, `apps/mission-control/package.json`, `apps/mission-control/package-lock.json`, `shell-footer.tsx`, `README.md`, `CHANGELOG.md`, and `AGENTS.md`.
- **Remaining follow-up:** Remove `--ignore-vuln CVE-2026-137940` from `.github/workflows/security.yml` once `pillow>=13.1.0` releases on PyPI.

## Earlier (2026-12-24) - `v2.6.0`: Post-Build Gap Analysis, Live Error Sweep, Opt-In App Preview & CI/Dependabot Closure

Use this section as the clean entry point on **`v2.6.0`**.

- **Phases 1–3 of [`docs/POST_BUILD_PREVIEW_PLAN.md`](POST_BUILD_PREVIEW_PLAN.md) shipped:**
  - Universal truncation guard (`file_tree.py`: truncation markers across all file types, HTML/CSS completeness, `scan_bundle_truncation`) and `cross_file_check.py` `truncated_file` / `missing_stylesheet_href` checks.
  - Full-workspace `rqca_repair.merge_repaired_files()` hardening (`original_files`, `fallback_target_path`, headerless refusal, truncated-replacement rejection) wired across all 3 call sites in `phases_runtime.py`.
  - Cross-Slice Gap Analysis (`gap_analysis.py`), multi-control Chromium live error & debugging sweep (`deploy/sandbox-images/browser/visual-qc`, `visual_qc.py`), sandboxed non-UI entrypoint sweep (`entrypoint_sweep.py`), and 1 bounded automatic gap/sweep repair pass with functional-QC rollback.
  - Mission Control **Gap & Live Error Sweep** scorecard (`RequirementReceiptsPane.tsx`) and opt-in token-gated **Live App Preview** (`LivePreviewPane.tsx`, `/api/local/preview`, sandboxed iframe without `allow-same-origin`, live runtime console drawer, **Open Folder** action).
- **Previously committed in `a7c9a197`:** NSIS uninstall `SetShellVarContext all` fix, raw-slice recovery + loose JSON unescaping, explicit Gemini context caching backoff, automatic partial-workspace resume on `?continueMissionId=<id>`, and `safe_pg_json_dumps()` NUL stripping across all 10 PG `jsonb` sites.
- **CI & Dependabot fixes:** `ci.yml` SBOM `upload-release-assets: false`, `restore-full-readme.yml` manual `workflow_dispatch` only, `package.json` `repository` field for Electron release builds, `apps/mission-control/.dockerignore` excluding `dist`, and Dependabot upgrade `electron@^45.8.2` (#819); kept `typescript@6.0.2` (#821 deferred until `openapi-typescript` supports TS 7's native compiler API).
- **Version bumped to `2.6.0`** across `pyproject.toml`, `apps/mission-control/package.json`, `apps/mission-control/package-lock.json`, `shell-footer.tsx`, `README.md`, `CHANGELOG.md`, and `AGENTS.md`.
- **Remaining follow-up:** Remove `--ignore-vuln CVE-2026-137940` from `.github/workflows/security.yml` once `pillow>=13.1.0` releases on PyPI (currently `13.0.0` is latest).

## Earlier (2026-12-23) - `v2.5.0` Stabilization, Live Bug Closure, Knowledge Lake Verification & New-Chat Handoff

Use this section as the clean entry point when starting a new chat on **`v2.5.0`** (`HEAD` synced with `origin/main` at `dbf115c5` plus the accompanying handoff/CI-fix commit).

### 1. Commits & Code State (`19bf0333` → `dbf115c5` + handoff/CI fix)

- **`19bf0333` — Fixed all 8 live-test bugs (Tests 1–6) + bonus `NameError` in `lifecycle.py`:** Preserved explicit `build_tier` end-to-end (`enterprise_grade` gates + docs), fixed `/data/knowledge-packs` ownership (`appuser` `10001:999`), validated `POST /missions` enums in top-level & `metadata` (`422` on `"NEW_BUILD"`), enabled deterministic Pod E on two-phase `PORT` + inline `source_code`/`source_filename` handling, synced completed missions to Neo4j (`HAS_AUDIT_REPORT`, `HAS_KNOWLEDGE`), emitted hyphenated UUIDv4 `correlation_id` with `pii_guard.py` exemption, and honored caller `spend_cap_usd` overrides before build LLM calls. Re-verified live across 4 missions (`$2.02` total).
- **`eb2ad66e` — Merge & Licensing/Docs Control:** Merged remote PolyForm Noncommercial 1.0.0 transition (`69ca9f93`) with numbered documentation releases (`9402910a`) and offline architecture atlas (`e8ffe072`), updating the register to `2026.12.21.3`.
- **`5bec038a` — Spend-Cap Failure Visibility & Temporary CVE Ignore:** Tracked `spend_cap_exceeded` in `llm_cost_ledger.py` and surfaced exact spend vs cap in `_fail_mission_without_code()`; narrowly ignored unfixed `pillow 13.0.0` `CVE-2026-137940` (`ImageMath`, unused in repo, fix in unreleased `13.1.0`) in `.github/workflows/security.yml`.
- **`2372cf77` & `29fe738b` — Security Closure:** Bumped `pypdf==6.21.4` → `pypdf==7.2.0` (closed Dependabot `#285` / `CVE-2026-150312`) and switched `scripts/architecture_atlas.py` to `defusedxml.ElementTree` (resolved Bandit B314; repo-wide `bandit -ll` = 0 Medium/High).
- **`dbf115c5` + CI test-isolation fix — Fail-Closed Post-Repair Gates & Per-Agent Bus HMAC:** Added `_record_verified_gate_block()` and `force_refresh=True` on `_prepare_security_compliance_report()` so post-repair equivalence and security-compliance gates fail closed before `COMPLETE`; added per-agent HMAC signing (`X-Agent-Signature`) in `protocol_bus_producer.py` matching `protocol_bus.mcp_server`; and set `redis_ready=True` via `monkeypatch.setattr` in `test_protocol_bus_producer_signs_with_per_agent_hmac_and_verifies` so fresh `pytest -n auto` CI workers no longer return `HTTP 503`.

### 2. Live Knowledge Lake Verification (`$0.00`)

- `33/33` active Knowledge Lake packs (`500` playbooks) published and live (`73` legacy `__knowledge_lake__` rows after cleanup).
- `12/12` [`knowledge/ingestion-acceptance.json`](../knowledge/ingestion-acceptance.json) queries passed (`10` at rank #1, `2` at rank #2).
- `KL-01` offline preview (`valid=True`, `doc_count=12`), `KL-02` draft isolation (`ordinary_hits=0`), `KL-11` >200-row legacy keyword fallback (`total_rows=294`, rank #1 hit on `kl11-old-target`), and `KL-12` language-neutral Go query (`P1-01` returned) all passed.

### 3. Live Stack & Desktop App State

- **Docker stack (`thefactory-app`):** All 7 `:v2.5.0` images rebuilt at `eb2ad66e` (`orchestrator` rebuilt again at `dbf115c5`); `21/21` containers up, `readyz=200` on `8100` & `8101`.
- **Windows installer packaged & published:** `apps/mission-control/dist/installers/theFactory-MissionControl-Setup-2.5.0.exe` (`186,878,506` bytes, built at `eb2ad66e`; `NotSigned`, SHA-256 verified; no UI/Electron/`deploy/` files changed since) published on GitHub Releases (`v2.5.0`) with a top-of-`README.md` download link and uninstall instructions.
- **Pending manual user step (Windows UAC):** Unattended silent uninstall/install into `C:\Program Files\theFactory Mission Control` is blocked by UAC (install exited `1223`), so `C:\Program Files\theFactory Mission Control\theFactory Mission Control.exe` is still the `12/21/2026 2:06 AM` build. Run `Uninstall theFactory Mission Control.exe` and `theFactory-MissionControl-Setup-2.5.0.exe` interactively and click **Yes** on UAC. `%APPDATA%\theFactory Mission Control\vault\vault.json` (`46,918` bytes) is untouched and preserved across reinstall.
- **Untouched working-tree files (NEVER stage/commit):** `apps/mission-control/next-env.d.ts`, `docs/EMBEDDED_ENGINE_PLAN.md`.

### 4. Next Steps for New Chat (ordered)

1. Confirm manual UAC desktop uninstall + reinstall of `theFactory-MissionControl-Setup-2.5.0.exe` and verify clean launch (including `%APPDATA%` TLS cert storage).
2. Run a fresh `v2.5.0` flagship *Sovereigns of the Arcane* benchmark ([prompt](benchmarks/sovereigns_of_the_arcane_prompt.txt) vs [v2.1.0 baseline](evidence/sovereigns_benchmark_baseline.md)) to measure end-to-end build quality, 70-role routing, Knowledge Lake context, and Gemini 4 prompt caching savings.
3. Once `pillow>=13.1.0` publishes on PyPI, upgrade `pillow` and remove `--ignore-vuln CVE-2026-137940` from `.github/workflows/security.yml`.
4. Confirm DISA release versions for `P24-10`/`P24-11`, optionally run a matched V2 vs V3 mission comparison, and verify the `Build & Release` workflow publishes `:v2.5.0` GHCR images (and public package visibility if distributing externally). The `v2.5.0` GitHub Release is published.

## Earlier (2026-12-20) - `v2.4.0` Release: 43 → 70 Agent Expansion (Phases 0–6) & `CostPanel` Dark Contrast Fix

Completed the full **43 → 70 Agent Expansion Plan** ([`EXPANDED_AGENT_ROSTER_PLAN.md`](EXPANDED_AGENT_ROSTER_PLAN.md), Phases 0–6) while preserving the condensed deployment topology, all 6 always-on data stores, and **zero idle token spend**:

- **70-Agent Registry & 4-Tier Routing (`13 Carbon / 38 Neon / 7 Helium / 12 Hydrogen`):** Added frozen `RoleContract` dataclasses and registered `AGENT-44-ARCHITECT` through `AGENT-60-VALIDATOR` plus read-only Pod E (`AGENT-61-PODE-MGR`, `AGENT-62-PODE-AUDIT`, and 8 legacy dialect analysts `AGENT-63-COBOL` .. `AGENT-70-MAINFRAME`) in `agent_registry.py`, `agent_personas.py` (full 8-part personas + 70 bespoke unique `master_instruction` strings + `"legacy_analyst"` category), `agent_base.py` (`LegacyAnalystAgent`), `agent_integrations.py` (role-specific protocols, concrete pub/sub topics, Knowledge Lake Qdrant/Milvus + Neo4j + SeaweedFS bindings, and 4-tier routing across Gemini/OpenAI/Claude including `AGENT-68-ASSEMBLY -> T1` and 7 structured-domain roles on `T3`: `gemini-4-helium` / `gpt-6.1-terra` / `claude-sonnet-5-5`), `heartbeat_service.py`, `settings.py` (`EXPANDED_ROSTER_ENABLED`, `POD_E_LEGACY_ANALYSIS_ENABLED`), and `api_gateway/schemas.py` (`_VAULT_MAX_BYTES = 24576`).
- **Deterministic Zero-Idle Activation Engine (`expanded_roles.py`):** Implemented `detect_legacy_source_dialects()` (strictly bypassing modern C/C++/Rust/Python/JS/TS/Go), `plan_expanded_role_activations()` (zero LLM calls for unselected roles; simple 1-file CLI/calculator controls activate 0 expanded roles), `run_pod_e_legacy_analysis()` (read-only, `original_executed=False`), `generate_prebuild_specialty_briefs()`, `format_expanded_briefs_for_prompt()`, `compute_artifact_digest()`, `run_independent_requirement_validation()` (`AGENT-60-VALIDATOR`), and `run_postbuild_verification_roles()` (`AGENT-47`, `49`, `50` deduplicated vs pod audits, `51`, `55`, `60`).
- **Pipeline & Prompt-Cache Wiring:** Wired into `mission_flow_v2/phases_build.py` (pre-build planning, Pod E discovery, specialty briefs, context propagation), `llm_delegation/prompts.py` (stable-prefix injection in `_build_specialist_prompt` and `_build_codegen_prompt`), and `mission_flow_v2/phases_runtime.py` (post-build verification roles + `MISSION_REQUIREMENT_VALIDATION_*` chain events).
- **Mission Control UI, `CostPanel` Contrast & Version Bump:** Expanded `STATIC_AGENT_SLOTS` and 4-tier preset labels/counts (`13 / 38 / 7 / 12`) in `model-options.ts`, updated `settings/page.tsx` (`70 agents` + 4-tier legacy warning), fixed dark-theme KPI heading contrast in `CostPanel.tsx` (`var(--color-text-primary, #f8fafc)`), updated `mission-control-extended.spec.ts` (`70` agents), and bumped `pyproject.toml`, `shell-footer.tsx`, `apps/mission-control/package.json`, and `package-lock.json` to **`2.4.0`**.
- **Tests:** Added `services/orchestrator/tests/test_v240_expanded_70_agent_roster.py` and updated 70-agent assertions across `test_agent_core_unit.py`, `test_all_41_agents_functional.py`, `test_orchestrator_endpoints_extra.py`, `test_llm_delegation_unit.py`, and `test_generate_agent_service_keys.py`.
- **Bug Sweep & Gap Remediation (`v2.4.0` Follow-Up):** Wired `AGENT-60-VALIDATOR` `requirement_validation_blocked` completion/cached-QC gating (`REQUIREMENT_VALIDATION_ENFORCEMENT_ENABLED`, enforced on `enterprise_grade`); added `CONDENSED_POD_AGENT_IDS` live heartbeats in `pod-worker/main.py` so all 27 `shared_worker` agents report live `IDLE` (`70/70` on `/agents`); upgraded `expanded_roles.py` with concrete static analyzers (`AGENT-47/49/50/52/55/56`) and opt-in `use_llm` (`enterprise_grade` / `EXPANDED_ROLES_LLM_ENABLED`); surfaced `expanded_role_plan`, `pod_e_analysis`, `requirement_validation_report`, `postbuild_specialty_reports`, and `support_delta_verdicts` in `RequirementReceiptsPane.tsx` and `MissionProgressPanel.tsx`; added 8 real Pod E fixtures under `tests/fixtures/pod_e_legacy/`; verified `70/70` `stable` model governance inventory (`0` blocked); fixed `file-tree.ts` line count, `/missions/detail` stepper/spacing/trim/QC banner, `/missions/history` table fit, `/performance` acronym casing, `/settings` 4-tier count labels, `/protocol-bus` filter spacing, and `launch-pad.tsx` non-wrapping IDs.
- **Post-Benchmark `mission-61de505c` & Astra Review Fixes (`v2.4.0`):** After running *Sovereigns of the Arcane* (`mission-61de505c-ba80-4448-b8f3-5e0b1474e5b1`: 58/58 planned files in `38.6 min`, 3 parallel workers, 6 expanded roles activated, `$14.52 / $17.32`, blocked on `tsc` exit `2`), shipped & `$0.00`-verified all fixes: (1) directory-level contract hints (`/types/`, `/contracts/`, `/interfaces/`, `/models/`, `/schemas/`, `.d.ts`) prioritized verbatim in `_earlier_slice_files_for_prompt()` (`phases_build.py`, `16k`/`56k`); (2) `/deps/node_modules` linking + `tsconfig.json`-extending `__thefactory_tsconfig.json` including `__thefactory_external_deps.d.ts` (zero POSIX `${...}` substitution, verified `0` `phaser` `TS2307` errors on `ws-mission-61de505c`) + honest `external_deps_stubbed` / `verified_scope_detail="typecheck_with_external_stubs"` (`rqca_agent.py`); (3) untruncated `summarize_diagnostics()` + `execution_error_count()` computed on full stdout/stderr before preview slicing (verified exact `318` errors / `37,855` chars on `ws-mission-61de505c`), monotonic partial repair retention, `90k` / 4-file + contract-file surgical focus, `qc_diagnose`/`qc_repair`/`qc_escalation` phase tagging, and stable dossier keys on repair (`rqca_repair.py`, `phases_runtime.py`, `prompts.py`); (4) eliminated `generated.<lang>` leaks in multi-file slices and purged stale root placeholders in `sync_generated_output_to_workspace()` (`phases_build.py`, `workspace.py`); (5) direct parallel per-file execution for heavy slices (`_should_direct_parallel_slice()`) and explicit `PASS`/`FAIL`/`BLOCKED`/`NOT_EXECUTED` incremental wave-boundary `tsc` gate verdicts persisted in `metadata["slice_wave_gates"]` (`sliced_execution.py`, `phases_build.py`); (6) split immutable mission dossier into canonical camelCase `systemInstruction` (`_build_codegen_prompt_parts()` + `"role": "user"` + defensive `_extract_gemini_cached_tokens()` + `usageMetadata` log).
- **Gap Analysis Remediation (`GAP-01`–`GAP-06` + `Extra-1`–`Extra-3`):** Closed all critical findings from both Astra's and Gemini's `v2.4.0` gap analyses (agent roster frozen at **70**): baseline-safe placeholder cleanup (`workspace.py`, never deletes customer `generated.go`/`.ts`/`.json` or baseline files), evidence-based `AGENT-60-VALIDATOR` (`expanded_roles.py`, no README coverage / no `[:20]` cap / `NOT_EXECUTED` on 0 criteria / `scope=tests` required for test criteria), unified Pod E + PORT legacy detection (`port_coordinator.py`: COBOL/Delphi/Fortran/VB6/RPG/ASM/Ada/JCL), explicit `run_typescript_compile_check()` (`PASS`/`FAIL`/`BLOCKED`/`NOT_EXECUTED`) + wave-repair eval/commit parity (`rqca_agent.py`, `phases_build.py`), fail-closed behavioral equivalence blocking `PORT`/`IMPORT_MODERNIZE` (`equivalence_verifier.py`, `phases_delivery.py`), persistent `runtime_qc_seen_signatures` + terminal-state LLM abort (`phases_runtime.py`, `llm_delegation/{config,providers}.py`, `routes/missions.py`), `nodejs`/`npm` in `dependency-provisioner` + `/deps/node_modules` in `visual-qc`/browser-smoke (`services/orchestrator/Dockerfile`, `dependency_provisioner.py`, `deploy/sandbox-images/browser/visual-qc`, `visual_qc.py`), and Mission Control surfacing of wave gates, stubbed deps, partial repairs, behavioral failure warnings, `/missions/history` compact fit, and browser-vault hint.
- **Brownfield `7/7` Honest Pass, `sovereigns_61de505c` Fixture & Gemini 4 Caching Fixes (`2026-12-21`):** Preserved 58-file *Sovereigns of the Arcane* as permanent regression fixture (`tests/fixtures/sovereigns_61de505c/`, `6/6` passed incl. live Docker check); fixed all 5 live benchmark defects (library-vs-CLI guard for Java/PHP/C/C#/Go in `equivalence_execution.py`, nested Go module staging & `go build .` achieving `12/12` equivalence on `port_cli_py_to_go`, `AGENT-60-VALIDATOR` `generated_code` fallback & PascalCase test suffixes in `expanded_roles.py`, `MISSION_EQUIVALENCE_BLOCKED` polling + `--only`/`--merge-from` in `run_brownfield_benchmark.py`, and `70 registered` label in `MissionProgressPanel.tsx`); achieved **`7/7` honest live passes** on strict brownfield suite (`docs/evidence/brownfield_benchmark_2026-12-21.json`); proved Gemini 4 implicit caching works identically in `systemInstruction` (`8,134/10,206` & `8,156/10,228` = `79.7%` on `gemini-4-neon`, `16,330/18,385` = `88.8%` live on `gemini-4-carbon` `AGENT-05-SECURITY`) across `low`/`medium`/`high` thinking levels once above the `4,096`-token floor (`~2,055` trailing uncached offset), and fixed sliced codegen caching via compact `metadata["source_code"]` (`<= 32_000` chars) propagation into `_slice_ctx`, `source_code` fallback in `prompts.py`, mission-level `thinkingLevel` consistency across codegen/retry slices (`phases_build.py`), and `prefix_sha`/`prefix_chars` diagnostics (`providers.py`).
- **Next:** Populate the Knowledge Lake from local drafts (`knowledge/INGESTION_DESIGN.md`, `knowledge/packs/phase-01/`), and run a fresh `v2.4.0` **Sovereigns of the Arcane** benchmark ([prompt](benchmarks/sovereigns_of_the_arcane_prompt.txt) vs [v2.1.0 baseline](evidence/sovereigns_benchmark_baseline.md)).

## Earlier (2026-12-20) - `v2.3.0` Release: Unified Prompt Caching, Live Bundle Fixes, 12-Model 4-Tier Catalog & Pod Auditor Escalation

Following the live `v2.2.0` mission verification (`mission-ea92df3e-1b85-4b74-919a-7839860963d2`: `COMPLETE` in `20.75 min`, `$2.9031`, 12 active agents including `AGENT-13-PODA-AUDIT -> gemini-4-carbon` override, `13/13` Vitest passed, `vite build` exit `0`, `+2` `gemini-embedding-2` rows mirrored to Qdrant `248` & Milvus `239`), shipped **`v2.3.0`**:

- **Phase 1 (P0) — Unified Prompt Caching & Cache-Aware Cost Accounting:** Added `V014_llm_prompt_cache_telemetry.sql` (`cached_input_tokens`, `cache_write_tokens`, `uncached_cost_usd` on `llm_usage_events`); extracted cached/write tokens across Gemini (`cachedContentTokenCount`), OpenAI (`input_tokens_details.cached_tokens`), and Anthropic (`cache_read_input_tokens`, `cache_creation_input_tokens`) in `providers.py`, `adapters.py`, and `config.py`; added `_CACHE_MULTIPLIERS` (`gemini 0.05x`, `openai 0.50x`, `anthropic 0.10x read / 1.25x write`) and `estimate_cost_with_cache_breakdown()` in `llm_cost_ledger.py` (with graceful V014→V013→pre-V013 DB fallbacks and `AGENT-04-ACCOUNTANT` cache-hit recommendations); reordered `_build_codegen_prompt` so all stable mission-wide sections precede dynamic slice/repair/feedback sections; added the **Prompt Cache Savings** KPI card and fixed the 4-column `Usage by Provider & Model` table in `CostPanel.tsx`.
- **Phase 2 — Fixed All 6 Live Bundle Defects Caught on `mission-ea92df3e`:**
  1. Raised `AGENT-05-SECURITY` code inspection cap `4,000 → 64,000` chars with multi-file prioritization (`_assemble_security_audit_code()` in `generators_artifacts.py`).
  2. Fixed Vite/TypeScript `Dockerfile` generation (`npm ci || npm install`, `RUN npm run build`, `EXPOSE 4173`, `vite preview` instead of broken `CMD ["node", "src_main.ts"]`, `deploy_exporter.py`).
  3. Skipped stray root-level `generated.<ext>` placeholders when real multi-file trees exist (`workspace.py`, `phases_build.py`).
  4. Added exact-pinned `esbuild@0.25.0` to `deploy/sandbox-images/browser/Dockerfile`, `.ts`/`.tsx`/`.jsx` bundling and WCAG `<3:1` control contrast detection (`lowContrastControls`) in `visual-qc` + `visual_qc.py`, plus `SURGICAL DIFF ONLY` / `target_files` polish prompts and `current_phase_category` tags (`security_audit`, `security_repair`, `visual_qc`, `visual_repair`) in `prompts.py` and `phases_runtime.py`.
  5. Guarded empty-baseline failed mission recovery in PM Chat (`hasRecoverableContinuationBaseline()` in `chat-helpers.ts`, warning banner & launch guard in `chat/page.tsx`).
  6. Compacted Milvus dynamic payloads `< 48 KB` (`_compact_milvus_content()` in `milvus_store.py`) while computing embeddings from full text so large rows mirror 100% alongside Qdrant.
- **Phase 3 — 12-Model 4-Tier Catalog, Tiered Presets & Pod Auditor Escalation:** Expanded `_PRICING`, `_CAPABILITY_CATALOG`, `MODEL_OPTIONS`, `vault.ts`, `agent_integrations.py`, `sow_estimator.py`, and `settings/page.tsx` to cover **Gemini 4** (`carbon`, `neon`, `helium`/`gemini-4-helium`, `hydrogen`), **OpenAI GPT-6** (`6.3-astra`, `6.2-sol`, `6.1-terra` + legacy `terrea`, `6-luna`), and **Anthropic Claude 5** (`fable-5-2`, `opus-5-5`, `sonnet-5-5`, `haiku-5-5`), plus **`Gemini 4 Tiered` / `OpenAI Tiered` / `Claude Tiered` / `Custom`** presets and automatic **economy → flagship escalation** on `FAIL`/`WARN`/low-score/high-severity findings in `generate_pod_audit_verdict()`. Bumped `apps/mission-control/package.json` & `package-lock.json` to **`2.3.0`**.
- **Earlier (`v2.2.0`):** Zero-truncation, deterministic slice gates, parallel recovery, `V013` live telemetry, Qdrant UUID v5 fix, and `gemini-embedding-2` Knowledge Lake upgrade (`9cb23df0`).
- **Next:** Run a fresh `v2.3.0` **Sovereigns of the Arcane** benchmark ([prompt](benchmarks/sovereigns_of_the_arcane_prompt.txt) vs [v2.1.0 baseline](evidence/sovereigns_benchmark_baseline.md)) to measure prompt cache savings, build time, visual QC contrast/screenshot verdicts, and clean bundle packaging.

## Earlier (2026-12-19) - `v2.2.0` Release: Zero-Truncation, Deterministic Slice Gates, Parallel Recovery, Live Telemetry & Qdrant UUID Fix

Following the **Sovereigns of the Arcane** `v2.1.0` full-stack stress test ([baseline](evidence/sovereigns_benchmark_baseline.md), `mission-dda61970-fdef-442b-8085-87164f2a657b`: `3h20m17s`, `47` calls, `2.20M` tokens, `$2.9271`, blocked by silent `200,000`-char truncation & missing files):

- **Phase 1 — Zero-Truncation & Deterministic Slice Gates:** Raised PM prompt cap `12k → 64k` / attachment `12k → 32k` with explicit truncation warning (`llm_delegation/{text,prompts}.py`); eliminated silent `200,000`-char slicing in `file_tree.py` (`_MAX_FILES=250`, `_MAX_CONTENT_CHARS=2_000_000`, `detect_truncated_source()`); added zero-token `slice_quality_gate.py` (inventory, truncation, ownership, `check_browser_bundle`, modularity thresholds with declarative allowlist, 3-state `generated → validated → integrated` promotion); added raw/fenced code recovery on unparsed codegen (`extract_recovered_file_content`); converted per-file slice recovery to bounded parallel workers (`phases_build.py`); focused surgical repair on top 2 failing files when payload `> 45k` chars (`rqca_repair.py`).
- **Phase 2 — Branching DAG & Token-Aware Slicing:** Added branching DAG / `<= 4`-file / modularity / entrypoint completeness rules to PM contract prompt and `auto_subdivide_oversized_slices(max_files_per_slice=4)` in `sliced_execution.py`.
- **Phase 3 — Live Progress, Telemetry & Auto-Recovery:** Added `V013_llm_usage_telemetry.sql` (`thinking_tokens`, `duration_ms`, `phase_category`, `reasoning_effort` on `llm_usage_events`), `live_execution` per-file persistence (`phases_build.py`), `10s` heartbeat poll even while SSE is open + `focus`/`visibilitychange` sync + manual **`Refresh`** button (`missions/detail/page.tsx`), `Solo`/`Team` workforce badge + live per-file progress + live token/thinking ticker (`MissionProgressPanel.tsx`), and thinking/duration columns (`CostPanel.tsx`).
- **Phase 4 — Tiered Routing, Adaptive Reasoning & ETA:** Added `select_adaptive_thinking_level()` (`minimal|low|medium|high`) threaded into Gemini `thinkingConfig`, compact symbol-index earlier-slice context (`phases_build.py`: verbatim for contracts & `<= 2500`-char helpers, symbol summary for larger files), calibrated `sow_estimator.py` duration scaling, `compute_planning_effectiveness_score()` (`llm_cost_ledger.py`), and `gemini-4-argon` global-override warning with 1-click **Switch to Gemini 4 Tiered** (`settings/page.tsx`).
- **Phase 5 — 6-Database Integrity & Research Modes:** Fixed Qdrant `HTTP 400` using deterministic RFC-4122 UUID v5 `_point_id()` (`qdrant_store.py`), added Neo4j `upsert_audit_report` sync on blocked `VERIFIED` missions (`lifecycle.py`), added `RESEARCH_MODE` (`offline|restricted|standard|enterprise`) + `source_attribution` (`settings.py`, `standards_research.py`).
- **Phase 6 — UI Fixes & QC Hardening:** Fixed Chat history sidebar grid clipping & added 2-line clamp (`ChatSidebar.tsx`, `globals.css`); eliminated dual scrollbars, blank bottom void & disappearing footer (`position: relative`, `html:has(.shell)` overflow lock, `.shell-main` scroll, pinned `.shell-footer`); hardened cached QC against bypassing failed security/visual gates and failed closed on security audit exceptions for `enterprise_grade` / enforced builds (`phases_runtime.py`).
- **Post-Release Stabilization & Per-Agent Overrides (`26aa9bda`, `63507ffb`, `e5f7d259`):** Auto-upgraded legacy `gemini-4-argon` vault overrides to **Gemini 4 Tiered** (`agent_integrations.py`, `vault.ts`); normalized provider/model on read in `readLocalVaultFile()` (`vault.ts`); eliminated Settings flicker with independent `/api/vault` loading, neutral `Checking…` status, and `502`/`503`/`504` offline handling (`settings/page.tsx`); added `PATCH /api/vault` model-only updates (`updateVaultSlotMetadata`) and `getMissionVaultContext()` (`AGENT-*-API-KEY` provider fallback + `agent_routes_json` excluding `gemini-4-tiered`) wired into `gateway/[...path]/route.ts`, `pm/feature-contract/route.ts`, and `agent_integrations.py`; fixed `api-gateway` `302` internal object-store redirect handling & empty-body guard (`main.py`, verified `HTTP 200` on `generated-code-output`); excluded transient `metadata["vault"]` from `MissionCreate`'s 4096B persisted metadata cap with a separate `_VAULT_MAX_BYTES = 16384` guard (`schemas.py`); raised `orchestrator` limits to `2g` / `2.0` CPUs (`deploy/docker-compose.yaml`); backfilled Qdrant live (`238/238` points); and cleanly uninstalled, rebuilt, and reinstalled `theFactory-MissionControl-Setup-2.2.0.exe` with all `45` saved vault slots (`8 Carbon / 27 Neon / 8 Hydrogen / 1 embedding / 1 github`), `6/6` `.local` TLS certs, and all `21/21` Docker containers healthy.
- **Next (`v2.2.0` Benchmark → `v2.3.0` Roadmap):**
  1. Run the fresh `v2.2.0` **Sovereigns of the Arcane** Gemini 4 Tiered baseline benchmark ([prompt](benchmarks/sovereigns_of_the_arcane_prompt.txt) vs [v2.1.0 baseline](evidence/sovereigns_benchmark_baseline.md)).
  2. **`v2.3.0` Phase 1 (P0) — Unified Prompt Caching & Cache-Aware Accounting:** Standardize stable prompt prefix ordering, add OpenAI `cached_tokens` extraction, add `V014` cache columns on `llm_usage_events`, and update `AGENT-04-ACCOUNTANT` pricing & Mission Cost Panel cache-hit / savings reporting.
  3. **`v2.3.0` Phase 2 — 12-Model 4-Tier Multi-Provider Catalog & Knowledge Reindex:** Verify live `/models` IDs across Google / OpenAI / Anthropic, benchmark `gemini-helium` vs `gemini-4-hydrogen`, ship `Gemini / OpenAI / Claude Tiered + Custom` presets (deferring `Hybrid Adaptive` until ~20–30 completed missions), add Pod Auditor Hydrogen→Carbon auto-escalation, and add controlled Knowledge Lake embedding reindex when switching embedding models.

## Earlier (2026-12-18) - `v2.1.0` Release: Support Ring, 6-Lane Protocol Bus, Shared Knowledge Lake & Full 6-Database Integration

- **Version Bump & Clean Desktop Reinstall (`v2.1.0`):** Bumped `pyproject.toml`, `apps/mission-control/package.json` + `package-lock.json`, `shell-footer.tsx`, `settings/page.tsx`, `.env.example` (`HW_TARGET_PROFILE=`), and all canonical docs (`AGENTS.md`, `README.md`, `docs/ARCHITECTURE.md`, `docs/PROTOCOL_ENVELOPES.md`, `docs/KNOWLEDGE_LAKE_AND_EMBEDDINGS.md`, `docs/setup/*`, `docs/CURRENT_TODO.md`) to **`v2.1.0`**, rebuilt and cleanly reinstalled `theFactory-MissionControl-Setup-2.1.0.exe` per-user with `.local` TLS certs preserved, and tagged local images for `v2.1.0`.

- **Full 6-Database System Preserved (Zero Removals):** PostgreSQL, Redis, Qdrant, Milvus, Neo4j, and SeaweedFS/S3 all remain always-on and actively wired into the 43-agent pipeline.
- **Phase 1 — Personas, Portable HW Profiles, Active Accountant & Digest-Chained Support Audit Ledger:** Added dedicated `master_instruction` for `DESIGNER`/`AUDIO` and refreshed `SECURITY`/`IS`/`HW` (`agent_personas.py`); replaced universal `AW1` default in `hw_agent.py` with portable profiles (`browser_60fps`, `container_standard`, `systems_native`, `mobile_constrained`, explicit `HW_TARGET_PROFILE=aw1` supported); activated `AGENT-04-ACCOUNTANT` delivery cost-efficiency reporting & `>=75%` budget warnings (`llm_cost_ledger.py`); added unit-test-safe `record_support_agent_action` (`audit_events.py`) persisting Support Ring steps into digest-chained `agent_action_events`; added 8 `EventType` literals (`models.py`).
- **Phase 2 — All 6 Protocol Bus Lanes Load-Bearing:** Added `broker_throttle.py` (`AGENT-03-BROKER`) scaling parallel DAG-wave concurrency on HTTP `429` bursts; registered `rho` handler in `main.py`; isolated Support Ring `delta` verdicts (`security_qc`, `visual_qc`) under `metadata["support_delta_verdicts"]` so `DELTA_AUDIT_GATE_KEY` stays clean for EDCP pod audits; wired collision-free `sigma` (standards), `omega` (visual-design), `beta` (audio-design & parallel waves), and `delta` (security-qc & visual-qc) envelopes.
- **Phase 3 — Shared Knowledge Lake (PostgreSQL + Qdrant + Milvus), SeaweedFS & Neo4j:** Added `milvus_store.search_knowledge`, dual-mirror writes to Qdrant + Milvus and Qdrant→Milvus fallback in `knowledge_lake.py`, `index_mission_lesson` / `query_agent_context` wired into `standards_research.py`, `security_engineering.py`, `experience_design.py`, `phases_build.py`, and `phases_runtime.py`; mirrored `visual_qc.py` screenshots to SeaweedFS/S3 (`object_storage_refs`); wired `project_bus.load_project_graph_summary` to query `neo4j_store.list_mission_graph` on returning projects.
- **Phase 4 — Upgraded Support Agents Into Builders & Gates:** Added `AGENT-11-DEPLOY` `generate_deploy_scaffold` (`deploy_exporter.py`: `Dockerfile`, `.dockerignore`, `.env.example`, never overwriting specialist files), `AGENT-08-COMPLIANCE` `scan_license_compliance` (`compliance_scanner.py`, blocking `enterprise_grade` conflicts), `AGENT-07-VC` `generate_vc_changelog` (`github_pr_exporter.py`: diff-grounded `CHANGELOG.md`, PR body, stray-file audit), `AGENT-40-TESTDATA` `generate_boundary_test_vectors` (`testdata_agent.py`), `AGENT-39-DEPABS` `run_dependency_hygiene_check` (`dependency_absorption.py`), gated `prototype_mvp` Pod Manager fast-path + Wave-0 `wave_plan_summary`, and real static summaries (`check_browser_bundle`, `static_security_crypto_audit`) fed into `generate_pod_audit_verdict`.

## Earlier (2026-12-18) - Build Tiers, Standards Research, Security/Crypto Repair, Docs Pack & DAG-Wave Parallel Sub-Agents

- **PM Build Maturity Tiers (`services/orchestrator/orchestrator/build_tiers.py`, `llm_delegation/{prompts,generators}.py`):** Added `prototype_mvp` (`SPRINT`), `full_v1` (`PRODUCTION`), and `enterprise_grade` (`REGULATED`) with structured `build_tier` clarifying question options in PM Chat and `build_tier` on `FeatureContract`.
- **`AGENT-06-IS` Industry Standards Researcher (`services/orchestrator/orchestrator/standards_research.py`):** Compiles domain-specific standards dossiers (OWASP ASVS, WCAG 2.2 AA, OpenAPI 3.1, RFC 7807/9457, NIST SP 800-63B/800-57, PCI-DSS v4.0, HIPAA Technical Safeguards, 12-Factor) injected into `AGENT-05-SECURITY`, specialists, and `AGENT-08-COMPLIANCE`. Optional live web spec lookup stays off by default (`STANDARDS_WEB_RESEARCH_ENABLED=false`).
- **`AGENT-05-SECURITY` Pre-Build Crypto/Security Spec & Bug Repair (`services/orchestrator/orchestrator/security_engineering.py`, `mission_flow_v2/phases_runtime.py`):** Designs auth/RBAC/vetted-crypto architecture before codegen, runs deterministic static/crypto + LLM vulnerability audit after Runtime QC (catching private keys, hardcoded secrets, TLS bypass, ECB mode, weak MD5/SHA1 password hashing, `Math.random()` tokens, SQL concatenation, `shell=True`, `eval()`, unsafe HTML), runs 1 bounded repair pass with functional-QC rollback, and blocks delivery on `enterprise_grade` or `SECURITY_QC_ENFORCEMENT_ENABLED=true`.
- **Tiered Standard Documentation Pack (`services/orchestrator/orchestrator/documentation_pack.py`, `mission_flow_v2/phases_delivery.py`):** Generates grounded Markdown docs (`README.md` for `prototype_mvp`; + `docs/ARCHITECTURE.md`, `docs/USER_GUIDE.md`/`docs/API.md`, `docs/SECURITY.md` for `full_v1`; + `docs/STANDARDS_COMPLIANCE.md`, `docs/RUNBOOK.md` for `enterprise_grade`) without overwriting specialist-authored files.
- **DAG-Wave Auto-Spawning Parallel Sub-Agents (`services/orchestrator/orchestrator/sliced_execution.py`, `phases_build.py`, `phases_delivery.py`):** Groups disjoint dependency-ready slices into concurrent waves (`MAX_PARALLEL_SLICE_WORKERS=3`, clamped `1..6`) with sequential Git commits, runs `AGENT-05-SECURITY` + `AGENT-42-DESIGNER` pre-build specs concurrently, and runs Security/VC/Tester/Compliance delivery analyses concurrently.
- **Mission Control UI:** Added **Standards, Security & Documentation** card in `RequirementReceiptsPane.tsx` and live parallel-wave progress pill (`Wave X/Y · N parallel sub-agents coding`) in `MissionProgressPanel.tsx`.
- **Checkpointed Prior Work:** 43-agent Experience Design (`AGENT-42-DESIGNER`, `AGENT-43-AUDIO`) & sandbox Visual/Audio QC pushed at `903ff566`.

## Earlier (2026-12-18) - 43-Agent Experience Design (`AGENT-42-DESIGNER`, `AGENT-43-AUDIO`), User Journeys & Visual/Audio QC

- **Added `AGENT-42-DESIGNER` (`gemini-4-carbon`) & `AGENT-43-AUDIO` (`gemini-4-neon`)** to Support Ring (`41 -> 43` agents, `5 Carbon / 27 Neon / 11 Hydrogen` role-tiered routing; zero new containers in condensed mode).
- **Pre-build Creative Briefs (`services/orchestrator/orchestrator/experience_design.py`):** Task-activated solely for UI/web/dashboard/game missions (`detect_experience_scope`) — generates `visual_design_brief` (User Stories, User Journeys, art direction, palette/typography/HUD, layered rendering rules) and `audio_design_brief` (offline procedural Web Audio API SFX catalog, adaptive music, `DynamicsCompressorNode`, HUD mute/volume persisted to `localStorage`), injected into specialist planning & codegen prompts via `llm_delegation/prompts.py` and `mission_flow_v2/phases_build.py`.
- **Headless Chromium Sandbox & Audio Telemetry (`deploy/sandbox-images/browser/`, `deploy/sandbox-images/node/browser-smoke`):** Added digest-pinned `thefactory/sandbox-browser:1` (`mcr.microsoft.com/playwright:v1.52.0-noble@sha256:a021500a801bab0611049217ffad6b9697d827205c15babb86a53bc1a61c02d5`) running offline under unmodified `SANDBOX_SECURITY_FLAGS` (`visual-qc` script captures `initial` + `active` JPEGs, canvas non-blankness/colors, overflow, clipped buttons, CTA journey changes, and Web Audio metrics) plus Web Audio instrumentation inside `browser-smoke`.
- **Multimodal Visual/UX/Audio QC & 1-Pass Polish (`services/orchestrator/orchestrator/visual_qc.py`, `mission_flow_v2/phases_runtime.py`):** Persists screenshots to `<delivery_dir>/.visual-qc/<mission_id>/` (stripping base64 from DB metadata), passes bracket-delimited `data:image/jpeg;base64,...` images through `_call_with_agent_system` (multimodal `AGENT-42-DESIGNER`), enforces deterministic floors, runs 1 bounded polish pass (rolling back cleanly if functional Runtime QC regresses), and surfaces the **Visual, UX Journey & Audio QC** scorecard inside `RequirementReceiptsPane.tsx` on `/missions/output`.
- **Enforcement Flags (`settings.py`, `deploy/docker-compose.yaml`):** `VISUAL_QC_ENABLED=true`, `VISUAL_QC_ENFORCEMENT_ENABLED=false` (warn-by-default), `AUDIO_DESIGN_ENABLED=true`, `SANDBOX_BROWSER_IMAGE=thefactory/sandbox-browser:1`.

## Earlier (2026-12-18) - `v2.0.0` Live Stack, UI, V012 API & 6/7 Brownfield Benchmark Verification

1. **Desktop App & Live Docker Stack Verification (`theFactory-MissionControl-Setup-2.0.0.exe`):**
   - Uninstalled prior version (`0.1.0`), packaged and installed `theFactory-MissionControl-Setup-2.0.0.exe` cleanly on Windows, and rebuilt the live `thefactory-app` Docker Compose stack (`http://127.0.0.1:8100` API Gateway, `:8101` Orchestrator, `:3100` Mission Control).
   - Fixed two live integration issues surfaced during verification:
     - `storage_projects.py` (`_ensure_project_row`): Ensured parent `projects` rows exist before inserting into FK-constrained `project_decisions` and `project_accepted_versions` (`POST /decisions`, `GET /decisions`, `PATCH` to `pinned`/`forgotten`, `GET /decisions/export`, and `GET /versions` all verified HTTP `200`).
     - `dependency_provisioner.py`: Returned non-crashing exit code `127`/`124` when a package-manager CLI binary (such as `npm` in the Python provisioner image) is absent or times out, and guarded `:ro` `/dep-cache` directory/manifest fallback writes inside `orchestrator` (`test_dependency_provisioner_phase4.py`: `10/10` passed).
   - Live Chromium UI audit across `/`, `/projects` (Project Decisions & Versions panel + Validated Starter Kits `kit-dispatch-form@1.0.0` / `kit-reporting-cli@1.0.0`), `/chat`, and `/settings` (`v2.0.0` footer + advisory recommendations notice) passed with `0` console errors and `0` page/HTTP errors.
2. **Live Strict Brownfield Benchmark (`docs/evidence/brownfield_benchmark_latest.md` -> `6/7` Honest Pass):**
   - Ran `.venv\Scripts\python.exe scripts/run_brownfield_benchmark.py --mode live --strict --gateway-url http://127.0.0.1:8100 --poll-timeout-s 720`:
     - **`c_buffer_lib`** (`c -> c`, `DEBUG_REPAIR`): `COMPLETE | PASS (c-tests) | PRESERVED`
     - **`csharp_net_console`** (`csharp -> csharp`, `BUG_FIX`): `COMPLETE | PASS (csharp) | PRESERVED`
     - **`flask_legacy_py`** (`python -> python`, `FEATURE_ADD`): `COMPLETE | PASS (python-tests) | PRESERVED`
     - **`maven_legacy_java8`** (`java -> java`, `REFACTOR`): `COMPLETE | PASS (java) | PRESERVED`
     - **`php7_legacy_app`** (`php -> php`, `MODERNIZATION`): `COMPLETE | PASS (php) | PRESERVED`
     - **`port_cli_py_to_go`** (`python -> go`, `PORT`): `COMPLETE | PASS (go) | PRESERVED`
     - **`express_cjs_node`** (`javascript -> javascript`, `FEATURE_ADD`): Blocked cleanly at the preservation gate in `mission-098ed162` because the generated edit added an unguarded `require('express')` into `test/router.test.js` in the offline `sandbox-test-node:1` runner (note: `mission-f30f4f42` completed `COMPLETE | PRESERVED` in the prior run).
3. **GitHub `Live Stack Gate` CI Fix (`.github/workflows/live-stack-gate.yml`, `tests/services/test_live_mission_flow_integration.py`):**
   - Scheduled `Live Stack Gate` run `50245785603` previously failed because the repository had no LLM API secrets attached, so the live mission honestly failed closed at codegen (`state=FAILED`, zero build artifacts) after completing the delegation chain, pod assignment, and `logicnodes` checks.
   - Updated `test_live_mission_flow_integration.py` (`_live_llm_credentials_present`) to enforce non-empty `size_bytes > 0` build artifacts whenever LLM keys or `LIVE_REQUIRE_BUILD_ARTIFACTS=1` are present and assert explicit fail-closed `state == "FAILED"` otherwise; added `dependency-provisioner` and optional `QUALIFICATION_*` key pass-through to `live-stack-gate.yml`.

## Start here (2026-12-17) - `v2.0.0`, Brownfield Runtime Fixes & Phases 4–8 Implementation

1. **Runtime Provisioning, Go & C Sandbox QC (`F02`, `Plan 2.2`, Track 1 fixes):**
   - **Dependency Provisioner Wiring (`services/orchestrator/orchestrator/dependency_provisioner.py`, `mission_flow_v2/phases_runtime.py`, `deploy/docker-compose.yaml`, `apps/mission-control/electron/{main,factory-stack}.ts`):** Added zip-slip-safe `_unpack_python_wheels`, `make_workspace_readable` permission alignment, `request_workspace_provisioning` (calling `DEPENDENCY_PROVISIONER_URL/internal/provision` with `execute_fetch=True`), bind-mounted `dep-cache` across `orchestrator`/`dependency-provisioner`/`sandbox-runner`, and `tests/benchmark/brownfield/flask_legacy_py/requirements.txt`.
   - **Pinned Go Test Sandbox (`deploy/sandbox-images/go/{Dockerfile,run-tests}`, `rqca_agent.py`, `scripts/verify_sandbox_images.py`):** Added `thefactory/sandbox-test-go:1` with symlinked pre-warmed stdlib `GOCACHE` fitting inside `--tmpfs=/tmp:size=64m`, registered in `Makefile`, CI, release workflow, and `factory-stack.ts`, and added `*_test.go` test-file naming in `rqca_agent.py`.
   - **C/C++ Makefile Tests & Post-Repair Preservation Refresh (`rqca_agent.py`, `phases_runtime.py`):** Enabled `Makefile` `test:` target execution under `/tmp/work` (`verified_scope_detail="tests"`, verified live on `c_buffer_lib`), fixed `_evaluate_workspace_preservation` ordering + in-loop post-repair refresh in `phases_runtime.py`, and bumped `scripts/run_brownfield_benchmark.py` default `--poll-timeout-s` to `720`.
2. **Phase 4 · Returning Projects (`F05`, `F06`, `F10`):**
   - Added `V012_project_decisions_and_versions.sql`, `storage_projects.py` (`upsert_project_decision`, `list_project_decisions`, `update_project_decision_status`, `export_project_decisions`, `record_accepted_version`, `list_accepted_versions`, `get_accepted_version`), `project_bus.py` (`build_project_decisions_context`, `check_decision_conflicts`), `/v1/operations/projects/{id}/{decisions,versions}` endpoints (`orchestrator` + `api-gateway`), `sow_store.py` (`StaleBaseError`, `compute_change_order_diff`), `workspace.py` (`MissionWorkspace.restore_version_to_new_workspace`, `build_version_restore_plan`), `sliced_execution.py` (`build_accepted_version_snapshot`), and Mission Control UI panels on `/chat` and `/projects`.
3. **Phase 5 · Prototype Approval & Workflow Replay (`F07`, `F08`):**
   - Added `prototype_design.py`, `workflow_replay.py` (capture-time redaction, consent/deletion controls, mock-vs-real honesty check, semantic control remap confirmation, stored-fixture duplicate detection), `apps/mission-control/app/lib/prototype-workflow.ts`, Prototype Option card in `ChatSowSection.tsx`, and `ComparisonReplayPane.tsx` on `/missions/output`.
4. **Phase 6 · Paired Port Equivalence & Multi-Component Integration (`F09`, `F15`):**
   - Added `equivalence_execution.py` (`run_paired_port_equivalence`), `equivalence_verifier.py` (`attach_paired_port_equivalence`), `project_bus.py` (`validate_component_dag`, `ComponentCycleError`, `UnresolvedContractChangeError`, `build_integrated_component_plan`), and `project_integration.py` (`verify_ui_api_schema_compatibility`, `invalidate_dependent_components`, `run_project_integration`).
5. **Phase 7 · Release, Maintenance & Starter Kits (`F16`, `F17`, `F18`) & Phase 8 · Optimization (`F19`, `F20`):**
   - Added `deploy_exporter.py` (`build_release_package_manifest`, `verify_release_package_manifest`, `rehearse_install_upgrade_rollback`), `maintenance_intake.py` (`intake_sanitized_issue_report`, `reproduce_issue_on_disposable_copy`, `ReadOnlyMaintenanceSchedule`), `starter_kits.py` (`kit-dispatch-form@1.0.0`, `kit-reporting-cli@1.0.0`), `model_experiments.py` (`evaluate_holdout_experiments`, `run_dual_candidate_experiment`, `select_candidate_revision`), and UI integrations in `template-catalog.ts`, `projects/page.tsx`, and `settings/{model-recommendations.ts,page.tsx}`.

## Start here (2026-12-16) - Supervised Beta UI (`F01`–`F04`, `F12`–`F13`) & audit closure (`A01`–`A16`)

1. **Supervised Beta Mission Control Features (`apps/mission-control`):**
   - **Requirement Receipts (`/missions/output`):** Added `app/lib/requirement-receipts.ts` (+ `requirement-receipts.test.ts`) and `app/(shell)/missions/output/components/RequirementReceiptsPane.tsx`, wired above `ArtifactMetaPane` in `output/page.tsx` to display per-requirement SOW acceptance status (`Verified` / `Failed` / `Blocked` / `Unverified`), Runtime QC / Baseline / Behavioural gate pills, and direct recovery/change actions.
   - **Repo Preflight Readiness (`/repo`):** Added `app/lib/repo-readiness.ts` (+ `repo-readiness.test.ts`) and wired the pre-generation Preflight Readiness Check panel into `repo/page.tsx` (detecting primary language maturity tier, manifests, test files, and size/empty warnings before paid generation).
   - **Decision-First Launch Pad & Scorecard (`/`):** Added `app/lib/recovery-options.ts` (+ `recovery-options.test.ts`), exported `LANGUAGE_MATURITY_ENTRIES` from `app/lib/language.ts`, and added Home quick actions (`New App in PM Chat`, `Import Existing Repo`, `Latest Output`), typed blocker recovery links inside `Needs Attention`, and the 20-language `Supported Languages & Maturity Scorecard` panel in `launch-pad.tsx`.
2. **Audit Findings `A08`, `A10`, `A16`, CodeQL `#645`, & Sandbox CI:**

1. **`A08` (P1 — Writable compiled test staging & behavioural evidence clarity):**
   - `services/orchestrator/orchestrator/baseline_verification.py` (`_wrap_workspace_test_command`): Keeps `/workspace` mounted `:ro` (preserving `SANDBOX_SECURITY_FLAGS`) and stages compiled/in-place-build languages (`c`/`cpp`/`rust`/`go`/`java`/`csharp`/`zig` or `make`/`cmake`/`mvn`/`gradle`/`dotnet`/`cargo`/`gcc`/`g++`/`cc`) into `/tmp/work` before executing tests.
   - `services/orchestrator/orchestrator/equivalence_verifier.py` (`attach_behavioural_report`): Exposes explicit `behavioural_evidence_state` (`verified`, `failed`, `unavailable`) and optional `require_evidence=True` enforcement (`blocked_by="behavioural_unavailable"`), leaving `skipped` advisory by default. Aligned `docs/HANDOFF_CURRENT.md` to `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED`.
2. **`A10` (P1 — Atomic spend reservation, cached-QC spend re-check, & strict ledger fail-closed):**
   - `services/orchestrator/orchestrator/sow_store.py` (`check_mission_spend_cap`): Added optional `strict=True` so missing actual spend (`actual_usd is None`) fails closed to `"pause"` when a cap is configured under `"pause"` policy.
   - `services/orchestrator/orchestrator/llm_cost_ledger.py` & `llm_delegation/providers.py` (`_call_provider`): Added loop-scoped async reservation guard (`register_mission_spend_policy`, `try_reserve_mission_spend`, `release_mission_spend_reservation`, `estimate_call_cost_usd`) preventing parallel calls from exceeding mission spend caps or dispatching when the ledger is unavailable.
   - `services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py`: Extracted `_refresh_spend_cap_state` so BOTH cached-QC and fresh-QC paths re-query live ledger spend and fail closed on ledger outage under `"pause"` policy while honoring explicit `operator_override=True`.
3. **`A16` (P2 — Shared gate extraction & `ASYNC240` cleanup):**
   - Extracted pure `_evaluate_runtime_qc_gate` in `phases_runtime.py` shared by cached and fresh paths.
   - Moved synchronous path staging into `asyncio.to_thread(...)` helpers (`_stage_equivalence_workspace` in `equivalence_execution.py`, `_stage_rqca_workspace` in `rqca_agent.py`, and `compose_file` resolution in `sandbox_exec.py`), clearing all `ASYNC240` findings (`0` remaining).
   - Added regression suite `tests/services/test_audit_a08_a10_a16.py` (`8` tests), verified full `pytest -n auto` (`0` failures), rebuilt `orchestrator` + `sandbox-runner`, verified live health, and pushed to `main` & `backup/main`.

## Start here (2026-12-14) - Audit remediation (`A01`–`A14`) & verification

1. **P0 / P1 Code & Delivery Integrity Fixes:**
   - **`A01` (`shared_runtime/pii_guard.py`, `services/orchestrator/orchestrator/file_tree.py`, `tests/services/test_phase0_audit_fixtures.py`):** Added `_FILE_PATH_TAIL_RE` / `_is_source_file_path_match` so slash-separated source/config paths (`src/main/java/com/example/legacy/LedgerCalc.java`) no longer match `API_KEY_B64` (`[REDACTED-KEY].java` collision eliminated while preserving credential redaction), and filtered `[REDACTED-` placeholder paths in `parse_file_tree` & `normalize_codegen_files`.
   - **`A02` (`services/orchestrator/orchestrator/mission_flow_v2/{phases_build,lifecycle}.py`):** Added `_is_blocked_delivery_metadata`, `quarantine_blocked_delivery`, and `__pycache__`/`.pyc`/`.pyo` skip in `parse_file_tree` disk fallback; blocked/failed/spend-cap outputs (`MISSION_COMPLETION_BLOCKED`, `MISSION_SECURITY_COMPLIANCE_BLOCKED`, `MISSION_DEPENDENCY_ABSORPTION_BLOCKED`) are moved into `delivery_dir/.blocked/<mission_id>` instead of remaining as verified live deliverables.
   - **`A03` (`apps/mission-control/app/(shell)/missions/output/{page,components/OutputHeader}.tsx`, `OutputHeader.test.ts`):** Bound Output acceptance persistence to `revisionFingerprint` (`${missionId}:${artifact_id}:${artifact_type}:${digest}`), disabled `Accept Code` during `loading` / blocked / empty text, and parameterized download links by `artifact_type`.
   - **`A04` & `A05` (`deploy/docker-compose.yaml`, `.env.example`):** Forwarded `MISSION_SECURITY_COMPLIANCE_ENFORCEMENT_ENABLED`, `LLM_SAFETY_BLOCK_ENABLED`, `AGENT_SCALING_ENABLED`, and `AGENT_HARNESS_ENABLED_ROLES` into `orchestrator`, and aligned `WORKSPACE_ROOT=/sandbox-workspace/workspaces` across `.env.example` and `dependency-provisioner`.
   - **`A06` & `A07` (`tests/benchmark/brownfield/port_cli_py_to_go/benchmark.yaml`, `scripts/run_brownfield_benchmark.py`):** Moved `reference_go/*` out of `expected_files` into `evaluator_files` (excluded from `_load_project_source_bundle`), rejected `started_only`/`DRY_RUN`/`fallback`/`REGRESSED`/`provenance_missing` in `compute_honest_pass`, added `--strict` exit handling, and stopped polling on all blocked chain events (`MISSION_SECURITY_COMPLIANCE_BLOCKED`, `MISSION_DEPENDENCY_ABSORPTION_BLOCKED`, `MISSION_COMPLETION_BLOCKED`).
   - **`A09` (`services/orchestrator/orchestrator/workspace.py`):** Fixed `url_to_path_compat` to `urllib.parse.unquote()` `file://` URIs before Windows drive-prefix normalization and reject non-local `file://` authorities.
   - **`A11` & `A14` (`services/orchestrator/orchestrator/milvus_store.py`):** Clamped `_point_id` to 63-bit signed `INT64` and kept `milvus_ready()` issuing bounded `has_collection` probes even after `_COLLECTION_CACHE` warmup.
   - **`A12` (`services/orchestrator/orchestrator/deploy_exporter.py`):** Included `missionId` and `artifactSha256` in the canonical ECDSA-P256-SHA256 signed payload for CycloneDX SBOMs (`test_phase8_deep_tech.py`, `test_mission_export_endpoints_unit.py`).
   - **`A13` (`services/orchestrator/orchestrator/{storage,storage_missions,routes/missions}.py`):** Added atomic row-locked `merge_mission_metadata_fields` (`SELECT ... FOR UPDATE`) for `PATCH /missions/{id}` (`test_qc_bug_fixes_unit.py`, `test_phase0_audit_fixtures.py`).
2. **Live Verification & Remaining Follow-Ups:**
   - **Live UI & Non-ZIP `/repo` (`A15`):** Verified `/repo` (`Local Folder` and `Git URL` tabs rejecting `file://evil-server/share/repo` and unmounted host paths cleanly with `400`), `/missions/output` (`mission-8b072857` Complete `Accept Code` + ZIP/.patch/SBOM exports vs `mission-46132fb2` Blocked disabled guard), and `/alerts` (`2` open alerts) with `0` uncaught console/page errors.
   - **Live Brownfield Benchmark (`docs/evidence/brownfield_benchmark_latest.md`):** Strict honest scoring recorded `0/7` honest passes within `360s` polling (`c_buffer_lib` C99 `make test` hit read-only workspace `.o` write; `csharp_net_console` & `express_cjs_node` reached `COMPLETE` + `QC PASS` shortly after the 360s poll window; `port_cli_py_to_go` was still finishing verification; `flask_legacy_py`/`maven_legacy_java8`/`php7_legacy_app` hit Gemini circuit-breaker fallback and were blocked by `MISSION_SECURITY_COMPLIANCE_BLOCKED`).
   - **Remaining Audit Items:** `A08` (semantic AST dependency parser & multi-turn agent harness wiring), `A10` (shared workspace-root/container staging parity for read-only C builds & host `/repo` Local Folder paths), and `A16` (long-horizon Phases 4–8 roadmap in `FUTURE_FEATURES_2026-12-12.md`).

## Start here (2026-12-13) - Full-stack debugging & error sweep fixes

1. **Runtime Reliability & Data-Plane Fixes (`P0`):**
   - **Milvus gRPC deadline & AnyIO threadpool protection (`services/orchestrator/orchestrator/milvus_store.py`, `main.py`, `routes/operations.py`, `services/api-gateway/api_gateway/main.py`):** Passed `timeout=settings.milvus_timeout_seconds` into `has_collection`, `create_collection`, `upsert`, and `query` and cleared `_CLIENT_CACHE`/`_COLLECTION_CACHE` on readiness failure; refactored `/health`, `/readyz`, `/internal/operations/summary`, and `/internal/operations/agents` to run optional probes concurrently (`probe_optional_stores`, `probe_jaeger_ready`, `_run_bounded_probe`) with `asyncio.wait_for` bounds; added configurable `GATEWAY_INTERNAL_TIMEOUT_SECONDS` (default `10.0`) on `_proxy_get_internal`. Cleared corrupted `thefactory-app_milvus-data` Docker volume so Milvus rebuilt `mission_knowledge` cleanly.
   - **Worker-to-Orchestrator Internal Auth (`services/orchestrator/orchestrator/settings.py`, `deploy/docker-compose.yaml`):** Registered `POD_{A..D}_SERVICE_API_KEY` and `AUDIT_SERVICE_API_KEY` in `Settings.worker_service_api_keys` / `api_key_roles` (`worker,mutate,internal,read`) and wired them through `deploy/docker-compose.yaml` into `orchestrator`, eliminating all `401 Unauthorized` errors from `pod-*-worker` and `audit-worker`.
2. **Audit Consumer, Observability, Tests & Hygiene (`P1`–`P3`):**
   - **`audit-worker` telemetry filtering (`services/audit-worker/audit_worker/main.py`):** Cleanly `xack`s `agents.telemetry.v1` / `AGENT_HEARTBEAT` / `AGENT_STATE_CHANGED` entries on `missions.state` without DLQ writes or error increments.
   - **Distributed tracing deps (`services/{pod-worker,protocol-bus-mcp,dashboard,audit-worker}/requirements.txt`):** Added pinned `opentelemetry-*` packages matching `orchestrator` (`No module named 'opentelemetry'` warnings resolved across all containers).
   - **Backend test fixes & deprecation cleanup:** Updated stale `sow_estimator` pricing bounds for `gemini-4-tiered` (`test_sow_estimator_unit.py`), mocked `research_qc_blocker` / `triage_test_failure` / `generate_rqca_assessment` in `test_baseline_equivalence_phase6.py` & `test_rqca_repair_unit.py`, pinned deterministic embeddings in `test_qdrant_store_unit.py`, migrated `jsonschema.RefResolver` → `referencing.Registry` in `test_refined_ir_projection_unit.py`, `test_refined_ir_unit.py`, and `test_examples_schema.py`, renamed `apps/mission-control/vitest.config.ts` → `.mts`, added `apps/mission-control/AGENTS.md` to `.gitignore`, locked `MCP_HOST_BIND=127.0.0.1` in `.env` & desktop `backend.env`, and installed `pytest-randomly`/`bandit` into `.venv`.
   - **Verification & Desktop Reinstall:** Rebuilt all affected Docker images, uninstalled/reinstalled `theFactory-MissionControl-Setup-0.1.0.exe` (`/currentuser /S`), verified `ruff` (`0` errors), `check_env --check-deps` (`exit 0`), `pytest -n auto` (`0` failures across `2,609` tests), Mission Control `lint`/`test` (`278/278`)/`test:e2e` (`25/25`), `:8100/:8101/:8102` endpoints (`HTTP 200`, `protocol-bus-mcp` bound `127.0.0.1:8102`), clean container logs, and live Mission Control Chromium routes.

## Start here (2026-12-12) - Gemini audit review

### Autonomous QC Research/Escalation, Lunar Tactics Live Build & Gemini 4 Role-Tiered Fleet (`2026-12-12`)
1. **Autonomous QC Blocker Research & PM Chat Selectable-Options Escalation:**
   - **Cross-slice & TypeScript Sandbox Gates:** Extended `services/orchestrator/orchestrator/cross_file_check.py` (`build_bundle_symbol_index`, `check_browser_bundle`) to index `.ts`/`.tsx`/`.js` exports, re-exports, and class methods (`missing_import_module`, `missing_named_export`, `missing_default_export`, `missing_class_method`), added vendored sandbox `tsc --noEmit` in `rqca_agent.py`, and added JS/TS dev/build tokens to `rqca_classification.py`.
   - **Multi-Turn Agent Research, Repair & PM Escalation:** Added `research_qc_blocker` (`AGENT-41-RQCA`) and `build_pm_qc_escalation` (`AGENT-01-PM`) in `llm_delegation/generators_artifacts.py`, bidirectional import dossiers in `rqca_repair.py` & `prompts.py`, and updated `phases_runtime.py` + `lifecycle.py` so `needs_user_input == false` repairs autonomously (including `fault in {"test", "both"}` test corrections and post-repair `_ensure_verified_build_artifact` re-export) while `needs_user_input == true` emits `MISSION_QC_DECISION_REQUIRED` and routes operators to `/chat?resolveBlockedMissionId=<id>` (`POST /v1/missions/{id}/resolve-qc-block`, `ChatClarificationPanel`).
   - **Live Proof (`mission-8b072857-5a07-4ba6-b125-7489bdf4da9b` — *Lunar Tactics*):** After our fixes went live, theFactory's own agents diagnosed cross-slice TS interface mismatches, fixed a Stage-2 `veteranRoster` carry-over bug in `src/engine/gameStateAndAI.ts`, corrected an odd-q ZOC neighbor test error, and delivered **`COMPLETE`** (`qc_verdict: PASS`, `exit_code: 0`, `equiv_status: passed`) in 3 autonomous turns with zero manual edits. Independent verification of the exported bundle ran `npx tsc --noEmit` (`exit 0`), `npx vitest run` (`6/6` passed), `npx vite build` (`exit 0`), and a multi-mode Chromium playtest (9-stage campaign, perks, ZOC/Support/Surround, split-screen clash, factory capture/deploy, skirmish generator, map builder, audio toggles) with `0` console/page errors. Preservation-blocked `mission-46132fb2` also verified `/chat?resolveBlockedMissionId=<id>` SOW-style option rendering cleanly.
2. **Gemini 4 Role-Tiered Agent Model Fleet (`gemini-4-tiered`):**
   - Migrated all 41 agents off deprecated `gemini-4-argon` onto role-tiered routing in `agent_integrations.py`, `.env.example`, `deploy/docker-compose.yaml`, `api_gateway/main.py`, `vault.ts`, and `settings/model-options.ts`:
     - **`gemini-4-carbon` (`4`):** `AGENT-02-CEO`, `AGENT-05-SECURITY`, `AGENT-08-COMPLIANCE`, `AGENT-41-RQCA` (`32,768` max output).
     - **`gemini-4-neon` (`26`):** `AGENT-01-PM`, `AGENT-10-TESTER`, `AGENT-39-DEPABS`, 4 Pod Managers, and all 19 Language Specialists (`65,536` max output).
     - **`gemini-4-hydrogen` (`11`):** 4 Pod Audits, `AGENT-03-BROKER`, `AGENT-04-ACCOUNTANT`, `AGENT-06-IS`, `AGENT-07-VC`, `AGENT-09-HW`, `AGENT-11-DEPLOY`, `AGENT-40-TESTDATA` (`65,536` max output).
   - Updated `capabilities.py` & `providers.py` (`maxOutputTokens` clamped to `32,768` for Carbon and `65,536` for Neon/Hydrogen), `llm_cost_ledger.py` & blended `sow_estimator.py`, `vault.ts` auto-migration from `gemini-4-argon` → `gemini-4-tiered`, and Settings UI preset buttons (`Gemini 4 Tiered`, `Carbon`, `Neon`, `Hydrogen`).
   - Verified live on `GET /internal/operations/agent-integrations` (`{"gemini-4-carbon": 4, "gemini-4-hydrogen": 11, "gemini-4-neon": 26}`), `http://localhost:3100/settings` (`0` console/HTTP errors), and rebuilt/reinstalled Windows `theFactory-MissionControl-Setup-0.1.0.exe`.

### Audit Review Checklist (Next Planning Track)
After reviewing the audit, read the [phased implementation plan](IMPLEMENTATION_PLAN_2026-12-12.md) and [feature roadmap](FUTURE_FEATURES_2026-12-12.md). Begin planning with item 0.1. The phases are proposed and no implementation work is marked complete.

Gemini, read the [December 12 audit](theFactory_Audit_2026-12-12.md) before continuing the earlier work below. The audit covers commit `9a3a5cb4` and saved desktop missions. Java mission `c01d44a1` showed Complete, but the production file changed only by a trailing blank line. Review finding 01 and the reproduced filename collision first. Use the report's remediation order and record confirmed results in [Current TODO](CURRENT_TODO.md). The audit did not implement fixes.

## Start here (2026-12-11) — state for the next session

1. **Live human-user desktop & `/repo` validation completed (`2026-12-11`):**
   Four live missions launched through Mission Control UI (browser operator driving `/repo`, `/chat`, `/missions/detail`, and `/missions/output`) verified the desktop & brownfield pipeline end-to-end:
   - **Dungeon Chomp (`BUILD_NEW`, 3 slices HTML5/CSS/JS):** `mission-7f75d04d-054a-4a55-a2da-7cf5cba6c534` → **`COMPLETE`** (`$0.3121` vs `$0.2499` quote / `$0.9996` cap, `Keep going`); `browser-smoke PASS` (`291` frames, `7` clicks, `793,311` draw calls) after 1-attempt surgical repair succeeded (`MISSION_RUNTIME_QC_REPAIRED`); all 5 files + `.patch` saved on disk.
   - **`c_buffer_lib` (`IMPORT_MODERNIZE` / C99 `DEBUG_REPAIR`):** `mission-fcaa17f0-664d-4d4c-a770-8e3ce282dbef` (`ws-f08072de12b7`) → **`COMPLETE`** (`$0.0419` vs `$0.0439` / `$0.1756` cap); fixed off-by-one `needed + 1 > sb->cap` in `src/strbuf.c`; baseline preservation `PRESERVED`, Runtime QC `ADVISORY`/`DRY_RUN` due to single-file compile missing `strbuf.h`.
   - **`flask_legacy_py` (`IMPORT_MODERNIZE` / Python `FEATURE_ADD`):** `mission-46132fb2-14a6-4480-b7ef-b257b7a5ec0b` (`ws-9dca76e1b5e9`) → **`VERIFIED` (`Blocked: Preservation`)** (`$0.1122` vs `$0.0778` / `$0.3112` cap); triage caught `app.py` missing `create_app`, 2 repair attempts rolled back, and the preservation gate cleanly blocked broken delivery (`10` baseline tests regressed).
   - **`port_cli_py_to_go` (`PORT` Python → Go CLI):** `mission-9eb751fd-9aba-4932-b718-87eb8978c402` (`ws-b41c87df1a69`) → **`COMPLETE`** (`$0.0693` vs `$0.1250` / `$0.5001` cap); Behavioural Verification **`passed` (`10/10` vectors)** and generated working Go code.
2. **All UI, workspace, PORT, and benchmark defects found during live human testing are fixed & verified:**
   - Normalized `approved_at` UTC timestamps (`...Z` vs `...+00:00`) in `review-approvals.ts` HMAC digests so signed `/repo` → `/chat` approvals match Postgres timestamps.
   - Added editable-target shortcut guard in `keyboard-shortcuts.tsx` so `Ctrl+A` / single-key shortcuts never hijack text inputs.
   - Merged `bound_ws.build_source_bundle_excerpt()` into sliced `generated_output` (`phases_build.py`) and excluded `__pycache__`/`.pyc`/`.pyo` in `workspace.py` and `/api/repo/archive.ts`.
   - Filtered filename tokens (`app.py`) in `_pm_product_clarifying_questions` (`llm_delegation/text.py`) so headless backend/CLI/library requests skip irrelevant web UI questions.
   - Fixed `generate_migration_notes` (`sliced_execution.py`) `target_language` & `preservation` resolution, added `#repo-target-language` selector (`repo/page.tsx` + `/api/repo/review`), and updated `_check_language_content_signature` (`equivalence_verifier.py`) to inspect non-`.py` target files in multi-file `PORT` bundles.
   - Guarded `Accept Code` in `OutputHeader.tsx` on `isCompletionBlocked(mission)`, improved `missionTitle()` fallbacks, fixed `DeliveryPanel`/`MissionProgressPanel` slice delivery status + `.phase-step` pill wrap, and aligned `run_brownfield_benchmark.py --mode live` with `api-gateway` intake/poll schemas.
   - Completed a full 22-route + global chrome QC review and fixed all 7 discovered bugs: whitelisted `PATCH /v1/missions/{id}` inline rename, `StatusBadge` boolean-child label extraction + `/missions` card overflow wrap, `/settings` duplicate `<h1>`, `/projects` swapped table `aria-label`s, `/missions/output` `Blocked: <gate>` + `Download .patch` + `Download SBOM` + `__pycache__`/`.pyc`/`.pyo` workspace tree filtering, `CostPanel` blank Agent ID fallback, and `ShellFooter` on 404 routes.
   - Completed a live UI mutation, export, LogicNodes, multimodal PNG chat, and 7-repo live brownfield benchmark sweep (`maven_legacy_java8` first live `REFACTOR` reached `COMPLETE` + `honest_pass: true`; `c_buffer_lib` reached `COMPLETE` with single-file `DRY_RUN`), and fixed all discovered issues: multimodal `data:*;base64,...` URI preservation (`pii_guard.py`) + `_SECRET_LIKE_PATTERN` lookbehind (`llm_delegation/text.py`), `ORCHESTRATOR_ADMIN_API_KEY` maintenance routing + writable temp fallback (`system_maintenance.py`), `BUG_FIX`/`FEATURE_ADD`/`MODERNIZATION` aliases (`mission_types.py`) + stricter `DRY_RUN` scoring & `420s` poll timeout (`run_brownfield_benchmark.py`), and `.contract-edit-field--grow` modal flex layout (`globals.css`).
   - Updated `api-gateway`, `orchestrator`, and `mission-control` containers in `thefactory-app`, rebuilt/reinstalled the Windows Mission Control NSIS desktop app, and live-verified the fixes: multimodal PNG SOW drafted with zero `[REDACTED-KEY]`, `Edit Feature Contract` modal layout has `39px` spacing with zero overlap, and `POST /v1/maintenance/diagnostics` (gateway `:8100` & Mission Control `:3100`) returned `HTTP 200` (`{"ok":true,"bundle_path":"/tmp/thefactory-maintenance/diagnostics/..."}`).
3. **Remaining next actions:**
   - **Re-run automated live brownfield benchmark:** Execute `scripts/run_brownfield_benchmark.py --mode live` now that `BUG_FIX`/`FEATURE_ADD`/`MODERNIZATION` aliases are live in `api-gateway`/`orchestrator`, validating `csharp_net_console`, `express_cjs_node`, `flask_legacy_py`, and `php7_legacy_app` live.
   - **Spend-cap continuation & non-ZIP `/repo` intake live checks:** Exercise an organic 4x spend-cap pause (`CostPanel` `Continue mission`) and `/repo` `Local Folder` / `Git URL` import tabs live.
   - **Equivalence measurement (`docs/WORK_QUEUE.md` #13):** Run at least 20 live missions across diverse workloads (Greenfield web/CLI/API + Brownfield repair/feature/port) and review equivalence coverage before enabling `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED=true`.
   - **Live-stack brownfield benchmark:** Execute `scripts/run_brownfield_benchmark.py --mode live` against a staging stack with funded API keys to record an automated baseline benchmark report under `docs/evidence/`.
   - **Public release (`docs/WORK_QUEUE.md` #14):** Cut the first `v*` tag when ready to publish signed release installers/artifacts via `.github/workflows/release.yml`.

---

## Start here (2026-12-10) — state for the next session

**Completed on `2026-12-10` — 20/20 All-Language Specialist Validation & Equivalence:**
- **Live 9-language Tier 2/3 validation (`docs/evidence/tier23_specialist_{validation,rerun,rerun2,rerun3}_20261210.json`):** Validated the 9 remaining languages alongside the 11 Tier 1 languages so **all 20/20 supported languages** now reach `COMPLETE` (`MISSION_DELIVERED`) and `contract_oracle` behavioural equivalence `passed`:
  - Passing out of the box (`3/9`): `r` (`12/12`, QC `PASS`), `julia` (`8/8`, QC `PASS`), `matlab` (`7/7`, Octave `DRY_RUN started_only`).
  - Passing after fixes (`6/9`): `cpp` (`7/7`), `zig` (`8/8`), `mathematica` (`11/11`), `ocaml` (`8/8`), `c` (`7/7`), and `haskell` (`12/12`).
- **Blocked-missions alert cleared:** Transitioned all historical completion-blocked missions to `FAILED` (`0` open `missions-completion-blocked` alerts in `/v1/operations/alerts`).
- **Fixes shipped in this pass:**
  - `services/orchestrator/orchestrator/file_tree.py`, `llm_delegation/normalizers.py`, `mission_flow_v2/phases_build.py`: filtered native build configs (`Makefile`, `CMakeLists.txt`, `build.zig`, `dune-project`, `.cabal`, etc.) and PascalCase/folder test files (`TestMain.hs`, `test/`), scored C/C++/Haskell/OCaml/Mathics `.wls` entrypoints, and added `resolve_primary_filename`.
  - `services/orchestrator/orchestrator/rqca_agent.py`, `rqca_classification.py`, `equivalence_execution.py`: linked multi-file C/C++ non-test sources (`-I/workspace`), added `ghc -v0 -i/workspace` for clean Haskell CLI stdout, compiled staged OCaml modules via `ocamlc -I /tmp/oc`, recognized `libc`/`stdc`/etc. as C/C++ stdlib, and filtered self-declared local package names (`strip_local_bundle_dependencies` for `.cabal` etc.).
  - `services/orchestrator/orchestrator/security_compliance.py`: restricted `_SECRET_PATTERNS` to single lines + unspaced quoted tokens, eliminating cross-file matches on `"Invalid integer token: " ++ token`.
  - `deploy/sandbox-images/{zig,mathematica}/`, `services/orchestrator/orchestrator/llm_delegation/prompts.py`, `deploy/docker-compose.yaml`, `Makefile`, `apps/mission-control/electron/factory-stack.ts`, `.github/workflows/{ci,release}.yml`, `scripts/verify_sandbox_images.py`: added pinned `thefactory/sandbox-zig:1` (Zig `0.13.0`) and `thefactory/sandbox-mathematica:1` (Mathics3 with readable `/home/ubuntu`) plus Zig/Mathics3 codegen guidance.
- **Remaining owner-gated / next items:**
  1. **#13 — Measure behavioural equivalence across ≥20 real missions** before enabling `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED`.
  2. **CI / Live Brownfield Benchmark:** Attach staging/qualification provider keys for `.github/workflows/live-stack-gate.yml` and Weekly Qualification, and run `scripts/run_brownfield_benchmark.py --mode live`.
  3. **#10 & #14 — First public release:** Operator polish, tag `v*`, make GHCR packages public, and optional code signing (`docs/ELECTRON_INSTALLER.md`).

**Merged on `main` earlier (`6cee875`..`f4ec9f92`, synced with `backup/main`):**
- **#736** (`384f92c`) and **#737** (`07e7bea`), including the December 1 follow-up.
- **#756** (`013953c`): RQCA surgical repair `filename`/metadata preservation + `GENERATED_OUTPUT_CREATED` length fix, Missions live progress indicator (`mission-progress.ts`, `MissionProgressPanel.tsx`), app-wide `ShellFooter`, per-launch desktop secret (`MISSION_CONTROL_DESKTOP_TOKEN` / `X-Desktop-Auth`), and NSIS `route-cache` uninstall cleanup.
- **#757** (`50c533b`) & **#758** (`6cee875`): Remediated all 14 npm Dependabot alerts (`cross-spawn`, `minimatch`, `tar`, `ws`, `@electron/asar`, `glob`, `@lhci/cli`), removed `apps/mission-control/patches/@lhci+utils+0.15.1.patch`, cleaned up unneeded local/remote branches (`0` open Dependabot alerts on GitHub).

**Completed after `068c2a1` (2026-12-09 — 11/11 Tier 1 Specialist Validation & Equivalence):**
- **Live 11-language Tier 1 validation (`scripts/language_coverage_batch.py`, `docs/evidence/tier1_specialist_{validation,rerun,rerun2,rerun3,rerun4,rerun5,rerun6}_20261209.json`):** Closed the final `scala`, `kotlin`, and `typescript` equivalence-runner edge cases, rebuilt `orchestrator` (`3c07ecef331c`) and `theFactory-MissionControl-Setup-0.1.0.exe`, cleanly uninstalled & reinstalled locally, and verified **11/11 `COMPLETE`** (`MISSION_DELIVERED`, `generation_source: llm`) with **11/11 contract-oracle behavioural equivalence `passed`**:
  - Full pass (Runtime QC `PASS (tests)` + Contract Equivalence `passed`): `python` (`12/12`), `javascript` (`2/2`), `java` (`6/6`), `csharp` (`7/7`, Rerun 1), `ruby` (`1/1`, Rerun 1), `php` (`9/9`, Rerun 2), `scala` (`7/7`, Rerun 3), `kotlin` (`7/7`, Rerun 4), and `typescript` (`11/11`, Rerun 6).
  - Build + Contract Equivalence `passed` (QC `DRY_RUN` `started_only` under the 64MB `/tmp` sandbox): `rust` (`9/9`, Rerun 1) and `go` (`12/12`, Rerun 2).
- **Fixes shipped in this follow-up pass:**
  - `services/orchestrator/orchestrator/equivalence_execution.py`: filtered `_unmet_dependencies` through `_split_test_dependencies` in `run_contract_equivalence` (so test-only `kotlin-test` does not skip program equivalence), added `_resolve_scala_main_class` for Scala 3 `object`/`@main def` entrypoints, and staged safe relative sibling paths alongside flat basenames.
  - `services/orchestrator/orchestrator/rqca_classification.py`: recognized bare `kotlin-stdlib*`, `scala-library*`, and `scala3-library*` alongside Maven coordinates as offline stdlib.
  - `services/orchestrator/orchestrator/file_tree.py`, `mission_flow_v2/phases_build.py`: added `_entrypoint_score` in `primary_source_filename` and passed slice file contents so executable CLI entrypoints (`sum_integers.ts`) beat helper libraries (`sum.ts`).
  - `services/orchestrator/orchestrator/rqca_agent.py`, `llm_delegation/prompts.py`, `llm_delegation/generators_artifacts.py`: added Deno `--sloppy-imports`, TypeScript ESM default-import/`process.exit` guidance (avoiding frozen namespace `process.exitCode` `TypeError`), and explicit `fs.readFileSync(0)` / `vi.spyOn(node:fs)` Vitest guidance.

**Merged earlier on `main` (`068c2a1`, synced with `backup/main`):**
- **#736** (`384f92c`) and **#737** (`07e7bea`), **#756** (`013953c`), **#757** (`50c533b`), **#758** (`6cee875`), and **#759** (`068c2a1`: Round 1 & 2 Tier 1 fixes, initial evidence JSONs, refreshed `docs/screenshots/*.png`, and `README.md` / docs sync).

**Remaining owner-gated / next items:**
1. **Validate Tier 2/3 languages (9 remaining):** `c`, `cpp`, `zig`, `r`, `matlab`, `julia`, `mathematica`, `haskell`, `ocaml` (via `scripts/language_coverage_batch.py`).
2. **#13 — Measure behavioural equivalence across ≥20 real missions** before enabling `MISSION_EQUIVALENCE_ENFORCEMENT_ENABLED`.
3. **CI / Live Brownfield Benchmark:** Attach staging/qualification provider keys for `.github/workflows/live-stack-gate.yml` and Weekly Qualification, and run `scripts/run_brownfield_benchmark.py --mode live`.
4. **#10 & #14 — First public release:** Operator polish, tag `v*`, make GHCR packages public, and optional code signing (`docs/ELECTRON_INSTALLER.md`).

---

## December 1 mission completion follow-up (merged in `07e7bea`)

Dungeon Chomp rerun `mission-2daef7f9-06ac-49b4-925a-9052e6cbffb4` committed all three slices, passed browser smoke and eight Vitest tests after one repair, and spent $0.3712 against its $1.3872 cap. The completion gate blocked the run because its new Git workspace had no preservation baseline. The SOW specified greenfield. The generic runtime QC message contradicted the successful runtime verdict.

The update follows this order:

1. Use the baseline policy to scope preservation. Keep the gate for existing behavior and reuse valid cached runtime QC on recovery. Record preservation by name when it blocks.
2. Persist slice starts and show the active and committed slices in Live Progress. Display smoke, tests, preservation, and behavioral evidence separately.
3. Return from PM clarification to the SOW for an explicit launch.
4. Let operators continue a spend-paused build from Token Usage & Cost Analysis. The approval applies to the current build and leaves its other delivery gates in force.
5. Verify the build and the existing preservation tests, integrate the prerequisite stacked changes, and build the desktop installer and service images. Confirm startup and retry delivery of the saved mission without paying to generate it again.

## Start here (2026-12-01) — state for the next session

**Open PRs — merge in this order**
1. **#736** `claude/sandbox-jsdom` → `main`: jsdom 29.1.1 in the node sandbox image, every slice's files delivered, the Tester sees the whole bundle (48k-char test code), subdirectory staging in runtime QC, DOMContentLoaded re-dispatch, repair returns changed files only (commits `b9c0b70`, `fc8edd4`).
2. **#737** `claude/complete-qc-fix` → `claude/sandbox-jsdom` (stacked; retarget to `main` once #736 merges): the five root-cause fixes below (commit `7726027`). Auto-fix is on for it. No CI checks had reported when the session ended — the workflows may only trigger on PRs into `main`, so expect them after the retarget.

The user merges with "It's green, merge". Never enable auto-merge unless asked.

**What #737 changes (root-cause fixes from the "Dungeon Chomp" reruns 5–8)**
- **Workspace for every sliced build:** `workspace.ensure_mission_workspace` creates an empty git workspace for greenfield missions; every slice commits into it; later slices see earlier slices' files (`_earlier_slice_files_for_prompt`, 20k chars/file, 90k total).
- **Browser smoke gate:** `deploy/sandbox-images/node/browser-smoke` (LF, `chmod 0555`) loads `index.html` in jsdom, runs local scripts in order, drives clicks/keys for ~3.5 s, and fails on an uncaught error (file:line), a missing local script, or a canvas never drawn to. Exit 0 PASS / 1 FAIL / 3 UNSUPPORTED (module scripts). `rqca_agent.run_runtime_qc` runs cross-file check → smoke (a FAIL returns) → `_run_runtime_qc_core` → merge (generated tests become `advisory_tests` when the smoke passed).
- **Cross-file check:** `orchestrator/cross_file_check.py` — `missing_script`, `case_mismatched_call`, `missing_element_id`.
- **Test-vs-code triage:** `llm_delegation.triage_test_failure`; `phases_runtime._retry_with_corrected_tests` regenerates wrong tests once (`MISSION_RUNTIME_QC_TRIAGED`, `metadata.runtime_qc_triage`) before code repair.
- **Spend and quota:** cap = 4x the likely quote (`CAP_MULTIPLE_OF_LIKELY`); the quote scales with deliverable count (7 files ≈ $0.35 likely / $1.39 cap); SOW field `on_spend_cap` = `pause` | `continue` (Chat SOW panel radio "If spend passes the cap"); `check_mission_spend_cap` returns `over_cap_continue` for continue. A hard-quota 429 ("spending cap", `insufficient_quota`, …) is not retried, opens the breaker for 15 min (`health.record_quota_exhausted`), and the mission failure reason names it.
- **Evidence:** on rerun 6's bundle the smoke found `js/game.js:365 loadFloor: floorDef undefined` and the cross-file check found exactly `gainXP` vs `gainXp`. Backend 2,567 passed / 0 failed / 6 skipped; Vitest 263; e2e 25; `tsc` clean.

**Blocked on the operator**
- The Gemini project hit its **monthly spending cap** (HTTP 429 `RESOURCE_EXHAUSTED`). Reruns 7 and 8 failed on it; rerun 8 (`mission-5875a911`) showed the new quota message live. Nothing in #737 has been validated end to end until the cap is raised in Google AI Studio. Then rerun Dungeon Chomp (re-POST the fields of `mission-5b7ba2b4-30e0-4d16-9daf-e057bf0b7560` to `/api/gateway/v1/missions` with a fresh `Idempotency-Key`) and choose "Keep going" for the spend cap.

**Next work (after the live rerun)**
1. **Spend-cap continuation implemented in the December 1 follow-up.** Use Token Usage & Cost Analysis to approve the current build and retry completion. Desktop verification is still pending.
2. RQCA surgical repair returned `DRY_RUN` in the desktop stack (reruns 4 and 6) — find out why repair runs dry there.
3. The SOW panel's new spend-cap radio group has not been looked at on screen (the PM needs a live LLM to draft a SOW); check it with the first live mission.
4. Still queued from 2026-11-23: live "still working" indicator on `/missions` and `/missions/detail`; app-wide footer (`docs/CURRENT_TODO.md` → Active Work Queue).

**Installed desktop app** runs #737's code: orchestrator `e14378de86ad`, mission-control `1a16a71c07f2`, node sandbox `3296374542fc` (retagged to `ghcr.io/kherrera6219/thefactory-*:{latest,v0.1.0}`), port 47631.

**Gotchas (new this session)**
- Every desktop launch retags `ghcr.io/kherrera6219/thefactory-sandbox-*:v0.1.0` onto `thefactory/sandbox-*:1` — after rebuilding a sandbox image, retag it to the ghcr name too, or the stale image returns.
- When the backend is already healthy the app skips `compose up`, so a reinstall does not recreate containers. From `%LOCALAPPDATA%\Programs\theFactory Mission Control\resources\deploy` run `docker compose -p thefactory-app --env-file "%APPDATA%\theFactory Mission Control\backend.env" -f docker-compose.yaml -f docker-compose.installer.yaml up -d --no-deps --no-build orchestrator mission-control`.
- The vendored node runner lives at `/opt/factory/run-tests` (use `--entrypoint` for offline runs); jsdom error stacks are in `err.cause`.
- After `npm run test:e2e`, restore `apps/mission-control/next-env.d.ts` (`git checkout -- ...`). Leave the untracked `apps/mission-control/AGENTS.md` uncommitted.
- Run the backend suite with `LIVE_GATEWAY_URL=http://127.0.0.1:1 LIVE_ORCHESTRATOR_URL=http://127.0.0.1:1` or it launches paid missions on the desktop stack.

The desktop rebuild + reinstall procedure is unchanged — see the 2026-11-25 block below.

---

## Previous start-here (2026-11-25) — superseded by 2026-12-01

**Where things stand**
- 2026-11-25 (later): code-generation timeout fixes for the "Dungeon Chomp" failure — see the entry at the top of `docs/CURRENT_TODO.md`. Codegen now gets `LLM_CODEGEN_TIMEOUT_SECONDS` (600 s), the full output budget (`LLM_CODEGEN_MAX_OUTPUT_TOKENS`) with lighter thinking, per-file retry for multi-file slices, a slice-scoped codegen prompt, continuation of replies cut off at the model's 32,768-token cap, no retries on read timeouts; empty codegen fails the mission with a reason; the planner sees the SOW; the Tester writes tests for the runner's framework (Vitest for JS/TS). The third rerun generated all slices; it was blocked by Jest-vs-Vitest tests and the spend cap. The fourth rerun (`mission-80e4b48e`) ran Vitest tests as intended but they failed on an incomplete hand-made DOM stub (the node sandbox has no jsdom), and the spend cap blocked again. The DOM part is fixed (jsdom in the node sandbox image, 2026-11-30). The fifth rerun (`mission-bb6e5bcc`) showed three more defects, fixed the same day: sliced greenfield missions delivered only the last slice's files, the Tester's test code was cut at 10,000 chars (unparseable), and the Tester saw only 8,000 chars of the artifact. The sixth rerun (`mission-56043869`) ran the tests for the first time (2/8 passed) and led to four more fixes: later slices see earlier slices' files, runtime QC stages subdirectory files at their paths, the Tester re-dispatches DOMContentLoaded, and self-repair returns only changed files. Then the root causes were fixed (branch `claude/complete-qc-fix`): sliced builds always commit into a workspace, browser apps are gated by the `browser-smoke` jsdom check plus a static cross-file check (generated tests advisory), failing tests are triaged before repair, the spend cap is 4x a file-count-aware quote with a SOW "stop and ask me / keep going" choice, and an exhausted provider account is named instead of retried. A spend-cap pause still has no resume path. After pulling, rebuild the node sandbox image (`make sandbox-images`); for the desktop app also retag it to `ghcr.io/kherrera6219/thefactory-sandbox-test-node:v0.1.0`, because every launch retags that name onto `thefactory/sandbox-test-node:1`. Live rerun results are in `docs/CURRENT_TODO.md`.
- `main` contains everything from the 2026-11-22..25 review sessions (PRs #693, #694, #705–#710). Work branch was `claude/thefactory-app-review-a83894`; every PR is merged, nothing is pending.
- CI on `main` was red from #706 until #710: five Playwright e2e specs still expected the old UI ("View Live" links, "Windowed rows", the removed Settings preference inputs). Fixed in #710; the full e2e suite (25 tests) passes locally. Confirm the first `CI` run after #710 is green before starting new work.
- Still red and **not** caused by code: the daily **Live Stack Gate** and weekly **Qualification** workflows need staging / `QUALIFICATION_*_API_KEY` provider secrets.
- The installed Windows desktop app (`%LOCALAPPDATA%\Programs\theFactory Mission Control`) runs this code: orchestrator, api-gateway and mission-control images were rebuilt and retagged `ghcr.io/kherrera6219/thefactory-*:{latest,v0.1.0}`, and the installer was rebuilt and reinstalled. It serves on the stable port **47631** (`%APPDATA%\theFactory Mission Control\embedded-port.json`); mission output lives in `%APPDATA%\theFactory Mission Control\output`.

**Next update — queued, not started (details in `docs/CURRENT_TODO.md` → Active Work Queue, order in `docs/WORK_QUEUE.md` → Next up 4–6)**
1. **Spend cap at 4x the quote + a SOW choice "stop and ask me / keep going"** when the cap is exceeded. Today the cap is `high_usd x CAP_FACTOR` (~1.76x the likely quote) and `check_mission_spend_cap` always pauses; 6 of 10 blocked missions on 2026-11-23 were spend-cap stops after passing QC. Touch points: `sow_estimator.estimate_mission_cost`, `sow_store.check_mission_spend_cap`, `mission_flow_v2/phases_runtime._prepare_runtime_qc`, Chat SOW panel, mission cost panel.
2. **Live "still working" indicator on `/missions` and `/missions/detail`**, reusing Chat's `PmThinkingIndicator` / `lib/pm-progress.ts` pattern (elapsed, time in phase, in-phase estimate, slow-phase notice, in-progress badges in lists).
3. **App-wide footer** in `app/(shell)/layout.tsx` with a viewport-filling main column so short pages stop ending in empty black space.

**Other open items worth knowing**
- No per-launch desktop secret yet: the embedded server still uses the blanket `OPERATOR_SESSION_BYPASS`; `proxy.ts` blocks browsers (DNS rebinding / CSRF) but not other local processes.
- The uninstaller still leaves `resources\app.asar.unpacked\.next\standalone\.next\server\route-cache` behind (cache only; delete before reinstalling).
- The brownfield benchmark has only run offline (0/7 honest pass); behavioural-equivalence enforcement is still advisory.
- Builder and LogicNodes are out of the sidebar (routes kept). Mission Detail links to LogicNodes when a mission has extracted nodes.

**Gotchas from these sessions**
- **Running the full backend suite while the desktop stack is up creates real, LLM-spending missions** (live data-plane tests auto-detect `127.0.0.1:8100`). Run it as `LIVE_GATEWAY_URL=http://127.0.0.1:1 LIVE_ORCHESTRATOR_URL=http://127.0.0.1:1 python -m pytest tests ...` unless live tests are wanted.
- `pytest` exits 1 locally with 0 failures because a test writes `reports/` into the repo root (conftest pollution guard). Read the junit XML (`--junitxml=...`) and `rm -rf reports` afterwards.
- Run the Playwright e2e suite (`npm run test:e2e` in `apps/mission-control`) after UI changes — Vitest alone missed the #706 breakage.
- Heartbeat synthesis lives only in `heartbeat_service.py`; `main.py` re-exports it. Do not add copies back (stale copies in `main.py` were what ran until 2026-11-23).
- npm's allow-scripts policy skips Electron's postinstall: after `npm ci`, run `node node_modules/electron/install.js` before `npm run electron:package`.

**Desktop rebuild + reinstall (verified procedure)**
1. `docker compose -f deploy/docker-compose.yaml build orchestrator api-gateway mission-control` (add `pod-a-worker protocol-bus-mcp` if they changed).
2. Retag each `deploy-<svc>:latest` as `ghcr.io/kherrera6219/thefactory-<svc>:latest` and `:v0.1.0` (`pod-a-worker` → `thefactory-pod-worker`).
3. `cd apps/mission-control && npm run electron:package` → `dist/installers/theFactory-MissionControl-Setup-0.1.0.exe`.
4. Close the app, run `"%LOCALAPPDATA%\Programs\theFactory Mission Control\Uninstall theFactory Mission Control.exe" /S /currentuser` (keeps data), delete the leftover `route-cache` folder, then run the new installer with `/S /currentuser` and launch it. Confirm the containers run the new image IDs and are healthy.

---

## Latest session (2026-11-23) — details

**COMPLETE — 2026-11-23 (later): Mission Control page-by-page review fixes and PM chat timeout.**
- **PM chat "fallback" was a browser timeout:** `createPmFeatureContract` aborted after 30 s while a grounded, high-effort SOW takes 30–60 s (Gemini is allowed 180 s). The chat then silently substituted a Builder preview labelled "local fallback" while the real contract finished server-side seconds later. Timeouts are now aligned (gateway 220 s → Next route 230 s → browser 240 s), Chat reports a real PM failure and keeps the message instead of substituting a Builder result, and `_call_gemini` logs unparseable replies. Verified: "build me a RPG version of pac man" returned a real contract in ~35 s.
- **PM "still working" indicator (`chat/components/PmThinkingIndicator.tsx`, `app/lib/pm-progress.ts`):** while the PM drafts, Chat shows a live elapsed timer, the stage a draft is typically in, and a time-based progress bar labelled as an estimate (the PM call has no server-side progress events), turning amber with a "taking longer than usual" note after 90 s.
- **Completion-blocked missions:** new `orchestrator/mission_attention.py` (system-mission and completion-blocked rules) and `app/lib/mission-status.ts` (UI mirror). `/internal/operations/summary` excludes the two Knowledge Lake bootstrap rows and adds `blocked_mission_ids` and `knowledge_embedding_provider`; the blocked alert names its missions with a real first-seen time and clears when none remain; blocked missions show as amber "Blocked" with the gate and reason everywhere.
- **Spend-cap blocks were recorded as runtime-QC failures** (`mission_flow_v2/lifecycle.py`): six live missions passed QC but were parked as "runtime QC did not pass". The chain trace now records `gate: spend_cap` with actual/cap USD.
- **Duplicate heartbeat synthesizer:** `main.py` still held and ran its own copies of the heartbeat functions after the extraction to `heartbeat_service.py`, so fixes there never ran (including F6 "synthesized agents claim no live probe"). `main.py` now re-exports the `heartbeat_service` versions; synthesized agents ignore blocked and system missions, and Deployment no longer counts completed missions as queued work.
- **Database diagnostics** count rows exactly below 200k (pg `reltuples` showed 0 artifacts / 0 knowledge rows on a young install).
- **Desktop app:** mission output moved from the install folder (deleted on uninstall; unwritable under Program Files) to `%APPDATA%\theFactory Mission Control\output` via `MISSION_OUTPUT_HOST_ROOT` / `MISSION_OUTPUT_ROOT`; the embedded server keeps a stable port (`embedded-port.json`, default 47631) so browser storage (chat history, tour) survives restarts.
- **UI:** Home counts (in progress / complete / needs attention) and a Needs Attention list; readable mission titles and search across Missions, History, palette, Audit; History filters fixed ("Completed" matched VERIFIED); Missions layout no longer collapses at the 1024 px window minimum; page headers wrap; Agents grid renders all rows; Performance rebuilt on real mission data; `/dashboard` redirects to `/`; Ctrl+K finds pages; Settings shows live runtime values (dead browser-only preferences removed), real version, and a bulk "apply key to all agent slots"; Prune asks for confirmation; Chat composer layout; disabled-button styling; CSP `frame-ancestors` moved to a header; Builder and LogicNodes removed from the sidebar (routes kept; LogicNodes linked from mission detail).
- **Verification:** backend 2,516 passed / 0 failed (live tests pointed at an unreachable URL so no live missions were created); Mission Control `tsc` + Vitest 258/258; rebuilt orchestrator, api-gateway, mission-control images and reinstalled the desktop app; pages re-checked in the browser at 1366 px and 1024 px.

**COMPLETE — 2026-11-23: Full App Review Remediation & Mission Control Localhost Guard (PRs #693, #694, #705).**
- **Mission Control DNS-rebinding / CSRF guard (`apps/mission-control/proxy.ts`, `app/lib/server/request-origin-guard.ts`):** With `OPERATOR_SESSION_BYPASS=true` (desktop embedded server, compose `127.0.0.1:3100`) any web page could read mission data through a DNS-rebound Host and send cross-site `text/plain` POSTs to `/api/vault`. A Next 16 proxy now pins `Host` to `localhost` / `127.0.0.1` / `[::1]` while the bypass is on (`421`; `MISSION_CONTROL_ALLOWED_HOSTS` admits extra names and is then enforced even without the bypass) and refuses requests Fetch Metadata marks `cross-site` / `same-site`, or unsafe methods with a foreign `Origin` (`403`). Top-level page navigations and non-browser clients (no `Origin`, no Fetch Metadata) still pass. Also fixed the `??` fallback so a blank `MISSION_CONTROL_ADMIN_KEY` / `MISSION_CONTROL_SESSION_SECRET` (compose passes `""`) falls back to `VAULT_ADMIN_KEY`.
- **`research.fetch` DNS pinning for HTTPS (`orchestrator/agent_tools.py`):** `_PinnedTransport` / `_PinnedNetworkBackend` dial the validated IP for http *and* https while keeping SNI, certificate checks and the `Host` header on the original hostname; validation fails closed on DNS failure and rejects every non-global address (CGNAT, benchmarking, documentation, IPv4-mapped loopback). 14 tests in `tests/services/test_agent_tools_ssrf_unit.py`.
- **Language maturity badge driven by the generated matrix:** `scripts/generate_language_maturity.py` now also writes `apps/mission-control/app/lib/language-maturity.generated.json` (checked by `--check`); `languageMaturityTier` reads it instead of hard-coded sets, returns `null` for unknown languages and no longer labels regex-backed languages as AST.
- **Sliced codegen (`mission_flow_v2/phases_build.py`):** sliced builds get the AIM summary and Knowledge Lake context like single-shot builds, and header-less output is named by language (`main.go`, `Main.java`, `main.rs`, ...) instead of `inline_source.txt`.
- **CI:** fixed the red `test_sow_document_unit.py` repo-bundle check that followed the `_prepare_specialist_plan` split; `main` CI green again.
- **Verification:** Mission Control `tsc --noEmit` + Vitest (`40/40` files, `246/246` tests); targeted pytest suites green; production `next build` + `next start` and the rebuilt, reinstalled desktop app probed on both the embedded port and `:3100` (foreign Host `421`, cross-site POST `403`, same-origin `200`).
- **Still open:** Live Stack Gate and Weekly Qualification remain red (staging/qualification provider keys); per-launch desktop secret to replace the blanket `OPERATOR_SESSION_BYPASS` not done; uninstaller leaves `.next/server/route-cache` in the install folder.

## Previous session (2026-11-16)

**COMPLETE — 2026-11-16: Full-Stack Code Review, Security Hardening, Bug Remediation & Regression Suite.**
- **API Gateway (`services/api-gateway/api_gateway/main.py`, `routers/{missions,operations}.py`):** Enforced OIDC on `/v1/stream/state`, upgraded `/v1/sows`, `/v1/pm/feature-contract`, and `/v1/operations/alerts/{alert_id}/state` to `_require_mutation_access`, added `_validate_path_identifier`, moved Gemini preview auth to `x-goog-api-key` headers, preserved upstream `4xx` responses, cleaned up failed non-idempotent vaults, hardened idempotency vault preservation and `processing` TTL, and wired internal mTLS context consistently.
- **Shared Runtime, Pod Worker & Protocol Bus (`shared_runtime/atomic_io.py`, `pod_worker/{main,refined_ir,toolchains}.py`, `protocol_bus/mcp_server.py`):** Added cross-process advisory `file_lock`, catalog index locking + git timeout, `toolchains.py` path containment + execution timeout, pod-worker `xautoclaim` pending recovery + production key warnings/guards, and Protocol Bus `_require_mcp_api_key` (`401`/`403`) across `/send`, `/dlq`, and `/lane-stats` + bounded `REPLAY_TTL_SECONDS` + Redis pipelining.
- **Orchestrator (`orchestrator/{sandbox_exec,rqca_agent,sliced_execution,workspace,workspace_indexer,context_pack,runtime,main}.py`, `routes/{missions,operations}.py`, `mission_flow_v2/phases_{build,runtime}.py`):** Enforced `validate_docker_bin`, routed RQCA compose via `run_compose_in_sandbox` (blocking bypass under `SANDBOX_EXECUTOR_URL`) with hardened compose defaults (`65534:65534`, `pids_limit: 64`, `memswap_limit`, internal network), fixed async/await and bundle shape mismatches in `sliced_execution.py` / `phases_build.py` / `phases_runtime.py`, made `create_mission` fail closed (`503`) on vault unavailability, logged unhandled lifecycle task exceptions safely in `runtime.py`, offloaded blocking probes/workspace calls to threads, batched Knowledge Lake indexing syncs, and added `_rmtree_force` + incomplete `.git` checks in `workspace.py`.
- **Mission Control & Electron (`apps/mission-control/`):** Fixed `"x-internal-api-key"` -> `"x-api-key"` auth header mismatch on workspace import/review calls, guarded proxy SSRF/traversal/JSON failures, hardened branch validation & base64 ZIP sync caps, standardized JSON validation (`app/lib/server/request-validation.ts`), moved Gemini preflight key to `x-goog-api-key` header + `0o600` vault file permissions, resolved `Code.exe` directly (`shell: false`) in `open-vscode`, restricted `SHELL_OPEN_ARTIFACT_DIR` IPC containment in `electron/main.ts`, tightened CSP & security headers, lazy-loaded `CommandPalette`, sanitized error boundaries, capped chat attachments & session storage blobs, eliminated unsafe `as unknown as Record<string, unknown>` casts, and upgraded `next` from `16.4.3` to `16.4.6` (`GHSA-mfr8-8qww-v76h`, `npm audit`: `0 vulnerabilities`). Rebuilt modified Docker service images and cleanly uninstalled, rebuilt, and reinstalled `theFactory-MissionControl-Setup-0.1.0.exe`.
- **Verification:** `python -m pytest -q -rs` (`2484` passed, `5` skipped opt-in/Windows-POSIX, `0` failed), Mission Control `npm run lint` + `npx tsc --noEmit` + Vitest (`39/39` files, `227/227` tests), `python -m ruff check`, `python -m bandit -r services shared_runtime scripts -ll -ii -q`, `validate_schemas.py`, `export_openapi.py --check`, `validate_documentation.py`, and `production_review_audit.py` (`23/23`).

## Earlier session (2026-11-15)

**COMPLETE — 2026-11-15: GitHub Dependabot (#260), Bandit (`B310`/`B314`), CodeQL Hardening & Desktop Installer Refresh.**
- **Dependabot & NPM Audit (`apps/mission-control/package.json`, `package-lock.json`):** Bumped `basic-ftp` override to `6.2.4` (`0 vulnerabilities` under `npm audit --audit-level=moderate`).
- **Bandit & CodeQL (`scripts/run_brownfield_benchmark.py`, `baseline_verification.py`, `dependency_provisioner.py`, `aim_generator.py`, `workspace.py`):** Replaced `urllib.request.urlopen` with scheme-validated `httpx.Client` (`B310`), added explicit DTD/XXE rejection in `parse_junit_xml` (`B314`), added `_ALLOWED_PM_BINS` + argument validation + `shell=False` in `_run_no_exec_command`, and added `os.path.abspath`/`os.path.normpath` containment guards across cache, manifest, AIM, and workspace path helpers.
- **Verification & Desktop Packaging:** Passed `ruff check`, `bandit -r services scripts -ll -ii`, `validate_documentation.py`, Mission Control `npm run lint && npm run test`, and rebuilt/reinstalled `theFactory Mission Control`.

**COMPLETE — 2026-11-13: Phase 7 of "Make Brownfield Work Real" (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md` — Sliced execution, PM checkpoints/change orders, `MIGRATION_NOTES.md`, & vaulted PR delivery; Phases 1–7 complete).**
- **Topological Sliced Execution & Recovery (`services/orchestrator/orchestrator/sliced_execution.py`, `mission_flow_v2/{transitions,phases_build,phases_delivery}.py`, `models.py`, `routes/missions.py`):** Added `MISSION_SLICE_STARTED`, `MISSION_SLICE_VERIFIED`, `MISSION_SLICE_REGRESSED`, and `MISSION_SLICE_PAUSED` to `V2_EVENT_TO_PHASE` and `EventType` (with `docs/openapi/orchestrator.v1.json` updated). Added `topological_sort_slices`, `execute_mission_slices` (per-slice context packs, Git commits `mission <id>: slice <id>`, `evaluate_preservation_gate` verification + bounded self-repair, crash-safe `slices_completed` / `mission_charter.checkpoint` persistence via `storage.update_mission_metadata`, and `pause_after_slice` PM checkpoints), `apply_slice_change_order`, and `generate_migration_notes` (`MIGRATION_NOTES.md` written to workspace & ZIP bundles without changing greenfield single-shot execution).
- **Opt-In Vaulted PR Delivery & Mission Control UI (`github_pr_exporter.py`, `apps/mission-control/`, `Makefile`, `.github/workflows/ci.yml`):** Added `export_mission_as_github_pr` reading `github_token` exclusively from `shared_runtime.mission_vault` with `validate_no_plaintext_github_token` / `scrub_github_token_from_metadata` rejecting plaintext tokens in metadata; enforced 80% coverage thresholds on `sliced_execution.py` and `github_pr_exporter.py`; added `app/lib/slice-delivery.ts` + `slice-delivery.test.ts` and Slice Timeline / `MIGRATION_NOTES.md` / GitHub PR display in `DeliveryPanel.tsx` & `detail/page.tsx`; updated cross-cutting docs (`MISSION_FLOW_V2.md`, `ARCHITECTURE.md`, `STORAGE_LAYER.md`, `RUNTIME_QC_AND_TEST_ENVIRONMENTS.md`, `SECURITY_COMPLIANCE_MODULE.md`, `ADR_DESIGN_RECONCILIATION_2026-08-01.md`, `WORK_QUEUE.md`, `AGENTS.md`, `README.md`).
- **Verification:** Full backend pytest + `check_coverage_thresholds.py` (`Line: 87.71%`, `Branch: 75.58%`, `Mixed: 84.58%`, all enforced module floors passing including `sliced_execution.py` `88.73%`, `github_pr_exporter.py` `90.00%`, `workspace.py` `83.87%`), `ruff check`, `generate_language_maturity.py --check`, `validate_documentation.py`, `validate_schemas.py`, `export_openapi.py --check`, `check_env.py`, `production_review_audit.py` (`23/23`), `run_brownfield_benchmark.py --mode offline` (`7/7` corpus valid), Mission Control `npm run lint` + Vitest (`39/39` files, `222/222` tests), and `docs/evidence/phase7_sliced_execution_pr_delivery_2026-11-13.json`.

**COMPLETE — 2026-11-13: Phase 6 of "Make Brownfield Work Real" (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md` — Baseline capture, characterisation tests, preservation gate, & PORT dual-run).**
- **Baseline & Preservation Engine (`services/orchestrator/orchestrator/baseline_verification.py`, `mission_flow_v2/phases_runtime.py`, `Makefile`, `.github/workflows/ci.yml`):** Added `capture_workspace_baseline` (multi-ecosystem JUnit XML/pytest/Go/TAP/Node/PHPUnit/Maven parser + `.thefactory/baseline.json`), `generate_characterisation_tests` (retaining only baseline-passing tests on `thefactory/baseline-tests`), and `evaluate_preservation_gate` (`PRESERVED`, `REGRESSED`, `UNVERIFIABLE` honoring `behaviour_change_allowed`); integrated into `_prepare_runtime_qc` (routing `REGRESSED` into surgical self-repair and blocking `COMPLETE` under `RQCA_ENFORCEMENT_ENABLED`) and added `baseline_verification.py=80` threshold.
- **PORT Dual-Run Equivalence (`equivalence_execution.py`, `mission_flow_v2/phases_delivery.py`):** Added `run_port_dual_equivalence` comparing source and ported target CLI/call outputs side-by-side via `_LANGUAGE_RUNTIMES` + `sandbox_exec.run_in_sandbox`, exposing `pass_ratio` and failing `source_output`/`target_output` diffs.
- **Verification:** `tests/services/test_baseline_equivalence_phase6.py` + equivalence/contract/runtime_qc/v2 suites (`88.12%` combined coverage: `87%` on `baseline_verification.py`, `89%` on `equivalence_execution.py`), `ruff check`, `validate_documentation.py`, `validate_schemas.py`, `export_openapi.py --check`, `production_review_audit.py` (`23/23`), `run_brownfield_benchmark.py --mode offline` (`7/7` corpus valid), and `docs/evidence/phase6_baseline_equivalence_verification_2026-11-13.json`.

**COMPLETE — 2026-11-13: Phase 5 of "Make Brownfield Work Real" (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md` — Repository understanding & sliced SOW).**
- **Workspace Indexer, Symbol/Call Graph & Test Discovery (`workspace.py`, `workspace_indexer.py`, `Makefile`, `.github/workflows/ci.yml`):** Added syntax-unit chunking (Python `ast`, `pod_worker` tree-sitter/structural extractors, sliding-window fallback), SHA-256 chunk deduplication (`0` re-embedded chunks on unchanged re-import), explicit `projection_method`, symbol/import/call graph, and multi-ecosystem test discovery verified across all 7 brownfield benchmark repos; excluded `.thefactory/` from copies, file listings, and `.git/info/exclude`. Added 80% coverage floors for `workspace_indexer.py`, `context_pack.py`, and `language_maturity.py`.
- **Import-Time AIM, Maturity Matrix & Untruncated Slice Context Packs (`aim_generator.py`, `workspace_api.py`, `language_maturity.py`, `scripts/generate_language_maturity.py`, `docs/LANGUAGE_MATURITY.md`, `context_pack.py`, `llm_delegation/*`, `routes/internal.py`, `mission_flow_v2/{base,phases_intake,phases_build}.py`, `schemas/mission_charter.v1*.json`, `apps/mission-control/`):** Generated `aim.json` at workspace import, generated `docs/LANGUAGE_MATURITY.md` from live code tables (`--check`), added additive `slices[]`, `baseline_policy`, `target_versions`, and `recommended_target_language` to contracts/charters and SOW editor, and removed the 12 KB / 80 KB specialist caps so slice files >12 KB reach specialist prompts untruncated alongside 1-hop signatures.
- **Verification:** `tests/services/test_repo_understanding_phase5.py` + aim/llm/fetch/v2 suites (`82.51%` Phase 5 branch/line coverage), `ruff check`, `generate_language_maturity.py --check`, `validate_documentation.py`, `validate_schemas.py`, `export_openapi.py --check`, `check_env.py`, `production_review_audit.py` (`23/23`), `run_brownfield_benchmark.py --mode offline` (`7/7` corpus valid), Mission Control `npm run lint` + Vitest (`38/38` files, `220/220` tests), and `docs/evidence/phase5_repo_understanding_verification_2026-11-13.json`.

**COMPLETE — 2026-11-13: Engineering & Security Review Remediation (`F1`–`F11`).**
- **Export Auth, ECDSA SBOM Signing & Timeout Cleanup (`routes/missions.py`, `deploy_exporter.py`, `requirements.txt`, `shared_runtime/crypto_signing.py`, `sandbox_exec.py`, `sandbox_runner.py`):** Protected `/missions/{mission_id}/export/patch` and `/missions/{mission_id}/export/sbom` with `INTERNAL_AUTH_DEP` (`F1`), replaced HMAC secret fallback with ECDSA P-256 keystore signing (`cryptography==50.0.2`, failing closed on error, `F2`), added a writable tempdir fallback in `_keystore_path()` (`<tempdir>/thefactory-secrets/artifact-signing-key.pem`) when `/app/secrets` is read-only inside hardened containers or on Windows (`6fe77d2`), killed timed-out `sbx-<id>` Docker containers (`F3`), and documented `/internal/sandbox/warm-pool` honestly as a local image-tag cache (`mode="image_tag_cache"`, `F7`).
- **Anthropic `max_tokens=16384`, Gateway RBAC & Knowledge Graph Route (`providers.py`, `generators.py`, `api_gateway/main.py`, `api_gateway/routers/missions.py`):** Promoted default `ANTHROPIC_MODEL` to `claude-opus-5-5` (keeping `claude-ops-5.5` / `claude-opus.5.5` aliases) and passed `max_tokens=16384` for codegen (`F4`); required `mutate` on `/v1/missions` and `/v1/builder/preview`, `admin` on `/v1/maintenance/*`, and disallowed `OIDC_ENFORCE_OPERATOR_ROUTES=false` in production (`F5`); typed `/v1/missions/{id}/knowledge-graph` as `list[dict[str, Any]]` and decoupled live extended data-plane assertions (`F11`).
- **Heartbeat Honesty, Self-Repair Rollback & Hygiene (`heartbeat_service.py`, `routes/operations.py`, `agents/page.tsx`, `rqca_repair.py`, `phases_runtime.py`, `sow_store.py`, `phases_build.py`):** Reported `live_health_probe=False`, `latency_ms=None`, `rss_bytes=None`, and UI label `"Synthesized"` for `synthesized_heartbeat` agents (`F6`); blocked overwriting existing test files during repair and rolled back non-`PASS` repair artifacts (`F8`); repaired active doc mojibake and subjective self-scores (`F9`); moved `test-keys/keys.txt`, cleaned backup test sidecars, and guarded `_sow_root` / `_write_artifact_to_disk` against non-path settings (`F10`).
- **Verification (`6fe77d2`):** Rebuilt Docker images & `theFactory-MissionControl-Setup-0.1.0.exe`, verified full pytest + coverage gates (`Line: 87.90%`, `Branch: 75.97%`, `Mixed: 84.98%`, all 19 module floors), confirmed green GitHub `CI`, `Security Checks`, and `CodeQL`, and verified live smoke mission `mission-5b6e6a8e-7de9-4bc5-874e-cc72bf4720d2` reached `VERIFIED` with `ECDSA-P256-SHA256` SBOM signing and HTTP `401` on unauthenticated direct `:8101` export requests.
- **Completed Phase 1 of "Make Brownfield Work Real" (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md`):**
  - Added 7 MIT-licensed brownfield benchmark projects (`tests/benchmark/brownfield/`), honest scorecard runner (`scripts/run_brownfield_benchmark.py`, `tests/scripts/test_run_brownfield_benchmark.py`), and offline baseline evidence (`docs/evidence/brownfield_benchmark_latest.json` / `.md`: `7/7` valid MIT corpus, `0/7` honest pass offline).
  - Added startup non-generative LLM provider preflight (`run_provider_preflight`, `/health`, `/readyz` + `PROVIDER_PREFLIGHT_REQUIRED` gate), non-skippable live stack gate workflow (`.github/workflows/live-stack-gate.yml`), and `staging-live-gate` dependency in `.github/workflows/release.yml`.
  - Implemented `MISSION_FALLBACK_POLICY` (`resolve_mission_fallback_policy`, `MISSION_GENERATION_DEGRADED`, lifecycle blocking when `policy == "block"`, and honest `delivery_summary.degraded` UI banner) plus Per-Mission Agent Activation Timeline (`record_agent_activation`, `llm_cost_ledger.get_mission_token_usage` `activations`, `AGENT_ACTIVATED`/`AGENT_COMPLETED` events, and Mission Control **Agents** tab in `missions/detail/page.tsx`).
  - Regenerated OpenAPI/TS client (`export_openapi.py`, `npm run gen:api`) and verified all Phase 1 unit suites (`test_run_brownfield_benchmark.py`, `test_phase1_brownfield_gates_unit.py`, `test_regression_contracts.py`, `test_installer_overlay.py`, `test_health.py`, `test_mission_flow_v2.py` — 148/148 passed), Ruff, schema check, doc check, audit `23/23`, `tsc --noEmit`, and Vitest `38/38` files / `217/217` tests.
- **Completed Phase 4 of "Make Brownfield Work Real" (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md`):**
  - Built offline dependency provisioner (`services/orchestrator/orchestrator/dependency_provisioner.py`, `settings.py`, `.env.example`, `deploy/docker-compose.yaml`, `deploy/docker-compose.installer.yaml`) with `ALLOWED_REGISTRIES` egress allow-list, `TIER_3_REGULATED` internal mirror gate, no-exec prefetch builders across 8 ecosystems, and `/livez` + `/internal/provision` FastAPI endpoints writing `provisioning_manifest.v1` into `dep-cache`.
  - Extended `sandbox_exec.py` & `sandbox_runner.py` to mount provisioned caches read-only at `/deps:ro` with offline env vars (`PIP_NO_INDEX=1`, `NPM_CONFIG_OFFLINE=true`, `GOPROXY=off`, etc.) while keeping every `SANDBOX_SECURITY_FLAGS` guard intact; integrated `rqca_agent._unmet_dependencies` + `classify_unmet_dependencies` (`not_in_registry`, `needs_build`, `blocked_by_policy`), `deploy_exporter.generate_cyclonedx_sbom` SHA-256 package hashes, `dependency_absorption.build_dependency_inventory`, and `scripts/run_brownfield_benchmark.py`.
  - Verified `tests/services/test_dependency_provisioner_phase4.py` + sandbox/composition suites (`189 passed`; 89% coverage on `dependency_provisioner.py`, 90% on `sandbox_exec.py`, 100% on `sandbox_runner.py`), offline benchmark (`5/7` executable_with_cache), docs (`RUNTIME_QC_AND_TEST_ENVIRONMENTS.md`, `SECURITY_COMPLIANCE_MODULE.md`), Ruff, schema check, doc check, and production audit (`23/23`), with evidence recorded at `docs/evidence/phase4_dependency_provisioner_verification_2026-11-13.json`.
- **Completed Phase 3 of "Make Brownfield Work Real" (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md`):**
  - Built capability registry (`services/orchestrator/orchestrator/llm_delegation/capabilities.py`), unified `ProviderAdapter` (`adapters.py` with Gemini/Anthropic `thinking`+`signature` replay/OpenAI `/responses` + Chat Completions fallback/Ollama), and preflight capability confirmation (`health.py`).
  - Built role-scoped `ToolRegistry`, MCP client (`agent_tools.py`), and multi-turn `AgentHarness` (`agent_harness.py`) wired optionally via `AGENT_HARNESS_ENABLED_ROLES` (`settings.py`, `.env.example`, `mission_flow_v2/phases_build.py`), routing sandbox tools strictly via `orchestrator/sandbox_exec.py`, enforcing `slice_files` & Decision D1, gating native `code_execution` by data classification, wrapping untrusted content, and exposing `GET /internal/missions/{id}/activations` & `/v1/missions/{id}/activations` (`docs/evidence/phase3_agent_harness_verification_2026-11-13.json`).
  - Regenerated OpenAPI/TS client and verified `tests/services/test_agent_harness_phase3.py` (7/7, 80.95% branch/line coverage across Phase 3 modules), `tsc --noEmit`, Vitest (`38/38` files, `219/219` tests), Ruff, schema check, doc check, and production audit (`23/23`).
- **Completed Phase 2 of "Make Brownfield Work Real" (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md`):**
  - Built Git-backed mission workspace manager (`services/orchestrator/orchestrator/workspace.py`, `workspace_api.py`, `settings.py`, `file_tree.py`) with `create_from_zip`, `create_from_local`, `create_from_git`, `branch`, `read_file`, `list_files`, incremental `write_files`, `diff("baseline")`, full-tree `export_zip_bytes()`, `WORKSPACE_ROOT` compose/Docker config (`git` in `services/orchestrator/Dockerfile`), and hardened containment (`core.hooksPath=/dev/null`, `core.autocrlf=false`, ZIP/worktree symlink & traversal rejection).
  - Wired workspace binding & incremental syncing across orchestrator (`routes/internal.py`, `routes/missions.py`, `phases_intake.py`, `phases_build.py`, `phases_runtime.py`) and API Gateway (`/v1/missions/{id}/workspace/{tree,file,diff}` with edge traversal guard), plus Mission Control (`/api/repo/import`, `/api/repo/review`, `/repo`, `/chat`, `/missions/output` full workspace tree + modified indicators + baseline Diff + Git Patch tab).
  - Regenerated OpenAPI/TS client (`export_openapi.py`, `npm run gen:api`) and verified `tests/services/test_workspace_phase2.py` (5/5 — all 7 benchmark apps imported locally and via ZIP with clean `git status`, 10-file 1-edit full ZIP + clean `git apply`, traversal/symlink/hook security, HTTP routes), Ruff, schema check, doc check, audit `23/23`, `tsc --noEmit`, and Vitest `38/38` files / `219/219` tests.
- **Status (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md`):** **Phases 1–7 COMPLETE (2026-11-13)** — Run `scripts/run_brownfield_benchmark.py --mode live` / `.github/workflows/live-stack-gate.yml` when live staging API credentials are attached and rebuild desktop installers for distribution when ready for release.

**COMPLETE — 2026-11-13: Next-Generation Model Fleet Upgrade (`gemini-4-argon`, `gpt-6.1-terrea`, `claude-opus-5-5`), Desktop App Auto-Refresh, Installer Rebuild & CVE-2026-126360 Fix.**
- **Default Fleet Upgrade Across All 41 Agents & Orchestrator LLM Delegation (`services/orchestrator/orchestrator/agent_integrations.py`, `agent_personas.py`, `aim_generator.py`, `sow_estimator.py`, `sow_store.py`, `llm_delegation/generators*.py`, `providers.py`):** Upgraded default provider/model configuration to **Gemini 4 Argon** (`gemini-4-argon`), **ChatGPT 6.1 Terrea** (`gpt-6.1-terrea`), and **Claude Opus 5.5** (`claude-opus-5-5`, with compatibility aliases `claude-ops-5.5` and `claude-opus.5.5`).
- **Cost Ledger & Pricing Registry (`services/orchestrator/orchestrator/llm_cost_ledger.py`):** Added published ledger rates for `gemini-4-argon`, `gpt-6.1-terrea`, and `claude-opus-5-5` (`claude-ops-5.5` / `claude-opus.5.5` aliases) while preserving backward compatibility for previous model revisions.
- **Gateway Model Validation & Dynamic Pattern Matching (`services/api-gateway/api_gateway/main.py`):** Updated `OPENAI_MODEL`, `ANTHROPIC_MODEL`, and `GEMINI_MODEL` defaults, expanded `ALLOWED_LLM_MODELS`, and upgraded `_GEMINI_3_MODEL_PATTERN` to support `gemini-4-argon` and future 4.x models for thinking config.
- **Mission Control Vault & Settings UI (`apps/mission-control/app/lib/server/vault.ts`, `app/(shell)/settings/page.tsx`, `app/lib/server/vault.preflight.test.ts`):** Updated `VaultModel` union, forward-migrated superseded models on read, added Gemini 4 Argon, ChatGPT 6.1 Terrea, and Claude Opus 5.5 options to Settings UI, and updated preflight live verification.
- **Electron Auto-Refresh & CSP Fix (`apps/mission-control/electron/env-generator.ts`, `electron/main.ts`, `electron/starting.html`, `electron/setup-wizard.html`):** Added `releaseModelDefaults(templatePath)` in `ensureBackendConfigured()` so upgrades refresh `GEMINI_MODEL`, `OPENAI_MODEL`, `ANTHROPIC_MODEL`, and `GEMINI_TIMEOUT_SECONDS` (`180`) in `%APPDATA%\theFactory Mission Control\backend.env` while preserving operator secrets, and fixed `script-src 'self' 'unsafe-inline'` CSP for startup/setup windows (`e9faa4f`, `97b0714`, `c24dc27`).
- **PostgreSQL JSONB NUL-Byte Sanitization (`services/orchestrator/orchestrator/testdata_agent.py`, `storage_missions.py`, `storage_artifacts.py`):** Replaced literal `\x00` bytes in `AGENT-40-TESTDATA` `malformed_adversarial` synthetic inputs and stripped `\u0000` escapes before Postgres JSONB writes to eliminate `UntranslatableCharacter` failures during runtime QC / metadata persistence.
- **OpenTelemetry Security Remediation (`services/api-gateway/requirements.txt`, `services/orchestrator/requirements.txt`):** Bumped `opentelemetry-api`, `opentelemetry-sdk`, and `opentelemetry-exporter-otlp` from `1.45.1` to `1.45.2` (and `opentelemetry-instrumentation-fastapi`/`httpx` to `0.66b2`) to resolve `CVE-2026-126360` (`3733489`).
- **Environment, Packaging & Verification (`.env`, `.env.example`, `deploy/docker-compose.yaml`, `docs/evidence/agent_model_inventory_latest.json`):** Synchronized environment specs, rebuilt `orchestrator` / `api-gateway` images and `theFactory-MissionControl-Setup-0.1.0.exe`, cleanly uninstalled/reinstalled Mission Control, verified healthy stack + live test mission, and confirmed green `CI`, `Security Checks`, and `CodeQL` runs on `main`.

**COMPLETE — 2026-11-06: Phase 8 (8-Phase Master Review & Upgrade Plan) — Polyglot Behavioral Equivalence, `tree-sitter` AST & Signed SBOM/Patch Export.**
- **Polyglot Behavioral & Contract-Oracle Equivalence (`services/orchestrator/orchestrator/contract_oracle.py`, `equivalence_execution.py`):** Expanded `CALL_LANGUAGES` and `SUPPORTED_LANGUAGES` to `{"python", "javascript", "typescript"}`, added `_js_ts_functions` signature extraction and `_build_js_ts_driver` / `_driver_spec_for_language` executing via `sandbox_exec.run_in_sandbox`.
- **`tree-sitter` & Comment-Stripped Structural AST (`services/pod-worker/pod_worker/treesitter_extractor.py`, `language_extractor.py`):** Created `treesitter_extractor.py` (`extract_treesitter_ast`, `extract_treesitter_symbols`, `strip_comments_preserving_lines`) and wired comment-stripped structural scanning into `_TypedLanguageExtractor`.
- **Unified Git Patch & Signed CycloneDX 1.5 SBOM Export (`services/orchestrator/orchestrator/deploy_exporter.py`, `routes/missions.py`, `services/api-gateway/api_gateway/routers/missions.py`, `docs/openapi/*.json`):** Added `generate_unified_patch_bundle` and `generate_cyclonedx_sbom`, exposed `GET /missions/{mission_id}/export/patch` and `GET /missions/{mission_id}/export/sbom` (and `/v1/missions/{mission_id}/export/patch|sbom` on `api-gateway`), and regenerated OpenAPI snapshots.
- **Verification:** `tests/services/test_phase8_deep_tech.py`, `test_contract_oracle_unit.py`, `test_equivalence_execution_unit.py`, `test_language_extractor.py` (`128 passed`), `ruff` clean, `scripts/validate_documentation.py` passed, `scripts/validate_schemas.py` passed, `scripts/export_openapi.py --check` passed.
- **Status:** All **8 phases** of the Master Review & Upgrade Plan are complete, verified, documented, and pushed to `origin/main`.

**COMPLETE — 2026-11-06: Phase 7 (8-Phase Master Review & Upgrade Plan) — Mission Detail Taming, Terminal-State Stream Stop & Navigation Cleanup.**
- **Mission Detail Stream Lifecycle & Prioritized Panels (`apps/mission-control/app/(shell)/missions/detail/page.tsx`, `globals.css`):** Closed SSE `EventSource` and polling intervals automatically when `isTerminalState(mission?.state)` is true, replaced the blocking confirmation modal on `Pause Monitor` with a direct toggle, added `.phase-elapsed-badge` on the active Phase Stepper item, promoted `RuntimeQcPanel`, `EquivalenceReportPanel`, and `SecurityCompliancePanel` to the top of the Artifacts tab, and collapsed unpopulated optional/brownfield panels into `.skipped-stages-drawer`.
- **Navigation Longest-Prefix Matching (`apps/mission-control/app/lib/navigation.ts`, `navigation.test.ts`, `shell-nav.tsx`):** Added `isNavItemActive` so `/missions/history` highlights only `Mission History` while `/missions/detail` and `/missions/output` highlight `Missions`.
- **Verification:** `npm run lint` (`tsc --noEmit`) clean, `navigation.test.ts` (2/2 passed), `scripts/validate_documentation.py` passed.
- **Next Session / Immediate Continuation:** Proceed to **Phase 8: Polyglot Behavioral Equivalence, `tree-sitter` AST & Signed SBOM/Patch Export**.

**COMPLETE — 2026-11-06: Phase 6 (8-Phase Master Review & Upgrade Plan) — Multi-File IDE Workspace & File-Tab Diff Viewer.**
- **Multi-File Bundle Parser & LCS Diff (`apps/mission-control/app/lib/file-tree.ts`, `file-tree.test.ts`):** Implemented `parseMultiFileBundle`, `sanitizeVirtualPath`, and `computeLineDiff` (4/4 Vitest unit tests passing).
- **IDE Output Workspace (`useArtifactData.ts`, `FileTreePane.tsx`, `CodeViewerPane.tsx`, `OutputHeader.tsx`, `output/page.tsx`, `GeneratedOutputPanel.tsx`):** Hydrated full `artifact_text` when omitted from summary list, added multi-file sidebar tree and file-tab navigation, added **Code / Diff vs Source** toggle for brownfield missions, added **Download ZIP** (`?format=zip`), and replaced `window.alert` with `SystemMessage`.
- **Verification:** `npm run lint` (`tsc --noEmit`) clean, `file-tree.test.ts` (4/4 passed), `scripts/validate_documentation.py` passed.
- **Next Session / Immediate Continuation:** Proceed to **Phase 7: Mission Detail Taming, Terminal-State Stream Stop & Navigation Cleanup**.

**COMPLETE — 2026-11-06: Phase 5 (8-Phase Master Review & Upgrade Plan) — Split-Screen PM Studio, Interactive Clarification & Full SOW Editor.**
- **Split-Screen PM Studio (`apps/mission-control/app/(shell)/chat/page.tsx`, `apps/mission-control/app/globals.css`):** Refactored the PM Chat workspace into a responsive 2-column desktop studio (`.chat-studio-grid`) with a sticky right-hand SOW Inspector (`.chat-sow-column`) and wired `featureContract.conversational_reply` into the PM assistant message bubble.
- **Interactive Clarification Cards (`ChatClarificationPanel.tsx`, `chat-helpers.ts`, `chat-types.ts`, `types.ts`):** Added clickable option pills (`clarifying_questions_structured`), per-question custom answer inputs, and **"Submit Answers & Update SOW"** (`buildSelectedClarificationAnswersText`).
- **Full SOW Editor (`ChatSowSection.tsx`) & Security Override (`apps/mission-control/package.json`):** Expanded the SOW Edit Modal to edit `Functional Requirements`, `Acceptance Criteria`, `Deliverables`, `Out of Scope`, and `Assumptions` (updating `rawContract` for `createApprovedSow`), and added `"minimatch": "^11.0.1"` override (`0 vulnerabilities`).
- **Verification:** `npm run lint` (`tsc --noEmit`) clean, Vitest unit suite (`36 test files, 210 passed`), `scripts/validate_documentation.py` passed.
- **Next Session / Immediate Continuation:** Proceed to **Phase 6: Multi-File IDE Workspace & File-Tab Diff Viewer**.

**COMPLETE — 2026-11-06: Phase 4 (8-Phase Master Review & Upgrade Plan) — Surgical File-Level Self-Repair & Multi-Turn Runtime QC.**
- **Surgical File-Level Repair (`services/orchestrator/orchestrator/rqca_repair.py`):** Created `extract_failing_files`, `build_surgical_repair_context` (preserving up to 32,000 chars with failing files prioritized first + `file_tree_manifest`), `merge_repaired_files` (merging partial or full `## FILE` repairs into the original tree without dropping untouched files), and `is_duplicate_error_signature`.
- **Multi-Turn Runtime QC (`services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py`, `llm_delegation/prompts.py`):** Upgraded `_prepare_runtime_qc` to run bounded multi-turn self-repair (`runtime_qc_max_repair_attempts`, default 2) with duplicate error signature circuit breaking.
- **Verification:** `tests/services/test_rqca_repair_unit.py` + `tests/services/test_runtime_qc_unit.py` (91/91 passed), `scripts/validate_documentation.py` passed, `ruff` clean.
- **Next Session / Immediate Continuation:** Proceed to **Phase 5: Split-Screen PM Studio, Interactive Clarification & Full SOW Editor**.

**COMPLETE — 2026-11-06: Phase 3 (8-Phase Master Review & Upgrade Plan) — Fast-Path Agent Routing & Verification/Support Ring Upgrades.**
- **Fast-Path Single-Language SOW Routing (`services/orchestrator/orchestrator/llm_delegation/generators.py`, `mission_flow_v2/phases_build.py`):** Added `_can_use_sow_fast_path` to short-circuit `generate_pod_manager_delegation` (`source="sow_locked"`, `llm_route="fast_path_sow"`) when an approved SOW locks a single known target language on `BUILD_NEW`.
- **Contract-Driven `AGENT-40-TESTDATA` (`services/orchestrator/orchestrator/testdata_agent.py`):** Implemented `_synthesize_contract_inputs` generating 4 structured test categories (`nominal`, `boundary`, `empty_null`, `malformed_adversarial`) with extracted CLI flags and numeric bounds.
- **Adversarial `AGENT-10-TESTER` & Pod Audit (`services/orchestrator/orchestrator/llm_delegation/generators_artifacts.py`, `services/orchestrator/orchestrator/security_compliance.py`):** Preserved code formatting in Tester and Pod Audit prompts (`_clean_code`), injected full SOW `functional_requirements` and `acceptance_criteria`, added `_has_meaningful_assertions` vacuous-test detection, and added `_check_deliverable_completeness` + dangerous sink checks (`shell=True`, `pickle.loads`, `yaml.load`) in `security_compliance.py`.
- **Verification:** `tests/services/test_llm_delegation_unit.py` + `tests/services/test_runtime_qc_unit.py` (192/192 passed), `scripts/validate_documentation.py` passed, `ruff` clean.
- **Next Session / Immediate Continuation:** Proceed to **Phase 4: Surgical File-Level Self-Repair & Multi-Turn Runtime QC**.

**COMPLETE — 2026-11-06: Phase 2 (8-Phase Master Review & Upgrade Plan) — Conversational PM Agent (`AGENT-01-PM`) & Loss-Free SOW-to-Codegen Pipeline.**
- **Conversational PM Agent (`services/orchestrator/orchestrator/llm_delegation/prompts.py`, `normalizers.py`, `text.py`, `generators.py`):** Added `conversational_reply` and `clarifying_questions_structured` (`{id, question, recommended_default, options, impact}`) to `feature_contract.v1`. Raised per-attachment context slice from 2,000 to 12,000 chars, expanded normalizer item caps, and restricted `_apply_pm_product_clarification_policy` regex injection to Turn-1 discovery.
- **Loss-Free SOW-to-Codegen Pipeline (`normalizers.py`, `prompts.py`, `phases_build.py`, `phases_runtime.py`):** Carried `functional_requirements`, `non_functional_requirements`, `deliverables`, `out_of_scope`, and untruncated `acceptance_criteria` through `_normalize_mission_contract` and injected `feature_contract` + `specialist_plan` into `_build_codegen_prompt`.
- **Verification:** `tests/services/test_llm_delegation_unit.py` (102/102 passed), `scripts/validate_documentation.py` passed, `ruff` clean.
- **Next Session / Immediate Continuation:** Proceed to **Phase 3: Fast-Path Agent Routing & Verification/Support Ring Upgrades**.

**COMPLETE — 2026-11-06: Phase 1 (8-Phase Master Review & Upgrade Plan) — Out-of-Band Vault Transit & Gateway Proxy/Artifact Route Repair.**
- **Out-of-Band Vault Transit (`shared_runtime/mission_vault.py`, `services/orchestrator/orchestrator/mission_vault.py`, `services/api-gateway/api_gateway/main.py`, `services/orchestrator/orchestrator/routes/missions.py`, `services/orchestrator/orchestrator/runtime.py`):** Eliminated plaintext provider key transit across Redis idempotency records, `INTAKE_STREAM`, and `intake_dlq_stream`, and fixed the silent vault drop when `POST /missions` creates the Postgres row before `consume_intake_stream` processes the stream event.
- **Gateway Evidence Proxy & Multi-Format Artifact Download (`services/api-gateway/api_gateway/routers/missions.py`, `services/orchestrator/orchestrator/routes/missions.py`, `services/orchestrator/orchestrator/routes/internal.py`):** Connected all 8 gateway mission-evidence routes to `/internal/missions/{mission_id}/...` and implemented `GET /missions/{mission_id}/artifact` supporting `format=json|raw|zip` (unpacking `## FILE` bundles into downloadable `.zip` archives with `manifest.json`).
- **Verification:** `tests/services/test_mission_vault.py` (11/11 passed), `docs/openapi/orchestrator.v1.json` updated and verified via `scripts/export_openapi.py --check`, `ruff` clean.
- **Next Session / Immediate Continuation:** Proceed to **Phase 2: Conversational PM Agent (`AGENT-01-PM`) & Loss-Free SOW-to-Codegen Pipeline**.

## Previous session (2026-10-29)

**COMPLETE — 2026-10-29: Enterprise Hardening & Architecture Alignment — Completed across all 7 technical domains.**
- **Phase 7:** Added local image-tag cache tracking (`mode="image_tag_cache"`), latency profiling (`duration_ms`), and `GET /internal/sandbox/warm-pool` endpoint in `sandbox_runner.py` and `sandbox_exec.py` (ephemeral `docker run --rm` per execution).
- **Phase 6:** Shipped `scripts/manage_topology.py` for automated one-command scaling between condensed and 41-container dedicated topologies; added Deployment Topology Mode selector in Mission Control UI (`settings/page.tsx`).
- **Phase 5:** Added strict OIDC claim validation (`sub`, `iss`, `aud`, `tenant_id`, `roles`) in `services/api-gateway/api_gateway/middleware.py`, inter-service mTLS mesh, and `.env.enterprise.example`.
- **Phase 4:** Added local image pre-cache detection in `factory-stack.ts` and `main.ts`, real-time throughput metrics (MB/s) in `starting.html`, and `scripts/preload_desktop_images.py`.
- **Phase 3:** Implemented dynamic live health probes, cross-platform RSS memory probes, and live latency metrics across all 41 registered agents in `heartbeat_service.py` and `/operations/agents`.
- **Phase 2:** W3C OpenTelemetry distributed tracing context (`traceparent`, `tracestate`) across all Redis protocol streams and microservices.
- **Phase 1:** Reciprocal Rank Fusion (RRF) hybrid search in `knowledge_lake.py` combining dense Qdrant vector search and sparse PostgreSQL keyword search with symbol boosts.

**PREVIOUS — 2026-10-29: Phase 2: W3C Distributed Tracing across Redis Protocol Envelopes.**
- **Canonical Envelope Tracing (`schemas/event.envelope.schema.json`):** Extended JSON Schema and Pydantic envelope models (`EventEnvelope`, `MessageEnvelope`, `SendMessageRequest`) with W3C `traceparent` and `tracestate` properties.
- **Shared Propagation Engine (`thefactory_common/tracing.py`):** Implemented `inject_w3c_trace_context`, `extract_w3c_trace_context`, `inject_envelope_trace_context`, and `extract_envelope_trace_context` to propagate OpenTelemetry trace carriers across asynchronous Redis streams.
- **Microservice Integration:** Wired W3C trace injection and propagation across `api-gateway` intake publishing (`_build_envelope`), `orchestrator` state lifecycle transitions (`build_state_envelope`, `parse_intake_envelope`), and `protocol-bus-mcp` HTTP endpoint (`/send`).
- **Distributed Trace Unit Suite:** Created `tests/services/test_distributed_tracing.py` (12 tests passing in 1.04s) verifying remote parent span continuation, carrier propagation, and schema validation with 83.9% combined coverage.

**COMPLETE — 2026-10-29: Phase 1: Reciprocal Rank Fusion (RRF) Hybrid Search.**
- **Reciprocal Rank Fusion Hybrid Search (`knowledge_lake.py`):** Implemented `reciprocal_rank_fusion` and `search_hybrid`, uniting dense vector similarity (Qdrant) and sparse lexical token matching (PostgreSQL) using $RRF(d) = \sum \frac{1}{k + r_i(d)}$.
- **Exact Symbol Retrieval Boost:** Enhanced keyword search with exact symbol matching bonus for specialized standards and code identifiers (e.g. `MISRA-C:Rule-10.1`).
- **Prompt Injection Context Enrichment (`phases_build.py`):** Extended `get_language_context` with optional `query` parameter to inject targeted hybrid snippets alongside bootstrap documentation into specialist codegen prompts.
- **Unit & Coverage Gates:** Expanded `test_knowledge_lake_unit.py` from 37 to 49 passing tests; verified 87.2% standalone coverage and 92.4% module coverage (well above 80% line / 70% branch gates).

## Previous session (2026-10-29)

**COMPLETE — 2026-10-29: 20-Language Functional Verification, Full 41-Agent Operational Lifecycle, and Zero-Hang Windows Installer Hardening.**
- **20 Language Functional Verification (20/20 PASS):** Created automated regression test `tests/services/test_20_languages_functional.py` and runner `scripts/test_20_languages_verification.py`. Verified syntax extraction, pod routing, specialist instance resolution, toolchain preflight, and agent reports across all 20 supported languages. Evidence saved to `docs/evidence/language_verification_20_languages.json`.
- **TypeScript Toolchain Decoupling:** Fixed `pod_worker/toolchains.py` syntax check for TypeScript by isolating `tsc` execution from `node --check`.
- **Full 41-Agent Operational Lifecycle (41/41 PASS):** Verified all 41 agents in `AGENT_REGISTRY` across Executive (`AGENT-02-CEO`), Interface (`AGENT-01-PM`), Pod Managers (Pods A-D), Pod Audit/QC (Pods A-D), Support Ring (12 agents), and Specialists (19 classes). Automated via `tests/services/test_all_41_agents_functional.py` (`41 passed in 0.16s`) and evidence saved to `docs/evidence/agent_validation_all_41_agents.json`.
- **Zero-Hang Windows Desktop App Installer:** Refactored `apps/mission-control/build/installer.nsh` to replace external process execution with instant pure-native NSIS `FileExists` instructions; added silent install/uninstall abort logic (`${If} ${Silent} Abort ${EndIf}`) and dual desktop shortcut creation (`customInstall`); verified setup binary placed directly in repository root (`theFactory-MissionControl-Setup-0.1.0.exe`).

## Previous session (2026-10-28)

**COMPLETE — 2026-10-28: Live Synthesis Timeout Governance & Real-Time Telemetry Dashboard.**
- **Live LLM End-to-End Verification:** Verified live `gemini-3.8-flash` codegen producing 48,761 characters of modular Python RPG battle engine.
- **Timeout Expansion (180s):** Fixed premature 60s HTTP client abort during large game/application codegen. Configured 180s timeouts across `.env.example`, `deploy/docker-compose.yaml`, and `llm_delegation/config.py`; 120s timeout on gateway and UI PM feature-contract routes.
- **Operations Summary on Dashboard:** Upgraded `apps/mission-control/app/(shell)/dashboard/page.tsx` to read `getOperationsSummary()`, accurately displaying true total mission count (109+) and breakdowns with 5s polling and manual refresh.
- **Electron Desktop App Installer:** Successfully rebuilt standalone Next.js server and Electron app, packaged `theFactory-MissionControl-Setup-0.1.0.exe`, uninstalled previous build, reinstalled, and confirmed active on port 59925.

## Previous session (2026-10-27)

**COMPLETE — 2026-10-27: Enterprise Upgrade Plan (All 5 Phases Finished & Verified).**
All 5 phases of [`docs/TEN_OUT_OF_TEN_ENTERPRISE_PLAN.md`](TEN_OUT_OF_TEN_ENTERPRISE_PLAN.md) were executed, verified, and committed:
- **Phase 1: Security & Sandbox Hardening:** Untrusted code execution in `sandbox_exec.py` hardened with `--user=65534:65534`, `--pids-limit=256`, and strict ulimits; `tecnativa/docker-socket-proxy` protects Docker daemon from `sandbox-runner`; `sandbox_runner.py` disallows blank/default keys; Trivy container scans in CI upgraded to blocking (`exit-code: 1`).
- **Phase 2: Monolith Decomposition:** Decomposed 3,000-line `api-gateway/main.py` into modular APIRouters (`system.py`, `operations.py`, `missions.py`); extracted `pod_worker/routes.py` from `pod_worker/main.py`.
- **Phase 3: Taxonomy Centralization & Strict Typing:** Created `shared_runtime/thefactory_common/taxonomy.py` defining canonical `SupportedLanguage` and `ParadigmPod` enums; integrated into `mission_flow.py` and `is_agent.py`; enforced `mypy` strict checks in `pyproject.toml`.
- **Phase 4: Frontend State Architecture:** Decomposed monolithic 1,752-line Mission Control `chat/page.tsx` into modular components (`ChatConversationList`, `ChatInputArea`, `ChatClarificationPanel`, `ChatSowSection`, `ChatSidebar`) and shared domain helpers (`chat-helpers.ts`, `chat-types.ts`); verified 203 passing Vitest tests.
- **Phase 5: Local LLM Support, Repo Hygiene & Documentation Consolidation:** Added `OllamaProvider` (supporting local HTTP endpoint e.g. `http://localhost:11434` and vLLM `/v1/chat/completions`); eliminated silent fallbacks with explicit fail-closed `ValueError` rejection on unrecognized LLM providers; added root-pollution session guard in `conftest.py`; moved dated sprint plans to `docs/archive/plans/`; deduplicated `AGENTS.md`; condensed `README.md` to 156 lines with a crisp 3-step quickstart; updated `CHANGELOG.md`.

## Previous session (2026-10-26)

**NEW — 2026-10-26: Open-source transition to full MIT License.**
- Repository transitioned to 100% permissive open source under the MIT License across root `LICENSE`, `pyproject.toml`, `apps/mission-control/package.json`, `docs/LICENSE_STRATEGY.md`, `CLA.md`, `CONTRIBUTING.md`, documentation, and `README.md`.

**NEW — 2026-10-26: 100% completion execution plan (Phases 1–6) complete.**
- Implemented and verified all 6 phases of `docs/COMPLETION_PLAN_2026-10-26.md`:
  - Phase 1: 20-language Knowledge Lake parity (`is_agent.py`, `knowledge_lake.py`).
  - Phase 2: Refined-IR structural signature, purity, side effects, and op stream enrichment across 20 extractors (`pod_worker`).
  - Phase 3: AI agent hierarchy completion and bounded Runtime QC specialist self-repair (`agent_base.py`, `prompts.py`, `phases_runtime.py`).
  - Phase 4: Atomic preservation of `delta_audit_gate` in PostgreSQL (`UPDATE_MISSION_METADATA_SQL`), migration `V011_database_performance_indexes.sql`, and database diagnostics in `storage_core.py` and `routes/operations.py`.
  - Phase 5: Mission Control UX/UI enhancements for PostgreSQL schema diagnostics, audit retention pruning, Refined-IR logic node cards, and Runtime QC self-repair / Delta gate badge.
  - Phase 6: Release verification across all gates, doc validation, and test coverage thresholds.

---

## Earlier session (2026-10-26)

**PREVIOUS — 2026-10-26: full-repository audit & remediation pass + desktop app rebuild/reinstall.**
- Fixed prod/staging compose overlays (`MISSION_FLOW_V2_ENABLED: "true"`, `LANGGRAPH_ENABLED: "false"`), dedicated pod manager language lists (`go`, `haskell`, `ocaml`), full-dedicated `PYTHON_AST_EXTRACTOR_ENABLED`, and `.env.example` `mathematica` coverage.
- Fixed `electron:dev` preload bundling (`build-electron.mjs --electron-only`) and `.github/workflows/release.yml` job ordering (`needs: [staging-validation, publish-images]`).
- Fixed all 22 `scripts/validate_documentation.py` errors, wired `validate_documentation.py` and `shared_runtime` linting into CI, added 80% per-module coverage floors for `contract_oracle.py`, `equivalence_execution.py`, and `storage_projects.py`, and regenerated `docs/evidence/agent_model_inventory_latest.json` on `gemini-3.8-flash`.

---

## Previous session (2026-09-27)

**NEW — 2026-09-27: enterprise-hardening pass — merged to `main` via [PR #538](https://github.com/kherrera6219/theFactory/pull/538).**
Operator decisions this session: fix every finding from the 2026-09-27 status
review, **take WQ7 Option 2**, aim everything else at enterprise grade, and do
the **Electron build-out** (done — see below).

| Area | What changed | Evidence |
|---|---|---|
| Security | Next 16.2.11 carried two unauthenticated RCEs (CVE-2026-75604). Now next 16.3.4 / React 19.3.0, sharp 0.35.4, pypdf 6.16.2, and five `overrides` pins that had themselves gone vulnerable. `npm audit`: **0** (prod and dev) | Security Checks had been red on every Dependabot PR because `main` itself failed |
| Generated tests | PR #511 merged: tests were stored with every newline turned into a space, so none could import | — |
| Object store | **MinIO replaced by SeaweedFS 4.47** (digest-pinned, Apache-2.0). Docker Hub `minio/minio` no longer exists (Weekly Qualification red since 2026-09-14), the repo is archived, and its 2026 HIGH CVEs (unauthenticated object write) are fixed only in commercial releases. Same S3 API/port/buckets; service `object-store`, legacy `minio` alias | 11/11 Object Lock conformance incl. refused delete + refused retention shortening, surviving restart. `docs/OBJECT_STORE_MIGRATION.md` |
| WQ7 | **BUILD_NEW behavioural equivalence from the contract.** Oracle sees interface only, never the implementation; every vector falsifiable; no fallback. `MISSION_EQUIVALENCE_CONTRACT_ORACLE_ENABLED=true` (advisory), `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED=false` until WQ13 | ADR amendment 2026-09-27. Real sandbox: correct adder 2/2 pass, off-by-one 2/2 fail, Go stdin counter 2/2 |
| Runtime QC honesty | A missing image (exit 125) or unreachable runner (exit -1) was recorded as the **artifact failing**. Now `infrastructure_error`, decided before the artifact runs, reported `DRY_RUN` | Real daemon: artifact exiting 125 itself stays an ordinary exit |
| Offline tests (UPDATE-4) | Test-only deps no longer block running the program; Julia/Haskell/Ruby/R stdlib tables fixed (3 of 9 dry runs were the detector); **vendored runners** for Java, Kotlin, Scala, PHP, R, JS/TS; Kotlin runtime moved off EOL zenika image to Kotlin 2.4.20 | `scripts/verify_sandbox_images.py` + new CI job `sandbox-images`: each runner passes correct / fails broken |
| WQ12 | **C# runs live** (.NET 10 LTS, packages restored at build time). Every routed language now executes | Program printed 42; xUnit pass/fail split |

**Still owed (in order):**

1. ~~**Local stack redeploy + object-store data migration.**~~ **DONE 2026-09-27.** 99 objects copied from MinIO (`mission-audit-artifacts-locked` 96, rollback bucket 3), each verified by read-back; per-object lock state compared with **0 mismatches** (25 legal holds, 93 COMPLIANCE retentions, 3 pre-2026-08-05 unlocked restores stay unlocked). `.env` now `OBJECT_STORAGE_ENDPOINT=http://object-store:9000`, `OBJECT_STORE_HOST_PORT=9002` (9000 belongs to another project's MinIO); pre-migration copy at `.env.backup-premigration-20260927` (gitignored). Full-dedicated stack rebuilt from `main`: 62 containers up, `/readyz` ready with `object_storage_object_lock_ready: true`; live 11/11 Object Lock probe in bucket `zz-conformance-probe-20260927`. Old container removed; **volume `deploy_minio-data` kept** until its retention dates pass (latest 2026-11-03+).
2. **Stuck missions** (`docs/STUCK_MISSIONS_PLAN_2026-08-27.md`): after redeploy,
   let recovery re-drive once, re-run the 20-language coverage batch, then fail
   out Group A (`mission-769bf926`, `mission-db901d98`).
3. **Canary credential (operator action):** add a `QUALIFICATION_GEMINI_API_KEY`
   repository secret so Weekly Qualification's `full` mode proves generation.
4. ~~**Electron build-out** (WQ #9)~~ — **DONE 2026-09-27** (#541 build-out, #542 installed-app
   fixes + Gemini 3.8). Next for it: first `v*` release + public GHCR packages.
5. WQ13: measure behavioural equivalence across ≥20 missions before enabling
   `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED`.
6. Open Dependabot majors held for browser verification: electron 44, vitest 5.

**Electron installer build-out (WQ #9) — 2026-09-27, on branch
`claude/electron-installer`.** Decisions E1–E5 (tray-on-close,
check-and-guide Docker, opt-in autostart, public GHCR images, keep-data
uninstall) and the full design are in `docs/ELECTRON_INSTALLER.md`. Built and
verified: custom NSIS pages (prerequisites, finish with autostart, keep/remove
data), startup progress window, tray lifecycle, headless uninstall helper,
per-release image publishing incl. sandbox images, `thefactory-app` compose
project isolation. Silent install → helper → silent uninstall proven on this
machine. **Installed-app validation 2026-09-27 found and fixed six defects**
(launch crash from a cwd inside app.asar, sandboxed preloads that could not
load so no window controls, titlebar overlap, embedded server without keys,
24-byte vault keys, userData folder name) — table in
`docs/ELECTRON_INSTALLER.md`. Reinstalled from the desktop icon: window
controls work, live data shows. **Gemini upgraded to `gemini-3.8-flash`**
(code, compose, vault migration of 3.5/3.6/3.7 pins, cost ledger at
$0.75/$3.75 per 1M through 2026-12-31); dev stack redeployed on 3.8.
**Open:** first `v*` release + making GHCR packages public (owner) +
optional code signing.

---

## If you are picking this up cold — start here

**Read these three, in this order, before touching anything:**

1. `docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md` — **the governing document.**
   One Implemented / Superseded / Deferred verdict per design area. It outranks
   the numbered design corpus. Its "Corrections to the audit and plan" section
   records where the plan's own premises failed validation against live code.
2. `docs/UPGRADE_RECONCILIATION_PLAN_2026-08-01.md` — **§0 "Cold start"**, then §1
   (Decisions taken), §11 (Explicit non-goals), §5 (**Phase 2** — the current
   task; Phase 1 in §4 is complete).
3. `docs/DESIGN_VS_BUILD_AUDIT_2026-08-01.md` — §1–§2 for the gap, §4 for the
   divergences with file/line evidence.

`docs/DESIGN_TRACEABILITY.md` answers "design document N — where is it
implemented?" without re-reading the corpus.

Then `docs/CURRENT_TODO.md` → "Active Work Queue", `docs/WORK_QUEUE.md`
for the ordered next items, and
`docs/PM_SOW_FACTORY_PLAN_2026-08-17.md` for the **current initiative**
(PM SOW + factory cost estimate + import-through-chat). P0–P4 are on
`main` (PRs #462 / #463 plus the live-proof follow-up). Full-dedicated
stack rebuilt 2026-08-17 with `sandbox-runner` healthy.

**Live proof recorded** in
`docs/evidence/end_state_live_proof_20260817.json`:

- PORT + accepted SOW: `mission-dc0c8c4e` COMPLETE, files `go.mod` /
  `main.go`.
- Failing QC: `mission-8db1af71` VERIFIED, `MISSION_RUNTIME_QC_BLOCKED`,
  not COMPLETE. Required a fix: RQCA docker probe now uses
  `SANDBOX_EXECUTOR_URL` instead of local `docker info`.

The plan runs **Phases 1–7**. Work item IDs are `UPG-<phase><item>` — `UPG-1x`
is Phase 1, `UPG-2x` is Phase 2, and so on. Phase 6 uses the `EDCP-*` IDs from
`docs/EDCP_PHASE_PLAN.md` instead.

**UPG-20 / S1-01 is closed (2026-08-12).** Phase 6 is implemented but off
(`EVENT_DRIVEN_CONTROL_PLANE_ENABLED=false` default). Live-bus proven
2026-08-17: `mission-56bfd2dc` consumed `delta_audit_gate` with
`correlation_id` `delta-mission-56bfd2dc-…-podA`.

### What happened on 2026-08-17 (most recent) — SOW factory on `main`

The operator chose the end state: a 41-role factory whose **face** is the PM
agent. Users create new software **or** import existing software for rework /
port / update through that PM, see a real SOW (scope, out of scope,
deliverables, acceptance, **factory cost range + cap**) before they approve,
then get tested/QC'd work saved locally.

Plan: `docs/PM_SOW_FACTORY_PLAN_2026-08-17.md`. P0–P4 are on `main`. Chat
is the front door for new **and** import (ZIP attach + repo page **Draft
SOW with PM**). Delivery writes a file tree when codegen/SOW promises one.
CostPanel shows quoted vs actual vs cap. Continue-with-PM is a change
order. Condensed compose mounts `docker.sock` on `sandbox-runner` only;
the orchestrator POSTs to `SANDBOX_EXECUTOR_URL`. Full-dedicated stack
rebuilt again 2026-08-17 after the 80% critical-file floors: `sandbox-runner`
and the rest of the dedicated topology came up healthy. Coverage floors from [PR
#463](https://github.com/kherrera6219/theFactory/pull/463) are on `main`.
Every critical file is floored at **at least 80%** (`98c165d`).

**Dependabot highs closed (2026-08-18):** `js-yaml` 4.3.1 override;
`extract-zip` removed by `@puppeteer/browsers` 3.2.1 override. Production
ZIP import uses `yauzl`, not extract-zip.
Live PORT-through-SOW and failing-QC-blocks-COMPLETE are recorded in
`docs/evidence/end_state_live_proof_20260817.json`.

Honesty pass (2026-08-18): Tester `source=fallback` tests are ADVISORY,
not PASS. `PORT_TWO_PHASE_ENABLED` defaults true in Python and compose.
Knowledge Lake is a 4-language bootstrap seed. ADR row 17 graph is
Implemented.

Coverage standard (2026-08-17): keep the 80% mixed floor; **also fail
line <80% or branch <70%**. Privilege/money/PORT files have their own
floors (`sandbox_exec`/`sandbox_runner` 90%, `sow_store` 90%,
`port_coordinator`/`toolchains`/`sow_estimator`/`file_tree`/`rqca_agent` 80%).
Every critical file is floored at **at least 80%**. Mission Control
measures `app/lib/**` via `npm run test:coverage`. A red suite does not
count as an 80% pass. `test_line_floor_fails_when_mixed_still_passes`
and `test_makefile_and_ci_keep_line_threshold_80` lock the line floor.

### What happened on 2026-08-16/17 — honesty / Gemini / tests-as-QC

Honesty gates, Gemini 3.7 Flash, BUILD_NEW role honesty, and tests-as-QC
landed on `main` via [PR #460](https://github.com/kherrera6219/theFactory/pull/460)
(`0b6ee4c`). Full-dedicated stack rebuilt after the merge-prep commit
`06bb923`.

- **`started_only` is never a PASS.** Syntax-only compile success is
  `DRY_RUN` / `ADVISORY`. Agent-off + enforcement is not-ready.
- **Generated tests are the QC command.** Tester output is written before
  the testdata manifest. `_select_sandbox_command` prefers the language
  test runner over a default `run_command`. Python uses stdlib `unittest`
  (`python:3.11-slim` has no pytest). Interactive/gui/server artifacts run
  those tests when present.
- **Classifiers tightened.** `while True` is not interactive by itself;
  bare `.listen(` is not a server. Cached `started_only` PASS reports are
  re-assessed.
- **All agents route to Gemini 3.7 Flash** (`gemini-3.7-flash`).
- **`AUTH_MODE` fail-fast** in every environment; `check_env.py` watches
  `AUTH_MODE` (not `GATEWAY_AUTH_MODE`) and rejects empty
  `SANDBOX_WORKSPACE_HOST_ROOT=`.
- **Electron** uses the Next.js `/api/gateway` session proxy.

Compose default is `RQCA_ENFORCEMENT_ENABLED=true`. A local `.env` may still
set `false` — that is an operator override, not the shipped default. FAIL
blocks only when the running container has the flag on.

Live proof from this pass: Snake `mission-911a6b3f` (COMPLETE, then used as
the honesty postmortem). Earlier: Go S1-01 `mission-f8a5accf`, chat PyQt6
`mission-e42fd7e2`.

### What happened on 2026-08-12

Read `docs/WORK_QUEUE.md` first -- it is the single ordered queue,
merged from this file's Next Actions, `PRODUCTION_COMPLETION_PLAN.md` and
`docs/CURRENT_TODO.md`.

**`RQCA_ENFORCEMENT_ENABLED` (historical note, 2026-08-12):** left off until
invocation derivation and unmet-dep honesty landed. Those blockers are
closed as of 2026-08-17. The product default is now `true`.

**Two gates were opened, each of which had made a whole subsystem unreachable.**

**Intake -- fixed, verified live.** 100% of missions used to stop for an
operator. Across 12 consecutive real missions the ambiguity score was 0.95-1.0
against a 0.7 gate, including prompts specifying sort order, separator, exit code
and error behaviour. The threshold was never the problem: `normalizers.py`
overwrites the LLM's score with `_pm_ambiguity_score`, which sums signals a
*thorough* PM emits on any prompt -- 0.55 for its own `needs_clarification` flag,
0.15 per question, 0.10 per risk note -- so it measures how much the PM said, not
how unclear the request was, and it is circular, since that flag alone supplies
0.55 of the 0.7.

The fix does not touch the score. The PM prompt already requires "a recommended
default in each question" and already defines the escape: with
`user_intent="finalize_plan"` it must return `intake_status: ready` and list every
assumption. That is what an operator triggers by answering "proceed with the
defaults", so intake now takes the same path instead of inventing a second one.
The questions stay recorded under `metadata.pm_auto_accepted_defaults`.
`PM_AUTO_ACCEPT_DEFAULTS_ENABLED` defaults to **true** -- against the usual
convention -- because off is not the safe value here, it is the broken one.
Verified: `mission-24fe7ed8` ran `QUEUED -> PM_INTAKE -> FETCH -> ...` with no
CLARIFYING stop. **Missions run unattended.**

**Runtime QC -- reachable, not yet trustworthy.** `phases_runtime` used to skip
on `TESTDATA_AGENT_ENABLED` *before* consulting `RQCA_AGENT_ENABLED`, so no
mission ever reached the sandbox and the 19-language matrix described a component
the pipeline never called. The gate now skips only when there is neither a
manifest generator nor a known runtime. The first two live runs then produced a
wrong verdict each, for opposite reasons:

1. **A vacuous PASS, fixed in `e5c2316`.** `PASS / docker_live` with stdout
   containing the Go source -- the command was `cat /workspace/main.go`.
   `testdata_agent` carried a *second* language table whose fallback was `cat`,
   and because it writes both image and command into the manifest, RQCA's
   `setdefault` never fired and the verified `_LANGUAGE_RUNTIMES` table was
   bypassed. Now one table, with a guard test that fails if they split again.
2. **A false FAIL, now fixed and verified.** With the real command the program
   compiled and ran, then exited 1 with `"Error: missing file path argument"` --
   correct behaviour for a tool the harness invoked with no arguments and no
   input file. Two fields already held what was needed and neither was consumed:
   `generated_output.usage_example` (`"go run main.go input.txt"`, which the
   codegen prompt has always requested) and the manifest's decorative
   `synthetic_inputs`. Arguments are now derived from the example and any file
   operand is materialised into the workspace. Verified on `mission-03f88983`:
   `invocation_args ['input.txt']`, scope `executed`, `PASS`, stdout `"test 1"` --
   the counter actually counted. Enabling the TESTDATA agent would NOT have
   fixed this; it is a stub that emits the same argument-free command.

Worth internalising: opening the gate produced a false PASS, fixing that produced
a false FAIL, and only the second run executed anything real. The false PASS was
the more dangerous -- it would have been captured as evidence.

**Everything else that changed**

- **Security Checks was failing on `main`**, which is why all 18 open Dependabot
  PRs showed three failing checks -- they inherited a broken workflow rather than
  being broken. Two root causes: `nanoid 3.3.16` (one bump cleared both the Node
  Audit and Trivy jobs -- they reported the same package), and two Bandit
  findings introduced the previous day. B608 was removed rather than suppressed
  by writing the two pod-assignment statements out as complete literals instead
  of interpolating a predicate; B108 (`SANDBOX_BUILD_DIR = "/tmp"`) is suppressed
  with reasoning, since it names a tmpfs inside a throwaway container, not a host
  temp path.
- **`DOC-006` was failing** because it asserted the literal string
  `"Last validated: 2026-06-26"` in `AGENTS.md`. Revalidating that file broke the
  check, and the only way to pass was to backdate the timestamp -- inverting the
  purpose of a staleness check. Now parsed against a floor. The audit was 22/23,
  not the 23/23 several documents cite as a release gate.
- **14 Dependabot PRs applied as one verified batch** rather than 14 CI cycles:
  fastapi 0.140->0.141, uvicorn 0.51->0.52.1 across seven services, redis, boto3,
  and three SHA-pinned action bumps taken from the PR diffs so the pin and its
  version comment cannot disagree. Dependabot auto-closed all 14. The four left
  open -- electron 43 (a major), next-ecosystem, vitest, playwright -- are held
  deliberately: CI cannot catch what they would break, they need the app
  exercised in a browser.
- **The live suites could pass having verified nothing.** Root cause was not the
  timeout it looked like: `localhost` resolves `::1` first on Windows while
  compose binds IPv4 only (2.09s vs 0.02s), which pushed the first request past
  the mission-flow suite's 4.0s budget, and the probe read that `OSError` as
  "stack unreachable". Both suites now default to `127.0.0.1` and share one
  timeout policy through `live_stack_auth`; they had drifted to 4.0s and 30.0s.
  Every skip says **NOTHING WAS VERIFIED**, and `LIVE_STACK_REQUIRED=1` turns a
  skip into a failure. **Set that for any run whose output becomes evidence.**
- **A polling dashboard could deny service to everything else.** Read and write
  traffic now use separate rate-limit buckets; ~13 GETs per Mission Control poll
  cycle were exhausting the same 120/min budget as mission creation, returning
  429 to every other client including the live suite.
- **The Delta lane is load bearing** (EDCP-02a). A consumed verdict is recorded
  on the mission and `_advance_verified_to_complete` refuses COMPLETE without a
  passing one -- absence blocks, because that is what a down consumer looks like.
  Inert unless `EVENT_DRIVEN_CONTROL_PLANE_ENABLED`. Unit-covered only; not yet
  exercised against a live bus.
- **First S1-01 evidence file**:
  `docs/evidence/s1_01_live_generation_go_20260811.json`, written by
  `scripts/capture_live_mission_evidence.py`. Mission
  `mission-f8a5accf-63fa-47a6-9f33-3f76346db650`, **Go**, COMPLETE, 25 chain
  events, a 1298-byte artifact, and a pod-assignment record on podB -- the record
  that returned 404 at the start of this work. Go rather than Python on purpose:
  it is Python-dissimilar, so `language_content_signature` was in scope and
  passed, which a Python mission cannot demonstrate.

### What happened on 2026-08-11

Five commits: `87ed6bc`, `4924e9e`, `613e57f`, `4c5991a`, `5c14c4f`. Two defects
found by inspection, then the code-execution sandbox made functional, then 11
more languages brought up to the same level.

**Headline: runtime verification went from 1 language to 17.**

**1. `MISSION_POD_MANAGER_ASSIGNED` was emitted with no assignment record**
(`87ed6bc`). One premise of the original report was wrong and is worth not
re-deriving: **there are not two execution paths.** `mission_flow_v2` is the only
lifecycle driver (`lifecycle_interface.get_lifecycle_engine`); the pod worker is
a *side consumer* of `missions.state` that merely happened to be the sole writer
of `mission_pod_assignments`. It writes when it *claims* execution -- a different
fact from "the CEO delegated to pod manager X", and one that never happens for a
mission no worker picks up. `_prepare_pod_assignment` now writes the record as it
emits the event, marked `assigned_by: "orchestrator"` and written
`provisional=True`. Precedence is directional and enforced in the
`ON CONFLICT ... DO UPDATE ... WHERE` predicate, so no read-then-write race
exists: a worker claim supersedes a provisional row, a provisional write can
never overwrite a claim. The worker's `_has_assignment` ignores provisional rows
-- without that every mission would look claimed and no worker would ever run.

**Root cause of the original 404:** the CEO's `pod_manager_agent_id` was
constrained to "one of the four pod managers" but not to the one owning the
mission's *language*, and the two pod-worker gates key off different fields
(language vs. bound agent id). A cross-pod choice therefore made a mission
invisible to *every* pod, silently -- Pod A rejects on binding, Pod C on
language, neither logs. The registry now wins when the language is known, the
override is recorded in `metadata.pod_manager_routing_correction`, and the
language gate increments `pod_worker_binding_skips_total{reason="language-mismatch"}`.
**Proven live:** `mission-03753eb7-a92b-4741-a181-c72ebcc37ec9` reached VERIFIED
with `/pod-assignment` returning 200.

**2. Gate-failure events made failed missions unopenable** (`4924e9e`).
`MISSION_EQUIVALENCE_BLOCKED`, `MISSION_SECURITY_COMPLIANCE_BLOCKED` and
`MISSION_DEPENDENCY_ABSORPTION_BLOCKED` are written to `mission_events`, but none
were in the `EventType` Literal -- only their happy-path siblings had ever been
added. `EventType` is the *response model*, so a single unlisted value made
pydantic reject the entire payload: `/missions/{id}/events`, `/chain-trace` and
`/operations/alerts` all 500, surfacing as 502 at the gateway. Any mission that
failed a gate could not be opened in Mission Control at all -- precisely the
mission an operator needs to read. A guard in
`tests/services/test_regression_contracts.py` now scans every
`insert_mission_event` / `transition_mission_state` site. It must follow the
`asyncio.to_thread(storage.insert_mission_event, ..., "EVENT")` form, where the
function name is an *argument* rather than a call: a first version matched only
`name(`, passed cleanly against the broken file, and caught none of the three
events it was written for.

**3. The RQCA / behavioural-equivalence sandbox now actually executes code**
(`613e57f`, `4c5991a`). `RQCA_AGENT_ENABLED` was off and nobody remembered why.
The flag was never the blocker -- **four independent defects each guaranteed
failure, and the first made the other three unobservable**:

- The orchestrator container had neither the docker CLI nor a socket, so every
  mission returned `DRY_RUN, "Docker not available"`. Harmless, and useless.
  This is almost certainly why it was switched off, and it was reasonable.
- Compiled languages could never have worked: the configs compiled into
  `/workspace/a.out` while `/workspace` is mounted read-only. Fixing that
  exposed the next layer -- Docker mounts tmpfs `noexec` by default, so the
  binary could not be executed. Build output now goes to `SANDBOX_BUILD_DIR`
  (`/tmp`) and the tmpfs carries `exec`. **No load-bearing protection was
  relaxed:** rootfs read-only, workspace `:ro`, `--network=none`,
  `--cap-drop=ALL` and `no-new-privileges` are all unchanged.
- C# was configured but unrunnable (`dotnet-script` is absent from
  `mcr.microsoft.com/dotnet/sdk:8.0` and cannot be installed offline). Removed
  -- see the DRY_RUN-vs-FAIL rule below.
- Interpreted languages ran in the wrong image: only compiled languages had
  base-image injection, so a JavaScript mission ran `node` inside
  `python:3.11-slim` and reported "node: not found" as a defect in the
  generated code.

Two further problems appeared only once execution was real: **sibling-container
path resolution** (the daemon resolves `--volume` sources on the *host*, so the
orchestrator's own tempdir mounts as an empty directory the daemon silently
creates -- hence `SANDBOX_WORKSPACE_ROOT` + `SANDBOX_WORKSPACE_HOST_ROOT` and
`daemon_workspace_path`), and **`--cap-drop=ALL` removing `CAP_DAC_OVERRIDE`**,
which makes the sandbox's root subject to ordinary permission bits so it could
not read `tempfile`'s 0700 directory (`main.c: Permission denied`, which reads
like broken code rather than a mount problem).

**4. Eleven more pod languages** (`5c14c4f`). ruby, php, r, julia, ocaml, go,
zig, haskell, java, kotlin and scala joined c/cpp/rust/python/javascript/
typescript. The two partial tables (`_EXECUTABLE_LANGUAGE_IMAGES`,
`_COMPILED_LANGUAGE_CONFIG`) were replaced by a single `_LANGUAGE_RUNTIMES`, and
`_ALL_LIVE_LANGUAGES` is derived from it -- so "which languages are live" can no
longer drift from "how do we run them". That split was the direct cause of the
JavaScript-in-the-Python-image bug. Verified by executing a hello-world through
the real sandbox: **17 of 17 PASS**, MATLAB correctly `DRY_RUN`.

**The rule that governs this table:** a language listed but unable to run is
*worse* than an absent one. Listed-but-broken yields `FAIL`, and
`RQCA_ENFORCEMENT_ENABLED=true` turns `FAIL` into a **blocked mission**; an
absent language degrades to an honest `DRY_RUN`. That is why `matlab`,
`mathematica` and `csharp` are currently out.

**Correction to that reasoning, 2026-08-11.** The first pass rejected MATLAB and
Mathematica as "licence-blocked, nothing we can do", and rejected GNU Octave on
the grounds that passing Octave asserts something untrue about MATLAB. That
conflated two different claims. This product is meant to run **with no external
requirements** -- a per-clone licence is not an option -- so a licence-free
runtime is the only acceptable design, and the question is what a licence-free
runtime can honestly verify. The dominant failure mode this gate exists to catch
is a specialist **silently emitting Python** while labelling it as the target
language (the 2026-06-30 battery caught exactly that for C and R). Detecting
*that* needs a parser for the target language, not a bit-exact MATLAB. Provided
the report never claims more than it checked, a subset runtime is honest and
useful. See Next Action 1 for the plan and the evidence already gathered.

### What happened on 2026-08-05

**Legal-hold audit artifacts were never being written, and nothing said so.**
`object_store.ensure_bucket()` created the artifact bucket without
`ObjectLockEnabledForBucket`, while `put_audit_report()` correctly *refuses* to
write a legal-hold object to a bucket that cannot hold one. Object Lock can only
be enabled **at bucket creation** in both S3 and MinIO — there is no API that
retrofits it — so every audit report with status `FAIL`/`FAILED`/`REJECT`/
`REJECTED`/`ERROR` was silently dropped while `/internal/audit-reports` still
returned 200. Live proof: an identical report posted as `PASSED` mirrored fine
and appeared in `audit-artifacts`; posted as `FAILED` it returned 200 and the
listing stayed empty.

The refusal in `put_audit_report` is correct and **must not be relaxed** — a
legal hold that silently degrades to an unprotected write is worse than a loud
failure. What was missing was creating a lock-capable bucket and saying so when
one isn't. Now:

- `ensure_bucket()` requests `ObjectLockEnabledForBucket=True` whenever
  `object_storage_legal_hold_on_fail` is set, and falls back to an unlocked
  bucket only if the backend rejects the parameter.
- `_bucket_has_object_lock()` returns `True`/`False`/**`None`** — an auth or
  network failure is *unknown*, not "no lock". An early version returned `False`
  on any exception, which raised a full compliance alarm for a credentials typo.
- Three independent signals: an ERROR log at startup, the
  `orchestrator_optional_adapter_object_lock_enabled` gauge, and a new
  `object_storage_object_lock_ready` field on `/health` and `/readyz`.
- `LegalHoldUnavailableError` lets callers tell a permanent misconfiguration
  from a transient outage; `/internal/audit-reports` now returns
  `object_storage_mirror: {stored, legal_hold_refused, detail}`.

**`object_storage_object_lock_ready` is deliberately NOT folded into
`object_storage_ready` or into `/readyz`'s `ready`.** Reachability and
compliance capability are different facts. Failing readiness would take the
orchestrator out of rotation for a config problem, and — worse — would make the
live data-plane test *skip* rather than fail, trading one silent
non-verification for another.

**The local bucket was migrated, non-destructively.** `mission-audit-artifacts`
already existed without Object Lock and cannot be upgraded in place. The three
objects in it were backed up (verified by SHA-256 in two locations), `.env` now
sets `OBJECT_STORAGE_BUCKET=mission-audit-artifacts-locked`, the orchestrator's
own `ensure_bucket()` created that bucket **with** Object Lock on startup, and
the objects were restored into it. The old bucket is untouched and is the
rollback path. A `FAILED` audit report now stores with
`X-Amz-Object-Lock-Legal-Hold: ON`, `Mode: COMPLIANCE`, retained to 2026-11-03.
Fresh environments need no override — they get a locked bucket under the default
name automatically.

**Both live test suites authenticate now.** They posted to gateway `/v1/*`
routes with no `x-api-key` while the gateway runs `AUTH_MODE=api_key`, so every
call 401'd whenever the stack was up — and passed trivially when it was down.
The credential is resolved by `tests/services/live_stack_auth.py` (shared, so
the two suites cannot drift apart again) from `LIVE_INTERNAL_SERVICE_API_KEY` →
`INTERNAL_SERVICE_API_KEY` → the repo `.env`, walking upward from `__file__` so
it also resolves from a git worktree where `.env` does not exist. **No
well-known placeholder default** — an unresolvable key skips with a reason
rather than sending a guess and reporting an opaque 401. The header is injected
inside `_request_json`, so no request can go out bare.
`test_live_extended_data_plane_integration.py` also carries module-level
`skipif` markers keyed on gateway reachability, so a run that verified nothing
says so at collection time.

**`test_live_mission_chain_and_artifact_integrity` was asserting the wrong
things, and its prompt could never run.** It waited for `COMPLETE` with a vague
prompt, but intake parks any mission scoring `ambiguity_score >= 0.7` in
`CLARIFYING` for an operator — the test's prompt scored **1.0**, and so did a
much more detailed replacement (the PM only wanted the output separator and
ASCII-vs-Unicode). Chasing an unaskable prompt is the wrong fix: the design
pairs clarifying questions with a *proceed-with-defaults* operator action, so
the test now drives that documented path via
`POST {orchestrator}/missions/{id}/clarify` and then waits for the four
delegation-chain events it actually inspects. With that, it runs a real mission
to `VERIFIED` with a 20-event chain and a real build artifact.

**It also stopped asserting `pod-assignment` and `logicnodes`** — see the open
item in `docs/CURRENT_TODO.md`. Those records are written only by the
**pod-worker** execution path (`assigned_by: "pod-worker"`); a mission driven
in-process by `mission_flow_v2` emits `MISSION_POD_MANAGER_ASSIGNED`, reaches
`VERIFIED`, and produces neither. Asserting them tested which code path happened
to run. The test now asserts the build artifact — the actual deliverable — and
the two-path gap is recorded rather than hidden.

**Full suite: 1929 passed, 4 skipped, 0 failed**, with both live suites green
against a running stack.

### What happened on 2026-08-04

**A BUILD_NEW mission reached `COMPLETE` for the first time.** It took four live
runs of the same CSV-to-JSON CLI mission. Runs 1–3 each stranded at `VERIFIED`
on the same cascade — `artifact_format_matches_contract` raising a false
required failure, which flipped `equivalence.passed` to false, which made
security compliance report "no passing equivalence evidence" and hard-block.
Each run tripped on a *different* string in the contract; the full table is in
`docs/CURRENT_TODO.md` → Current Status.

**Read this before touching `equivalence_verifier.py`:** the first two fixes
each passed their own tests and still failed live, because both were validated
against `acceptance_criteria` alone while `_contract_format_text` reads **five
fields across two contracts**. If you change format detection, test through
`_contract_format_text`, not through one field.

The check's failure modes are asymmetric and that asymmetry drives its design.
A false *positive* is loud — it blocks a correct mission, and you find it in one
run. A false *negative* is silent — it lets a wrong deliverable through, which
is the incident the check was built for. So detection deliberately keys on
narrow, unambiguous signals (a `--flag` token) rather than plausible ones (the
words "output" or "command-line", both of which appear in genuine deliverable
demands). Tests pin both directions; do not relax them to make a mission pass.

**Behavioural equivalence is `skipped` on BUILD_NEW missions and that is
correct.** There is no source to extract LogicNodes from, so there are no
vectors to project. This is a design gap, not a bug, and there is an **open
decision** about it in `docs/CURRENT_TODO.md` (Active Work Queue, Phase 5). Do
not "fix" it by relaxing the gate.

**Two operational fixes landed the same day.** `scripts/compose_topology.py` now
reads Docker's `com.docker.compose.project.config_files` label instead of taking
a census of running services — the census made `CONDENSED` a fallback, so a
crashed `agent-01-pm` or a mid-startup stack read as condensed and the guard
refused a legitimate full-dedicated start, locking the operator out of
restarting the stack it protects.

Also noted that day, **fixed 2026-08-05**:
`tests/services/test_live_extended_data_plane_integration.py` failed with 401
whenever the stack was **up**, because it posted a mission with no credentials,
and passed trivially when the stack was down. See the 2026-08-05 section above.

### What happened on 2026-08-01

A full read-only design-vs-build audit was completed: 143 project-knowledge
design documents compared against live source. **No application code was
changed** during the audit itself. Two new documents were produced and are
canonical for forward work: `docs/DESIGN_VS_BUILD_AUDIT_2026-08-01.md` and
`docs/UPGRADE_RECONCILIATION_PLAN_2026-08-01.md`.

The same session then made **documentation-only** changes to wire them in:
this file, `docs/CURRENT_TODO.md`, and `AGENTS.md`. It also deleted a stale
duplicate of `FULL_APP_REMEDIATION_PLAN_2026-07-05.md` that sat at the repo
root (29,224 bytes) alongside the canonical `docs/` copy (29,701 bytes) — 27
references pointed at `docs/`, 1 at the root orphan. **No `services/`,
`apps/`, `schemas/`, or `deploy/` file was touched.**

**The finding in one sentence:** theFactory is a stronger production system than
the design ever specified and a weaker semantic engine than the design promised
— infrastructure, security, the Protocol Bus, the data plane, the UI, and the
test surface all meet or exceed specification, while the 14→4→1 comprehension
model, semantic Refined-IR, formal equivalence verification, the Doc 30
LogicNode Registry, and binary synthesis were never built.

**Specifically, verified against source:**

- A mission routes to **one pod and one specialist** resolved from
  `requested_target_language` (`mission_flow_v2/phases_build.py:328+`). There is
  no parallel pod fan-out and no cross-language fusion. The four-pod structure
  is routing metadata.
- `schemas/logicnode.schema.json` has **7 required fields** against the designed
  ~30. Everything descriptive lives in a free-form `payload` object.
  `types.in`/`types.out` are always empty.
- `refined_ir.build_refined_ir_module()` emits exactly one `EXTRACT_CONCEPT` op
  per function, sets `purity = "IMPURE" if payload.get("intent") else "PURE"`,
  and writes equivalence vectors that restate the node's own identifiers.
  Schema-valid, semantically empty.
- `equivalence_verifier.py` (693 lines) is a **contract-conformance** checker
  (`"verification_scope": "correctness"`), not behavioural verification. The
  0.0001% tolerance figure from the design corpus is computed nowhere.
- **All six bus lanes now have live producers** (Alpha/Delta in `phases_build.py`,
  Beta in `phases_build.py` + `phases_runtime.py`, Sigma in `knowledge_lake.py`,
  Omega in `phases_delivery.py`, Rho in `llm_delegation/providers.py`) — PBLA is
  genuinely complete. But there is exactly **one consumer** in the whole
  application (`main.py:505`, `{"sigma": _handle_sigma_knowledge_ready}`) and
  every send is fire-and-forget. The bus is an observability spine.
- No LLVM, no compilation, no binary output anywhere — 3 incidental string
  matches across all of `services/`.
- `mission_equivalence_python_execution_enabled` is declared at `settings.py:88`,
  loaded at `:384`, and **read nowhere**. A dead flag.
- `docs/IMPLEMENTATION_STATUS.md` claims "100% feature-complete" and "Refined-IR
  … 100% operational" while `docs/LOGICNODE_SCHEMA.md` in the same repository
  states the RIR projection is templated/synthetic. This is the one genuine
  credibility exposure and Phase 1 closes it (UPG-12).

### Decisions already taken — do not reopen

| # | Decision | Chosen |
|---|---|---|
| D1 | Semantic engine | **Pragmatic middle.** Enrich LogicNodes additively, make RIR extraction real where AST support already exists, build execution-based equivalence for a language subset. **Keep single-specialist routing — no 4-pod fan-out.** |
| D2 | Binary synthesis / LLVM | **Formally killed.** ADR + docs + `AGENT-11-DEPLOY`/`AGENT-09-HW` role strings. Note: retiring binary *synthesis* does **not** remove `toolchains.py` syntax *validation*, which stays. |
| D3 | Protocol Bus | **Commit to EDCP.** Make it load-bearing, starting with a Delta consumer that can gate a mission (new EDCP-02a). |

### Phase 1 — DONE (2026-08-01)

**UPG-10 through UPG-15 are complete.** All five exit criteria met;
per-criterion evidence is in the plan's §4 exit table.

New governing documents:

- **`docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md`** — 19 rows, each an
  Implemented / Superseded / Deferred verdict with source-verified evidence.
  **This document outranks the numbered design corpus.** A Superseded verdict is
  a closed decision; reopening one requires an ADR amendment, not a plan edit.
- **`docs/DESIGN_TRACEABILITY.md`** — all 64 design documents → status →
  implementing module → evidence, plus a table of nine capabilities built with no
  design document at all.

Code changed: **one file, two strings.** `agent_registry.py` — `AGENT-11-DEPLOY`
role is now *"Artifact packaging, delivery, and environment setup"*,
`AGENT-09-HW` is now *"Reserved: target-profile hints for generation (no
compilation role)"*. Ruff clean, 39 registry/persona tests pass, registry loads
with 41 agents intact. No runtime behaviour changed.

**Read the ADR's "Corrections to the audit and plan" section before assuming any
UPG-1x item was skipped.** Three plan premises failed validation against live
code:

1. `agent_personas.py`'s LLVM reference was **kept**. The line describes Julia's
   own LLVM-based compiler and is accurate persona guidance — removing it would
   make the persona less correct, not more honest.
2. UPG-11's "strip binary/LLVM claims from `docs/`" was **already satisfied** by
   the 2026-07-03 documentation audit.
3. UPG-13's "remove the 0.0001% figure from `docs/`" was **already satisfied**.
   Surviving occurrences are meta-references that name the claim in order to
   retire it, plus `docs/evidence/word_doc_extraction_2026-03-08.json` — an
   immutable evidence record, deliberately not rewritten.

**One out-of-scope defect found and fixed:** `IMPLEMENTATION_STATUS.md`
documented `RQCA_ENFORCEMENT_ENABLED` as `false` / "Advisory by default", but
`settings.py:98` and `:228` both default it to **`true`** — flipped by
remediation Phase 0 and never reflected in the doc. A stale shipped *default* is
worse than an overstated status claim: an operator would believe a failing
runtime-QC gate lets missions through when it now blocks them. Corrected, plus
two previously-missing enforcement-flag rows
(`MISSION_SECURITY_COMPLIANCE_ENFORCEMENT_ENABLED`,
`MISSION_EQUIVALENCE_ENFORCEMENT_ENABLED`).

### Phase 2 — PARTIAL (2026-08-01): UPG-21/22/23 done, UPG-20 outstanding

Full backend suite **1768 passed, 5 skipped, 1 xfailed (by design), 0 failed**;
`ruff check` clean across `services/`, `shared_runtime/`, `tests/`; docs
validation passes.

**UPG-22 — the envelope mismatch was a live bug, not cosmetic drift.**
`DEFAULT_EVENT_PRIORITY` is operator-settable (`settings.py:290`) and was written
into the event envelope unvalidated, while
`schemas/event.envelope.schema.json` accepted only `NORMAL|HIGH`. Setting it to a
lowercase Protocol Bus value — the natural thing to type, since the bus `/send`
API uses `low|normal|high|critical` — made **every mission state envelope raise
`ProtocolValidationError`**. Three write sites were affected;
`phases_intake.py` degraded silently to a warning and dropped the partition
envelope rather than raising.

Fixed additively: the schema accepts all six values (nothing previously valid
became invalid), writers normalise through new
`shared_runtime.protocol.to_event_priority` / `to_bus_priority` so output is
byte-identical for every existing configuration, and an unrecognised value raises
at the write site instead of silently downgrading priority. Six regression tests
proven to fail against pre-fix source via `git stash`, with the exact error
`'critical' is not one of ['NORMAL', 'HIGH']`.

**⚠ The plan's correlation-contract premise is wrong — read
`docs/PROTOCOL_ENVELOPES.md` §4 before writing any bus consumer.** UPG-22 states
`correlation_id` carries `mission_id` on both paths. It does not, and **cannot**:
`mcp_server.py` reuses `correlation_id` as both the replay-rejection key (`:624`)
and the dedup key (`:650`), so every bus producer sends a composite —
`alpha-{mission_id}-{agent}`, `delta-{mission_id}-{pod}`,
`beta-{mission_id}-{logicnode}`. A bare `mission_id` would make the second
emission for a mission look like a replay and be silently dropped. **The two
transports join by prefix parse, never by equality.** A Phase 6 Delta consumer
that queries `correlation_id == mission_id` finds nothing, raises nothing, and
appears to work.

**UPG-21 — the flag is still dead, now guarded.**
`mission_equivalence_python_execution_enabled` remains declared at
`settings.py:88`, loaded at `:384`, read nowhere. Phase 2's exit criteria 2 and 5
contradict each other here, so the wiring assertion ships as
`xfail(strict=True)`: green today, and the moment Phase 5 (UPG-51) wires the flag
the unexpected pass turns the suite red on purpose, forcing the marker's removal.
Verified the consumer detector fires correctly when a consumer exists.

**UPG-23 — Pod D relabelled "Mathematical & Functional".** Descriptive strings
only. `pod="Pod D"` is a **routing key** consumed by
`mission_flow_v2/base.py:151` (`"Pod D"` → `"podD"`) and constrained by
`MODELS_AND_DOMAIN_SCHEMA.md`; it is deliberately unchanged. All four pod keys
and their agent counts verified intact after the edit. Pods remain uneven
(A:4, B:5, C:4, D:6 specialists) — renamed, not restructured, per the plan.
`AGENT-36-GO` is **Pod B**, not Pod D.

### Phase 3 — DONE (2026-08-01): LogicNode schema v2

All five exit criteria met. Full backend suite **1796 passed, 0 failed, 0
errors** (up from 1768 — 28 new tests). `scripts/validate_schemas.py` passes,
ruff clean.

**UPG-30** promoted `domain`, `concept`, `confidence`, `source_language`,
`extraction_method` to first-class **optional** properties and reserved
`paradigm`, `purity`, `complexity`, `source_license`, `tags` without populating
them. `payload` still carries every value it carried before — the promoted
fields are **duplicates, not moves**, so nothing reading `payload.domain`
breaks. An absent reserved field means *"not determined"*; do not read a missing
`purity` as `PURE`.

**UPG-31** populated `types.in`/`types.out`, previously always empty.

**⚠ Read this before trusting the plan's Phase 4/5 scoping.** UPG-31 claimed the
data "already exists… this is **wiring, not new analysis**". It wasn't. Every
AST extractor's structured output was **flattened to
`FunctionInfo(name, line, signature)`** on entry to `ExtractionResult`:
`language_extractor.py:348` discarded Python's `arg_types`/`return_annotation`
outright, and the Java converter did the same. Of the seven languages the plan
named, the reality is:

| Language | Type data | Status |
|---|---|---|
| Python | `arg_types` / `return_annotation` | ✅ structured |
| Java | `parameters` / `return_type` (javalang) | ✅ structured |
| Haskell | declared `f :: Int -> Bool` signature | ✅ parsed depth-aware |
| Go | only `receiver` + raw signature | ❌ empty by design |
| OCaml | only `is_recursive` + raw signature | ❌ empty by design |
| Julia, JS/TS | raw signature string only | ❌ empty by design |

Two changes the plan did not anticipate were required: `FunctionInfo` was
**widened additively** (`arg_types`, `return_type`, both defaulted, so every
existing construction site still works), and a **concept→function correlation
step** was added — nodes are built per *concept* while signatures are per
*function*, and the two arrive as sibling lists with no link.
`_enclosing_function_for_line` correlates by position and deliberately refuses
to guess: a concept above the first function gets no types, and a match is only
used when the function actually carries type data, so a mis-correlation cannot
invent types that were never declared. `payload.types_source` records
`ast_signature:<name>` as machine-readable provenance.

`docs/LOGICNODE_SCHEMA.md` documents all of this.

### Phase 4 — DONE (2026-08-01): real Refined-IR projection

All six exit criteria met. Full backend suite **1816 passed, 0 failed, 0
errors** (up from 1796 — 20 new tests).

Refined-IR was "a schema-valid artifact carrying no semantic content". It no
longer is. For AST-backed input it carries real typed signatures, a real
statement-level op stream (a 2-branch function yields
`ASSIGN, BRANCH, ASSIGN, ASSIGN, LOOP, ASSIGN, RETURN` where there was one
synthetic `EXTRACT_CONCEPT`), `purity` from genuine side-effect analysis
(`classify` → `PURE`, `persist` → `IMPURE` with `effects: ["io.filesystem"]`),
and equivalence vectors of concrete typed arguments.

`projection_method` (`templated_v1` / `ast_v1` / `mixed_v1`) makes the artifact
**self-describing** — the honesty no longer lives only in prose in
`LOGICNODE_SCHEMA.md`. **Read that field rather than assuming either path.**

The templated path **remains unchanged** for languages with no recoverable
signature. That is the correct output when nothing was recovered; the
alternative would be inventing content.

**Two additions beyond the plan, both for honesty:**

1. **`purity` gained `UNKNOWN`.** Analysis cannot always decide — a function
   calling something unresolvable could do anything. Reporting it `PURE` would
   be a false claim and `IMPURE` a slander. **Absence of detected effects is
   not evidence of purity**, and that rule is what makes the other two values
   worth trusting. Added to both `rir.fn.schema.json` and the LogicNode schema.
2. **`projection_method` gained `mixed_v1`** at module level, because one source
   file legitimately mixes AST-backed and regex-only extraction and collapsing
   that to either extreme misreports the module. Per-function values remain the
   two the plan specified.

**UPG-42 deliberately does not invent expected outputs.** Vectors carry
concrete typed arguments but `expected: null`, because the expected output is
not knowable until something executes the artifact — fabricating one would
recreate the "vector that can never fail" problem in a new form. Every vector
carries `executable: true|false` so Phase 5 can skip what it cannot run.

**One bug caught by its own test:** Haskell list types (`[Int]`) were being
normalised to an empty string before the bracket check ran, silently dropping
every vector for the language — and Haskell is one of only three whose
signatures are recovered at all.

### Phase 5 — DONE (2026-08-02): behavioural equivalence

All six exit criteria met. Full backend suite **1843 passed, 0 failed, 0
errors**. Mission Control `tsc --noEmit` and lint clean.

`equivalence_verifier.py` answered *does the artifact match its contract*. It is
now joined by a second scope answering *does it actually behave*: Phase 4's
equivalence vectors are executed against the artifact in a sandbox, and a real
pass ratio is recorded. Both scopes render as separate sections in
`EquivalenceReportPanel.tsx`.

**The sandbox is genuinely shared.** The hardened `docker run` invocation was
extracted to `orchestrator/sandbox_exec.py` and **RQCA was refactored to call
it** — this is real sharing, not a parallel copy. `SANDBOX_SECURITY_FLAGS` is
the single source of truth for `--network=none`, `--read-only`, `--cap-drop=ALL`,
`--memory-swap=0`, `--cpus=1`, `no-new-privileges`, and the 64 MB tmpfs; the
workspace is mounted `:ro`. A test asserts both callers reference the same
function object *and* that neither module contains its own `--network=none`
string, so a future copy-paste executor fails the suite rather than passing
review. **Do not add a second `docker run` anywhere.**

**UPG-21's strict-xfail fired exactly as designed**, two phases after it was
written. Wiring `mission_equivalence_python_execution_enabled` in
`phases_delivery.py` made `test_flag_has_at_least_one_consumer` pass
unexpectedly, turning the suite red on purpose. The marker was removed and the
assertion is now live.

> **The honesty rule that shapes this whole report — preserve it.** Phase 4
> deliberately leaves `expected: null` on vectors, so a vector that merely *ran*
> is counted as `executed_without_error`, **never** `passed`. Making those count
> as passes would improve every number on the report and would be a genuine
> regression: it recreates the "check that can never fail" that this phase
> exists to remove. Likewise a sandbox **timeout is recorded as `skipped`, not
> failed** — it means no verdict was produced, so blaming the code under test
> would be wrong. Docker being unavailable records `skipped`, never `passed`.

**Advisory by design (UPG-53).** Behavioural failures do not block delivery.
`attach_behavioural_report` deliberately leaves the correctness
`status`/`passed`/`blocking` fields untouched. Enforcing an unmeasured gate is
how you teach operators to disable gates — measure across ≥20 real missions
first.

**Deliberately not done:** extending beyond Python. Only `_build_driver` is
language-specific so this is additive, but shipping Python-only with an honest
`skipped` beats three half-tested drivers.

### Next action — two options

**Option A: Phase 7** (consolidation, plan §10) — **unblocked**. UPG-70's
LogicNode dependency graph now has Phase 3/4 data to render (pick a library
compatible with the CSP work deferred from the remediation plan — nothing
requiring `unsafe-inline` or `unsafe-eval`). UPG-71 (LangGraph disposition),
UPG-72 (`MISSION_TAXONOMY.md`), and UPG-73 (formally defer Doc 30) are decision
and documentation work.

**Option B: UPG-20** — **closed 2026-08-12.** Durable evidence:
`docs/evidence/s1_01_live_generation_go_20260811.json`. Phase 6 is no longer
blocked on S1-01. Historical detail below is kept for the original brief.

#### Option B detail — UPG-20

Not started: it needs the live stack, and Docker Desktop was not running on
2026-08-01. Run a **non-trivial** `BUILD_NEW` mission — multiple acceptance
criteria and a required artifact format, *not* another 22-line string reverser —
through to `COMPLETE`, then commit the result as
`docs/evidence/s1_01_live_generation_2026-08-XX.json` and close the gate in
`CURRENT_TODO.md` and `EDCP_PHASE_PLAN.md`'s hard-prerequisites section.

EDCP's own plan is explicit about why this blocks: *"Do not invert control flow on
a pipeline that has not yet been proven to produce real output end to end."*

**Stack operations — both former footguns are now fixed (2026-08-03):**

- **Teardown preserves data.** `make down*` and `scripts/force_stop.py` no
  longer pass `-v`. Deleting volumes is an explicit opt-in: `make down-wipe` /
  `make down-condensed-wipe`, or `force_stop.py --wipe-volumes`. Previously an
  ordinary stop destroyed the mission database, every knowledge store, and the
  operator vault (provider API keys) — it wiped the database once, on
  2026-06-30.
- **Topology mismatch is blocked.** `start_app.bat` now runs
  `scripts/compose_topology.py` before starting and refuses to bring up the
  condensed (base-file-only) form against a live full-dedicated stack. Run
  `make topology` any time to see what is running and the correct paired
  commands for it.
- A live mission still makes real, paid LLM provider calls.

Everything else in Phase 2 is closed, so **Phase 3 (LogicNode schema v2) can
start in parallel** — it has no dependency on UPG-20. Only Phase 6 is blocked.

**Hard dependency to remember:** Phase 6 (EDCP) is blocked by UPG-20 (S1-01
evidence from a non-trivial live mission). The existing S1-01 proof —
`output/mission-ac933664-.../reverser.py`, produced by the 2026-06-30 Phase 13
smoke — is real LLM output with passing tests, but it is a 22-line string
reverser and does not meaningfully exercise the pipeline. EDCP's own plan says:
*"Do not invert control flow on a pipeline that has not yet been proven to
produce real output end to end."*

### Also still open, unchanged by the audit

Phase 4 of the Full Whole-App Remediation Plan
(`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §7 — Electron/Windows installer)
remains outstanding and is **orthogonal** to the upgrade plan. Either can go
first; three sub-decisions there (§7.2 Docker-lifecycle-on-quit, §7.4 Docker
Desktop/WSL2 prerequisite story, §7.7 auto-start) still need explicit user
sign-off. Detail preserved below.

---

## Previous handoff (2026-07-06) — Full Whole-App Remediation, Phases 0–3

Phase 3 of the Full Whole-App
Remediation Plan (`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §6) is
**done and verified** — documentation accuracy, closing findings #15/#28.
`docs/METRICS_SOURCE_MODULES.md` (rewritten 2026-07-03 as part of the prior
documentation audit) turned out to omit four entire source modules, not just
four metric names as the finding's headline suggested:
`llm_delegation/metrics.py`, `services/pod-worker/pod_worker/main.py`,
`services/audit-worker/audit_worker/main.py`, and
`services/agent-runtime/agent_runtime/main.py` had zero coverage, even though
the four specifically-named metrics (`pod_worker_task_latency_seconds`,
`agent_runtime_task_latency_seconds`, `audit_worker_task_latency_seconds`,
`factory_llm_tokens_total`) were already live in real alert rules
(`deploy/monitoring/prometheus/rules/thefactory-alerts.yml`) and Grafana
dashboards. Rather than patch in just those four names and leave the other
real metrics in the same modules undocumented, added complete
source-verified metric tables for all four modules — matching this doc's own
stated "verified against source" standard — bringing 23 additional metrics
under documentation that weren't listed before (e.g.
`pod_worker_tasks_processed_total`, `agent_runtime_circuit_open_total`,
`factory_llm_estimated_cost_usd_total`). Also fixed the stale casing
mismatch (finding #28): both `docs/METRICS_SOURCE_MODULES.md:19`'s
`factory_missions_active` label values and `orchestrator_metrics.py:57`'s
inline comment said lowercase `queued`/`running`/`verified`, but the real
`_ACTIVE_GAUGE_STATES` set (`orchestrator_metrics.py:79`) and the
`MissionStuckInRunning` alert query both use uppercase — both now read
`QUEUED`/`RUNNING`/`VERIFIED`, comment-only change with no behavior
difference. Verified: `scripts/validate_documentation.py` passes (76
metadata files, 119 link files, 17 docstring files validated), `ruff check`
clean on the one touched `.py` file. This was a documentation-only phase
with no code-behavior changes, so no test suite or Docker rebuild was
needed — matching the plan's own §6 exit criteria (docs validation only).
**Next action: Phase 4** (Electron/Windows installer buildout) — see
`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §7. Three sub-decisions there
need explicit user sign-off before implementation, not an assumed default:
Docker-lifecycle-on-quit behavior (§7.2), the Docker Desktop/WSL2
prerequisite story (§7.4), and an auto-start decision (§7.7).

Before that: Phase 2 of the Full Whole-App
Remediation Plan (`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §5) was
**done and verified** — frontend UI correctness/accessibility/data-integrity
fixes, closing findings #3/#11/#12/#13/#14/#21/#22 plus the `global-search.tsx`
dead-code cleanup (CSP `unsafe-inline` is explicitly deferred to Phase 4 per
the plan). Alerts "Acknowledge"/"Mark Resolved" (finding #3) turned out to
need real new backend surface, not just wiring: `_build_operational_alerts()`
(`orchestrator/routes/operations.py`) recomputes every alert fresh from live
health signals on every request with no incident-record table at all — per
user decision, added a Redis-backed ack overlay (`alert:ack:{alert_id}`,
24h TTL) plus a new `POST /internal/operations/alerts/{alert_id}/state`
endpoint (proxied via api-gateway) so acknowledge/resolve now survives a
refresh instead of reverting. Stale-response races (finding #11) fixed with
a monotonic request-id ref in `useArtifactData.ts`, `missions/detail/page.tsx`,
and `missions/page.tsx` — a response for a mission the user has since
navigated away from can no longer overwrite the mission actually being
viewed. Non-semantic clickable `<div>`s (finding #12) fixed: the
`missions/output/page.tsx` path card converted to a real `<button>`; the
`protocol-bus/page.tsx` event `<tr>` (can't be a `<button>` — it contains
`<td>`s) got `role="button"`/`tabIndex={0}`/`onKeyDown`, already covered by
an existing global `[role="button"]:focus-visible` CSS rule. Guided-tour
keyboard trap (finding #13) fixed and verified live in a browser: the card
had `tabIndex={-1}` but nothing ever called `.focus()`, so its
Escape/Arrow/Enter handler never received a single keyboard event — added
focus-on-open/step-change plus previous-focus restore on close. Five literal
`\uXXXX` escape sequences rendering as raw text (finding #14 named one,
four more of the identical bug were found and fixed alongside it) in
`missions/detail/page.tsx`. Chat session retention (finding #21) — per user
decision, added a time-based expiry (30 days) alongside the existing
30-session count cap, extracted to a testable `lib/chat-session-retention.ts`.
Inconsistent 401/403 handling (finding #22) — extracted `chat/page.tsx`'s
`isOperatorAuthError`/`operatorRecoveryMessage` heuristic into
`lib/operator-auth-error.ts` plus a shared `<OperatorAuthErrorAction>`
component, applied consistently across chat/missions/missions-detail/alerts/
protocol-bus; `app/unlock/page.tsx` was already a legitimate intentional
redirect to Settings, not a dead stub — left unchanged. Verified: full
Mission Control Vitest suite (113 tests), `tsc --noEmit`, `npm run build`,
full backend suite, `ruff check .` all clean; guided-tour keyboard behavior
and page rendering verified live in a browser (frontend dev server only —
the backend stack wasn't running, so live-data flows like the actual
Alerts acknowledge round-trip and the fast-navigation stale-response race
could not be exercised end-to-end; say so explicitly rather than claim full
live coverage). **Next action: Phase 3** (documentation accuracy) — see
`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §6.

Before that: Phase 1 of the Full Whole-App
Remediation Plan (`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §4) is
**done and verified** — script/tooling safety guardrails, closing findings
#6/#7/#8/#9/#10/#19/#20/#24/#25/#27/#29. Every destructive script now
defaults to a safe preview and requires an explicit `--execute` (or
`-Execute`/`-Yes`) flag to actually mutate anything: `run_automated_dr_drill.py`
(real drill was previously the default), `operator_route_auth_matrix_qualification.py`
and `langgraph_postgres_recovery_qualification.py` (both previously
force-recreated/restarted live containers unconditionally — CI's
`qualification.yml` was updated to pass `--execute` explicitly, since that
job's stack is genuinely disposable), `execute_git_history_scrub.py`/`.ps1`
(removed the `--force` override to git-filter-repo, restoring its own
fresh-clone safety check), `restore_postgres.ps1` (added a confirmation
prompt, pre-restore snapshot, and manifest/checksum verification —
`run_automated_dr_drill.py`'s automated path passes `-Yes` since its own
`--execute` already represents the confirmation), and
`normalize_document_headers.py` (which had **zero** safety gate at all —
discovered the hard way mid-fix when a `--help` typo triggered its real,
unguarded write path against the live `docs/` tree, clobbering 64 files'
headers; reverted with user sign-off, then fixed properly). Also fixed:
the duplicate `Makefile` `demo:` target (renamed the shadowing one to
`demo-live:`), `force_stop.py`'s condensed-vs-full-dedicated teardown
mismatch (now detects topology via `docker ps` before choosing the
teardown form), a documented compose-pairing self-contradiction in
`OPERATIONS_RUNBOOK.md`'s own "Recovery Steps" section, weak well-known
default secrets in the auth-matrix qualification script (`operator-key`
removed with no fallback; `dev-oidc-shared-secret` now auto-generated
per run since the script self-injects it into the target gateway anyway),
atomic writes added to `generate_agent_service_keys.py`/
`generate_postgres_tls_certs.py` (plus a `--force` guard on the latter)
and `rotate_secrets.sh` (rotates a scratch copy, then atomically `mv`s it
into place — a crash mid-loop no longer leaves `.env` with a mix of old
and new secrets), `dr_drill.ps1`'s native-command exit codes now checked
(PowerShell's `-Stop` preference doesn't catch `curl.exe`/`psql`
failures automatically, which is why `passed=$true` was previously
unconditional), and `run_demo_mission.py`'s hardcoded placeholder API-key
fallback removed (fails fast with a clear message instead). **Also fixed
in passing:** `operator_route_auth_matrix_qualification.py`'s
`_load_env_file()` used to unconditionally overwrite `os.environ` from the
repo's `.env` at import time — confirmed as the actual root cause of the
one "pre-existing, unrelated" test flake noted at the end of Phase 0
(`test_prompt_guard_mode_defaults_to_block`); now returns a local dict
instead of mutating global state, and the full backend suite is 100% clean.
Verified: full suite passes, `ruff check .` clean, `scripts/validate_documentation.py`
passes, all three compose profile forms (`dev`, `prod`, `full-dedicated-agents`)
resolve, and every changed script's dry-run/refuse-to-overwrite path was
exercised directly (in an isolated scratch directory for the ones that
touch real files, never against the live stack). **Next action: Phase 2**
(frontend UI correctness/accessibility) — see
`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §5.

Before that: Phase 0 of the Full Whole-App
Remediation Plan (`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §3) is
**done and verified** — the five production-runtime-default hardening items
(findings #1/#2/#18/#23/#26). All five now fail fast at process start when
`ENVIRONMENT=production` resolves an insecure default, mirroring the
existing CORS-wildcard precedent in `api_gateway/main.py`:
`RQCA_ENFORCEMENT_ENABLED` (compose default flipped `false`→`true`, plus a
new `load_settings()` guard), MinIO/object-storage default credentials
(`docker-compose.prod.yaml` now requires `MINIO_ROOT_USER`/
`MINIO_ROOT_PASSWORD`/`OBJECT_STORAGE_ACCESS_KEY`/`OBJECT_STORAGE_SECRET_KEY`
via compose's `:?` required-var syntax, plus a matching `load_settings()`
guard against the literal `minioadmin`/`minioadmin123` strings),
`GATEWAY_ADMIN_BYPASS` (warn-only → `RuntimeError` in production),
`CORS_ALLOW_ORIGINS` (now overridable via env var in the base compose file,
with a required explicit value in the prod overlay), and agent-runtime's
`SERVICE_API_KEY` (removed the `"worker-key"` literal fallback; fails fast
at import if unset). Verified: full backend suite passes (only the one
pre-existing, order-dependent `test_prompt_guard_mode_defaults_to_block`
flake remains, confirmed identical on the pre-Phase-0 baseline and unrelated
to this work); `ruff check .` clean; `docker compose config` merge
re-verified for both the dev and prod overlays (dev resolves
`RQCA_ENFORCEMENT_ENABLED: "true"`; the prod overlay fails the merge outright
if `MINIO_ROOT_USER`/`MINIO_ROOT_PASSWORD` are unset, and resolves cleanly
with real values supplied); rebuilt `deploy-orchestrator`/`deploy-api-gateway`
images and confirmed all three code-level guards raise `RuntimeError` inside
the rebuilt containers under production settings, and stay silent under dev
defaults. agent-runtime's own image lives in the separate
`docker-compose.full-dedicated-agents.yaml` overlay (41-container profile,
not built by default) — that fix was instead verified via a subprocess-level
regression test (`tests/services/test_agent_runtime_service_api_key_guard_unit.py`)
that imports the module in a fresh process with `SERVICE_API_KEY` unset and
confirms the fail-fast. Two regression-test files added (production runtime
guards, agent-runtime key guard) plus fixes to 3 existing test files that
either leaked `SERVICE_API_KEY` globally at import time (a bug introduced and
then fixed within this same pass) or needed to explicitly pin the new
guards' env vars to stay self-contained against ambient environment state.
Every new/changed test proven to fail against the pre-fix code via `git
stash`. **Next action: Phase 1 (script/tooling safety guardrails)** — see
`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §4 and `docs/CURRENT_TODO.md`'s
Active Work Queue.

Before that: a full
whole-application, read-only code review — every part of theFactory, not
just the Windows/Electron packaging layer that was the initial scope ask.
**This was a findings-only pass: nothing was fixed.** The complete report
is `docs/FULL_APP_CODE_REVIEW_FINDINGS_2026-07-05.md` — read that file, not
just this summary, before starting any remediation. It covers five slices
(Mission Control frontend UI, Electron/Windows packaging, the dedicated
`agent-runtime` service, deploy/infrastructure/CI, and `scripts/`) plus a
dedicated §8 enumerating what's needed to turn this into a real Windows
Electron installer with working install/uninstall, grounded in the fact
that **the app currently runs as a web app**: `start_app.bat` starts the
Docker Compose backend plus a plain Next.js standalone server opened in the
default browser via `Start-Process` — not the packaged Electron build,
which is a separate, parallel path with its own currently-broken build
pipeline. Headline findings: the compose-level `RQCA_ENFORCEMENT_ENABLED`
default (`false`, in `deploy/docker-compose.yaml:326`) silently reverts
this session's own hardened code-level default (`true`) back off in every
profile including production, and no override exists in
`docker-compose.prod.yaml`; the production overlay never sets MinIO
credentials either, so it falls back to `minioadmin`/`minioadmin123`; the
packaged Electron app's 14 `app/api/*` routes (vault, session,
review/approve, gateway proxy, etc.) cannot function at all today because
the Electron build's static-export mode physically hides `app/api` at
build time to work around a Next.js incompatibility
(`scripts/build-electron.mjs`); and the Mission Control Alerts page's
"Acknowledge"/"Mark Resolved" actions only mutate local React state with no
backing API call, so they silently revert on refresh. **The next step for a
fresh session is to read the findings doc in full and write one ordered
remediation/upgrade plan covering both the bug backlog and the
Electron/Windows installer buildout** — deliberately not started yet, since
the user wants to review findings before that plan is written. See
`docs/CURRENT_TODO.md`'s Active Work Queue for the tracked next-step entry.

Before that: a full
documentation audit and reduction of the entire `docs/` set (plus root/app
docs), done in two passes. **Deleted 3 docs that described entirely
fictional systems** (`EQUIVALENCE_VERIFIER.md`, `IS_AGENT.md`,
`PORT_COORDINATOR_AND_LOGICNODE_SCHEMA.md` — classes/functions that were
documented but never implemented; the real modules are now documented
accurately in `SUPPORTING_MODULES.md`). **Archived 8 completed point-in-time
plans/incident reports** to `docs/archive/2026-07-03/`, and split
`HANDOFF_CURRENT.md`/`CURRENT_TODO.md`'s ever-growing "Latest/Recently
Completed" sections into their own history files there too. **Found two
critical inaccuracies**: `LICENSE_STRATEGY.md` claimed MIT with quoted MIT
text — the repo was historically Dual AGPL-3.0/Commercial with a mandatory CLA until the 2026-10-26 MIT open-source transition
(the README license badge was also wrong, now fixed); `DATA_CLASSIFICATION_
POLICY.md` described a fictional 4-tier taxonomy that didn't match the real
`DataClassification` enum. **7 more docs were substantially rewritten**
after a verification pass found they described entire class-based APIs
that don't exist (`AGENT_SCALING_AND_HEARTBEAT.md`, `LLM_DELEGATION.md`,
`PROMPT_REGISTRY_AND_ASSETS.md`, `LLM_SAFETY_AND_DOCUMENT_PARSER.md`,
`METRICS_SOURCE_MODULES.md`, `OBSERVABILITY_STACK.md`,
`DEPENDENCY_ABSORPTION_DOCTRINE.md`). **One real code bug was found
incidentally and fixed**: the api-gateway tagged sensitive-input missions
with the invented string `"TIER_2_RESTRICTED"`, which never matched the
orchestrator's real enum value `"TIER_2_SENSITIVE"` — `security_compliance.
py`'s classification checks silently never recognized these missions as
anything but unclassified. See "Documentation Audit and Reduction
(2026-07-03)" below for the full list.

Before that: a security
review of the Mission Control frontend's Next.js API routes
(`apps/mission-control/app/api/`, ~6.1k lines including `lib/server/`).
**Critical finding, confirmed by two independent review passes: the vault
CRUD routes (`GET`/`POST`/`DELETE /api/vault`, `POST /api/vault/test`) had
zero authentication.** `isAuthorizedVaultRequest` (in `vault/auth.ts`)
existed, was tested, and clearly intended to gate these routes, but was
dead code — never imported or called by the actual route handlers. Any
unauthenticated local request could list every vault slot, overwrite
`OPERATOR-API-KEY`/provider keys with attacker-controlled values, delete
them outright, or probe whether a slot was populated. **Also critical: the
`/api/gateway/[...path]` catch-all proxy — the path the browser client uses
for nearly all backend traffic, including mission creation — had no
operator-session gate at all**, unlike every sibling privileged route
(`local/*`, `repo/*`); it injects the operator/internal API key itself
regardless of caller identity, so any request reaching the Next.js server
could act with that privilege. Both fixed by wiring in the existing
`isAuthorizedVaultRequest`/`requireOperatorRequestSession` helpers,
respectively — the same pattern already used correctly by every other
privileged route in this app. See "Mission Control API Routes Review
(2026-07-03)" below for the full list, including several findings judged
consistent with this app's established single-operator-role design (not
fixed as anomalies).

Before that: a review
of `shared_runtime/` (the security/crypto library imported by every backend
service — ~1.7k lines across `agent_auth.py`, `agent_keys.py`,
`crypto_keystore.py`, `crypto_signing.py`, `prompt_guard.py`, `pii_guard.py`,
`atomic_io.py`, `protocol.py`, `errors.py`, `logging_config.py`). Two
findings fixed: (1) `get_build_artifact` (orchestrator) only re-verified an
artifact's `verified` flag when a cryptographic `signature_record` was
present; for artifacts where signing failed at build time (a real, broad
`except Exception` swallows that failure), `verified: true` was a
write-time-only assertion never re-checked against the currently stored
bytes — a corrupted/tampered `artifact_text` would report verified forever.
Now independently re-hashes and compares against the recorded digest when
no signature exists, exactly mirroring the signature-verification branch.
(2) The orchestrator's diagnostic-bundle env-var sanitizer
(`system_maintenance.py`) only excluded names containing `_KEY`/`_SECRET`/
`_PASSWORD` — real vars like `VAULT_TOKEN`/`VAULT_ROLE_ID` carried no
matching substring, and connection-string vars like `POSTGRES_URL`/
`REDIS_URL` embed a plaintext password in the URL's userinfo segment
regardless of the var name. Expanded the name denylist and added
value-level userinfo redaction for any URL-shaped value. See "shared_runtime
Review (2026-07-03)" below for the full list, including several
lower-severity findings (a documented "best-effort" RIR-module signature
gate, a low-blast-radius TOCTOU race in first-time signing-key creation, a
stale docstring) left as accepted/deferred.

Before that: a deep code
review of the verification/compliance gate layer
(`equivalence_verifier.py`, `port_coordinator.py`, `security_compliance.py`,
`rqca_agent.py`). Most significant finding, confirmed by two independent
review passes: **`MISSION_SECURITY_COMPLIANCE_ENFORCEMENT_ENABLED` and
`RQCA_ENFORCEMENT_ENABLED` both defaulted to `false`** — the security-
compliance gate (hardcoded-secret detection) and the RQCA runtime-QC gate
always ran and always recorded their real verdict, but a *failing* required
check only produced a `"warned"` status, not a `"blocked"` one, unless an
operator explicitly opted in to enforcement. A mission with a detected
hardcoded secret, or one that failed its runtime QC check, proceeded straight
to delivery by default. **User-confirmed product decision: both now default
to `true`** (mirrors the `PROMPT_GUARD_MODE` default change from the
api-gateway review) — operators can still opt out via env var for staged
rollouts. Also fixed: a PORT two-phase extraction-phase re-entrancy gap
(`_prepare_specialist_plan`'s extraction branch was the only sibling branch
in that function with no `_chain_event_exists` guard — a second invocation
while `port_phase` was still `"extraction"` would re-run two LLM calls and
mint fresh non-deterministic extraction results) and a security-compliance
report idempotency gap (the report was unconditionally rebuilt and
re-signed on every completion-gate retry, overwriting the prior
`signature_record`, and its audit event fired again on every retry since it
wasn't deduplicated the way the chain-event append was — now cached and
reused like the existing RQCA report cache). See "Verification & Compliance
Gates Review (2026-07-03)" below for the full list, including several
disclosed-but-unfixed advisory-only heuristic limitations (regex-based
secret/dangerous-pattern detection is trivially evadable by generated code,
and a Docker-unavailable RQCA fallback reports `DRY_RUN`/advisory rather
than blocking) that are architectural tradeoffs, not quick patches.

Before that: a deep code
review of the pod-worker service (`services/pod-worker/pod_worker/`, ~5.1k
lines across `main.py`, `language_extractor.py`, `ast_extractor.py`,
`js_ast_extractor.py`, `java_ast_extractor.py`, `concept_catalog.py`,
`refined_ir.py`, `tracing.py`). Most significant finding: **`_consumer_loop`'s
catch-all exception handler never acknowledged or DLQ'd a failed stream
entry** — since nothing in this loop ever `XCLAIM`/`XAUTOCLAIM`s pending
entries, an unexpected exception (e.g. an httpx error deep in
`_handle_running_mission`) permanently orphaned the message in the consumer
group's pending-entries list: never processed again, never visible in the
DLQ, no operator signal beyond a single log line. Fixed to route to the DLQ
and acknowledge, matching the pattern already used for the four
explicitly-handled exception types. Also fixed a companion bug in
`_write_dlq` itself: a transient Redis failure during the DLQ write was only
logged, while the caller still unconditionally acknowledged (and thus
permanently discarded) the original entry — `_write_dlq` now returns
whether the write actually succeeded, and callers only acknowledge on
success. Also fixed: a `refined_ir.py` bug where a LogicNode payload missing
`node_name` produced the literal string `"None"` as the function name
instead of falling back to the concept name; a JS/TS function-detection
regex that silently dropped every paren-less single-arg arrow function
(`x => x + 1`, a common JS idiom) from extraction; a `PythonAstExtractor`
inconsistency where the regex pass truncated source to 512 KB but the AST
pass received the untruncated original, bypassing the size guard and
producing line numbers past what the regex pass ever saw; and a Java
static-import edge case where a malformed/partial `javalang` parse could
inject an empty-string entry into the imports list. See "pod-worker Review
(2026-07-03)" below for the full list, including a deferred architectural
finding (agent execution runs synchronously inside the async event loop,
blocking the consumer/heartbeat loops during CPU-bound or blocking work) that
needs a scoped design decision rather than a quick patch.

Before that: a deep code
review of `services/api-gateway/api_gateway/main.py` (~2.8k lines) — the
single most significant finding: **10 mission/builder routes had zero caller
authentication** (`create_mission`, `get_mission_pod_assignment`,
`get_mission_chain_trace`, `create_pm_feature_contract`, mission
logicnodes/knowledge/knowledge-graph/audit-reports/audit-artifacts/
audit-events/build-artifacts/build-artifact/artifact-download, and
`create_builder_preview`) — any caller could read or create missions,
including prompts and source code, for any `mission_id` with no credentials
at all. All now require `_require_reader_access`. Also fixed: a hybrid-mode
`_require_operator_access` bypass (granted access on any non-empty
`X-API-Key` with zero validation), an X-Forwarded-For rate-limit bypass (any
anonymous caller could spoof a fresh IP per request to defeat IP-based rate
limiting — now gated behind an explicit `GATEWAY_TRUST_PROXY_HEADERS`
opt-in), a permissive `PROMPT_GUARD_MODE` default (was `"log"`, now
`"block"` — OWASP LLM01 prompt-injection attempts are now rejected out of
the box instead of merely logged while the mission proceeds), an Anthropic
`max_tokens`/`thinking_budget` mismatch (max_tokens was hardcoded to 1200
while thinking_budget is caller-configurable up to 65536, so any request
with a large budget was rejected by Anthropic on every call), a Gemini-3
model-detection gap (hardcoded `3.1-`/`3.5-` prefixes missed plausible names
like `gemini-3.0-pro` and the bare `gemini-3`), and an OpenAI refusal-content
extraction gap (`refusal`-type content blocks carry text under `refusal`,
not `text`). See "api-gateway Review (2026-07-03)" below for the full list
of what was checked and why.

Before that: a deep code
review of the agent orchestration core (`agent_base.py`, `agent_registry.py`,
`agent_personas.py`, `agent_integrations.py`, `agent_scaling.py`,
`is_agent.py`, `dependency_absorption.py`, `aim_generator.py`). The single
most significant finding of the entire review effort so far: **AIM
(Application Intelligence Map) source-code extraction — `function_count`,
`class_count`, `concept_count`, and `detected_imports`, used for every
`ANALYZE_ONLY`/`PORT`/`DEBUG_REPAIR`/`SECURITY_HARDEN`/`REDUCE_DEPENDENCIES`
mission — has been silently non-functional in the actual deployed
orchestrator container this whole time.** Two independent bugs stacked: (1)
`aim_generator.py`'s path arithmetic for importing the `pod_worker` code-
extraction package resolved correctly in local dev but to the filesystem
root inside the built container, since only `services/orchestrator`'s
*contents* are copied to `/app` there (never verified against the actual
container until now); (2) even when reachable, the extraction code filtered
for a concept `domain == "import"` that the real pattern catalog never
produces (real import concepts are tagged `"module_patterns"`), instead of
using `ExtractionResult`'s own dedicated, correctly-populated `imports`
field. Both silent failures meant every AIM extraction call returned an
empty/zero fallback with only a swallowed-exception warning log, no error
surfaced anywhere. Fixed both, plus the Dockerfile now ships `pod_worker`
into the image and it was verified working *inside a rebuilt container*, not
just locally. Also fixed: a scaling-decision idempotency gap
(`_prepare_specialist_plan` could mint a fresh scaling decision with new
random partition IDs on re-entry, orphaning already-emitted/completed
partition work) and a Java-detection false-negative in `is_agent.py`. See
"Agent Orchestration Core Review (2026-07-02)" below for the full list.

Before that: a deep code review of the orchestrator storage layer
(`storage_missions.py`, `storage_artifacts.py`, `storage_agents.py`,
`storage_pods.py`, `storage_logicnodes.py`, `models.py`) — the DB layer
underneath every mission-flow phase. Found and fixed a real concurrency bug:
`insert_agent_action_event` read the latest hash-chain digest and inserted
the next event as two unsynchronized statements, so two concurrent events
for the same `project_id` could both chain onto the same predecessor,
silently forking the tamper-evident audit chain. Fixed with a per-project
advisory lock. See "Storage Layer Review (2026-07-02)" below for the full
list of what was checked and why.

Before that: a deep code review of the Mission Flow v2 lifecycle driver
(`mission_flow_v2/`) and the LLM delegation layer (`llm_delegation/`), finding
and fixing 7 real backend bugs — most seriously, a driver re-invocation bug
(triggered by every orchestrator restart while a mission is in flight) that
silently regenerated and overwrote a mission's `feature_contract`/
`mission_charter` with a fresh, non-deterministic LLM call. See "Mission Flow
v2 + LLM Delegation Review (2026-07-02)" below for the full list.

Before that: a code review of the Mission Control UX lock-in commits (PM
clarification, progress visibility, artifact output folder discovery,
Continue with PM) plus fixes for every finding it surfaced, including a
critical stuck-mission regression, a missing-auth gap on the new
local-filesystem routes, and a suppressed PM clarifying question, plus a
follow-up closing pass that fixed a `language.ts` tie-break bug. See
"Post-Review Hardening (2026-07-02)" below.

Before that: the Mission Control UX lock-in itself (PM clarification, progress
visibility, artifact output folder discovery, and Continue with PM). The
next live action for that thread is still to restart the app and run a real
browser mission asking for a modern Angular Snake game with `start.bat`, then
verify that clarification/defaults, progress indicators, output-folder
actions, and follow-up context all behave correctly. Evidence:
`docs/evidence/mission_control_ux_lockin_2026-07-02.md`.

Previous high-priority context: Phases 0-3 of the findings-remediation work
(pod-audit fix, Beta fix, language-content-signature check, unconditional
Compliance) are all committed and offline-verified, and the live stack was
rebuilt healthy, but a fresh live mission proof remains pending.

Use this file with `docs/CURRENT_TODO.md` and
`docs/IMPLEMENTATION_STATUS.md`. Historical phase notes are archived and should
not override these current files.

---

## Current Application State

theFactory is an active local-first AI software factory application. It is not a
production-ready release.

The current validated backend/API proof is `docs/evidence/phase13_smoke_latest.json`
for mission `mission-ac933664-bda8-4acf-b265-10171c2ccdf6`, which reached
`COMPLETE`, returned mission events and chain trace, produced one build
artifact, and passed Python syntax validation for that artifact.

The current Phase 3 artifact-encoding proof is
`docs/evidence/phase3_non_ascii_smoke_latest.json` for mission
`mission-bd5369ec-3777-4099-89fe-81699289a29d`, which preserved 28
non-ASCII characters through codegen, packaging, and storage readback.

The latest public README/status-doc refresh now also records the Phase 8 line
coverage improvement and production-audit closure: `INF-008` is resolved and
the audit passes 23/23 checks. The active development / not-production-ready
boundary remains in place.

The current security-alert remediation pass fixed CodeQL alerts #337-#338 in
Mission Control and RQCA HTML handling, refreshed Python service base-image
digests for Trivy OpenSSL alerts #330-#336, and verified the rebuilt
orchestrator image reports OpenSSL `3.0.20-1~deb12u2`.

The latest Mission Control UX lock-in adds PM clarification cards/defaults,
Live Progress status/next-action indicators, guarded local output-folder status
and open actions, VS Code launch, and follow-up mission context loading. The
running stack was not restarted during this lock-in pass; the post-restart
browser mission proof remains the next action.

---

## Active Work

### Full Whole-App Code Review Remediation (Phases 0-3 done; Phase 4 remaining)

The read-only findings report is
`docs/FULL_APP_CODE_REVIEW_FINDINGS_2026-07-05.md`; the ordered execution
plan derived from it is `docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md`
(4 phases, each grounded in an external standard or industry practice
where a genuine design decision was needed — OWASP secure-defaults
guidance for the compose/gateway hardening phase, the dry-run-by-default
pattern from Terraform/Ansible/kubectl for the destructive-script phase,
and the community-standard embedded-standalone-server pattern for
reconciling Next.js's two build modes inside Electron, including a
2024 Microsoft SmartScreen policy change that steers code signing toward
Azure Artifact Signing over an EV certificate). **Phases 0, 1, 2, and 3 are
done and verified** — see the top of this file for the full list of fixes
and verification evidence. Phase order: Phase 0 (done), Phase 1 (done),
Phase 2 (done), Phase 3 (done), Phase 4 (Electron/Windows
installer buildout — the only phase with real architecture decisions, done
last so its rebuild inherits every other phase's fixes). **Next action for
a fresh session: start Phase 4** (Electron/Windows installer buildout) — see
`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §7 for exact scope.
Three product-scope decisions in Phase 4 (§7.2 Docker-lifecycle-on-
quit behavior, §7.4 Docker Desktop/WSL2 prerequisite story, §7.7 auto-start
decision) are explicitly flagged in the plan as needing user sign-off before
implementation, not inferred defaults. See `docs/CURRENT_TODO.md`'s Active
Work Queue entry for the same tracked item.

### Mission Control UX Lock-In (implemented; restart/browser proof pending)

Implementation complete:

- PM feature-contract normalization now asks clarifying questions for
  underspecified interactive applications/games instead of immediately creating
  a launchable plan.
- Mission Control chat renders those questions as decision cards with
  recommended defaults, editable answers, and a proceed-with-defaults action.
- Mission Detail now has a Live Progress panel that distinguishes waiting,
  blocked, retrying, stale, working, and finished states with user-facing next
  actions.
- Generated Output and Build Artifacts panels show the local
  `output/<mission_id>` path, file status, Copy Path, Open Folder, and VS Code
  actions.
- Continue with PM loads prior mission summary, build artifacts, delivery
  summary, and output-folder status, then carries that context in follow-up
  mission metadata.
- generated-output artifact gating now blocks expected generated-output
  missions from completing without a durable generated output artifact.

Validation passed:

- Mission Control focused Vitest: 36/36.
- Mission Control `npm run build`.
- Mission Control `npm run lint`.
- Focused orchestrator PM/build-artifact pytest: 19/19.
- Compose full-dedicated service graph resolution.
- Docker rebuilds for `deploy-mission-control:latest` and
  `deploy-orchestrator:latest`.

Next action: after restart, run the Angular Snake browser mission and confirm
the four user-facing behaviors above in the real UI.

### Repository ZIP Import Migration (active implementation)

The current repo-intake migration is tracked in
`docs/REPO_ZIP_IMPORT_MIGRATION_PLAN.md`. The implementation has started in
Mission Control:

- Phase 1 is complete: `apps/mission-control/app/api/repo/archive.ts` provides
  safe ZIP indexing/read helpers and `archive.test.ts` covers root stripping,
  traversal rejection, subdirectory filtering, text reads, and binary detection.
- Phase 2 is complete locally: `apps/mission-control/app/api/repo/import/route.ts`
  accepts multipart ZIP uploads, validates source refs/subdirectories, indexes
  files without GitHub API calls, rejects oversized uploads, and returns ZIP
  metadata with archive truncation signals.
- Route tests now focus on ZIP intake: accepted archive, missing archive,
  non-ZIP rejection, invalid source ref, and operator-session enforcement.
- Phase 3 is complete locally: `apps/mission-control/app/api/repo/review/route.ts`
  accepts multipart ZIP review requests, requires `archive_sha256`, re-indexes
  the uploaded archive with required selected-path inclusion, reads selected file
  text from normalized ZIP paths in one pass, and returns the existing review
  artifact/source-bundle shape without GitHub API calls.
- Phase 4 is complete locally: `apps/mission-control/app/(shell)/repo/page.tsx`
  now renders a ZIP file selector, archive metadata summaries, FormData-backed
  import/review calls, and review-gate reset behavior for archive scope changes.
- Validation passed: Mission Control `npm run lint`, full `npm run test`
  (87/87), focused `npm run test -- app/api/repo` (22/22), and targeted
  Playwright repo-intake e2e.

Important boundary: repo ZIP launch still uses the approved source bundle only.
Mission index guard, repo knowledge ingestion, and PM/pod-worker repository
context loading remain the next migration phases.

### Verification & Reporting Hardening (Phase 1-3 complete; verification backlog remains)

A live "Modern Neon Pong" mission, created through the Mission Control chat
intake on 2026-06-29, reached `COMPLETE` and produced a working artifact, but
exposed three gaps that automated verification did not catch: the deliverable was
a `.js` file rather than the contracted single self-contained HTML file; non-ASCII
characters were corrupted (mojibake); and the run was mislabeled `LEGACY V1`
despite executing the Mission Flow v2 pipeline.

The full plan is `docs/archive/2026-07-03/UPDATE_PLAN_VERIFICATION_HARDENING_2026-06-29.md`. Phase 1 is
complete: 1a (artifact-format gate), 1b (per-criterion acceptance evaluation),
1c (integrity vs correctness split — artifact `verification` tagged
`verification_scope="integrity"`, equivalence report tagged
`verification_scope="correctness"`, Mission Control `EquivalenceReportPanel`
copy updated), and the follow-up false-negative fixes for prohibited extension
mentions plus extensionless artifacts. Phase 2 code is also complete:
RQCAs now attach runnable-smoke evidence, JavaScript syntax failures become real
runtime-QC failures, HTML artifacts get static structure plus inline-script
syntax smoke with honest browser-load `DRY_RUN` reporting, and authoritative
`lifecycle_engine` is emitted through the backend/API/UI path. Phase 3 code is complete and live-validated: non-ASCII artifact regression coverage,
packaging-time mojibake guard/repair, codegen / packaging / storage-readback
diagnostic trace, lifted PM clarifying-question/context truncation, and a
passing live non-ASCII mission rerun recorded at
`docs/evidence/phase3_non_ascii_smoke_latest.json`. Focused backend tests,
docs validation, Mission Control tsc, standard live smoke, and live non-ASCII smoke pass.
Remaining outside Phase 3: Pong-style UI artifact rerun for the broader verification backlog.

### Protocol Bus Program (4 stages) — Stage 1 producers code-complete; live validation pending

The full bus program is documented in `PROTOCOL_BUS_PROGRAM_ROADMAP.md` as four
staged initiatives: Stage 1 PBLA (`docs/archive/2026-07-03/PROTOCOL_BUS_LANE_ACTIVATION_PLAN.md`,
producers/telemetry, **PBLA-00..04 implemented and unit-tested; live six-lane
validation pending**), Stage 2 EDCP (`EDCP_PHASE_PLAN.md`,
consumers + control-flow inversion, reactivated from archive; EDCP-01 complete,
EDCP-02 pending), Stage 3 Agent Runtime Split (`AGENT_RUNTIME_SPLIT_PLAN.md`,
stub), and Stage 4 Semantic Bus (`SEMANTIC_BUS_PLAN.md`, stub). Stages must land
in order; PBLA only makes lanes observable, EDCP makes them load-bearing.

The PBLA plan is fully specified as phases PBLA-00 through PBLA-05 and has been
validated end-to-end against current source (insertion points, payload bounds,
agent-id validity, helper signatures, and in-scope imports all checked).
**All five PBLA code phases are implemented and unit-tested** — the four dark
lanes now have live producers: **PBLA-00** (shared emission-discriminator
contract, `protocol_bus_emissions.py`), **PBLA-01** (Delta in `phases_build.py`,
inside the `MISSION_POD_AUDIT_COMPLETE` guard), **PBLA-02** (Omega in
`phases_delivery.py`, after `delivery_summary`), **PBLA-03** (Beta in
`phases_runtime.py` `_prepare_fusion`, codegen success path, with
`logicnode_id`/`confidence_score` synthesized + clamped), and **PBLA-04** (Rho in
`llm_delegation/providers.py` `_post_with_retry` 429 branch, bus config via
`load_settings()`, sender `AGENT-03-BROKER`). Emission contract tests +
Delta/Omega/Beta/Rho helper tests pass; the full mission_flow_v2 and
llm_delegation suites pass (150+ combined); ruff clean.

**Live validation ran on 2026-06-30 — 20 missions through the real Mission
Control chat UI** (one per language specialist + one modernize/debug-repair
mission), each going through the PM Agent's actual clarification dialogue. Full
results, code review, and recommendations: `FIRST_FULL_SYSTEM_RUN_FINDINGS_2026-06-30.md`
(repo root); the full chronological session narrative is
`MISSION_TESTS_SESSION_LOG_2026-06-30.md` (repo root, read this one first if
picking up this work cold). Headline results:

- **20/20 missions reached `COMPLETE`.** Alpha, Sigma, Delta, Omega all fired
  correctly with zero DLQ writes. Rho confirmed via a direct producer smoke
  test (real rate-limit traffic wasn't hit organically).
- **Real bug found + fixed + unit-tested + committed (`4445b6b`):**
  `generate_pod_audit_verdict` lower-cased `pod_name` before matching
  mixed-case `_POD_AUDIT_AGENTS` keys, so every non-Pod-A mission's audit (and
  its PBLA-01 Delta emission) silently misrouted to `AGENT-13-PODA-AUDIT`.
  Fixed via a case-insensitive lookup; regression test covers all 4 pods.
- **Real bug found, fixed, and committed (`07883d7`): Beta (PBLA-03) never
  fired across all 20 missions.** Root cause confirmed — but the original
  diagnosis above named the wrong function. `generated_output` is actually set
  in `_prepare_specialist_plan` (`phases_build.py`), not
  `_prepare_specialist_assignment` — a different, later function in the same
  file, confirmed by tracing the actual `lifecycle.py` state-machine call
  order (`pod_assigned → _prepare_specialist_assignment → specialist_assigned
  → _prepare_specialist_plan`). The fix adds the Beta emission there. The
  original `_prepare_fusion` (`phases_runtime.py`) call was **not** removed —
  it remains the legitimate fallback-path emission for missions whose first
  codegen attempt didn't yield usable output; the shared
  `mission_has_generated_output` guard keeps the two call sites mutually
  exclusive by construction, so no new idempotency tracking was needed.
- **2 of 20 missions (C, R) generated the wrong language entirely** (both
  produced Python that simulates the target language instead of real C/R
  source) and still reached `COMPLETE`. **Fixed and committed (`a63dfaf`)** —
  but the original diagnosis above was also wrong: a required check
  (`_check_language_alignment`) already existed. The real gap is that it
  compares `generated_output["language"]` (self-reported by the same LLM call
  that wrote the code) against the requested language, so a specialist that
  silently substitutes Python can still label its output correctly and the
  check can never catch it. The new `_check_language_content_signature`
  inspects the actual code text for unambiguous Python tells, scoped to target
  languages least likely to be confused with Python (c, cpp, r, go, rust,
  shell) — verified against the real C/R battery artifacts on disk (correctly
  fails) and real Go/Rust/C++ artifacts (correctly passes, no false positive).
- **Also fixed and committed (`b70d711`), beyond the original findings scope:**
  `AGENT-08-COMPLIANCE`'s activation was a literal `"COMPLIANCE"` keyword
  substring match that essentially never fired for ordinary prompts (findings
  §6.3). Per the user's explicit choice among 3 presented options, Compliance
  now fires unconditionally at delivery like Security/VC/Tester, via a new
  `generate_compliance_assessment` function and `MISSION_COMPLIANCE_ASSESSMENT_COMPLETE`
  event.
- PBLA-05 (operations-snapshot lane surfacing) remains optional/undone.
- **All four fixes above passed the full `tests/services/` suite** (1311
  passed, 5 skipped, 0 failed) and ruff on every touched file, run after each
  commit.

**Environment note:** after the battery, `stop_app.bat` →
`scripts/force_stop.py` → `make down` ran `docker compose down -v`, which
deleted the `postgres-data`/`redis-data` volumes (mission/chain-trace DB gone;
generated code artifacts survived — `output/` is a host bind-mount, not a
volume). A live-restart cascade also surfaced a Postgres credential mismatch
and an `api-gateway` internal-auth key that resolves empty at runtime.
**Both now look resolved** after rebuilding all images (correct two-file
compose form) and bringing the stack up fresh: `db_ready: true` with no
`FATAL` auth errors (Finding 3), and a clean `404` instead of the old `503
gateway internal auth is not configured` when fetching build-artifacts for an
old mission ID (Finding 4 — strong evidence, not yet proven via a fresh live
mission). Full remediation plan: `docs/archive/2026-07-03/STACK_REMEDIATION_PLAN_2026-07-01.md`.
See "Findings Remediation (Phases 0-4)" below for the full current state.

#### Stage 1 — Protocol Bus Lane Activation (PBLA)

A standalone initiative, fully specified in
`docs/archive/2026-07-03/PROTOCOL_BUS_LANE_ACTIVATION_PLAN.md` and tracked in `CURRENT_TODO.md`. The
Protocol Bus is fully built, but a repo-wide producer trace confirms only two of
six lanes have live callers in the mission pipeline: Alpha (`phases_build.py`)
and Sigma (`knowledge_lake.broadcast_knowledge_ready` from `phases_intake.py`).
PBLA adds the four missing producers — Delta, Omega, Beta, Rho — following the
proven Alpha/Sigma fire-and-forget pattern (private `_send_<lane>_<event>`
helper, local `send_*` import, `asyncio.to_thread` dispatch, swallow-and-log so
a bus outage never blocks a mission). No schema changes, no new infrastructure.
Independent of EDCP; recommended before it so all six lanes carry real traffic
when EDCP starts inverting control flow onto the bus. Start with PBLA-01 (Delta)
— lowest risk, insertion point confirmed.

---

## Latest Completed Work

### CI restored and pass-3 review (2026-08-19)

Re-reviewed the app against `main` and a live full-dedicated stack, then rebuilt.
`docs/reviews/theFactory_Deep_Code_Review_2026-08-18.md` now carries a **Pass 3**
section; every pass-2 disposition (N1–N4, C4) was re-derived from source, a
running stack, or mutation rather than taken from the disposition table, and all
of them held.

**What was actually broken was the checking, not the app.** CI had been red on
`main` for five consecutive pushes; Weekly Qualification for every run since at
least 2026-08-03. A local `pytest` run showed none of it.

- CI: two Playwright tests still asserted the pre-SOW repo flow (`/repo` now
  reads "Draft SOW with PM" and hands off to `/chat?fromRepo=1`). Because E2E
  runs *before* `Test with Coverage` in the same job, the 80% floors added
  2026-08-17 **never executed on `main`** during that window. Both run and pass
  now.
- Qualification: three faults in series, each hidden by the one before —
  missing TLS certs (postgres exited ~0.5s after start, reported as
  "unhealthy"); a stack without neo4j/minio/milvus while their `*_ENABLED` flags
  were true, making orchestrator `/readyz` unsatisfiable; and
  `dedicated_agent_canary_rollout.py` sending no API credential, so every
  mission creation was a 401.
- New shared scripts: `scripts/write_ci_env.sh` (CI `.env` recipe, previously
  inlined in `ci.yml`, now shared so the two workflows cannot drift) and
  `scripts/wait_for_stack_ready.sh` (polls gateway **and** orchestrator
  `/readyz`, dumps state on timeout).

Also fixed: `phases_runtime` read `rqca_enforcement_enabled` three ways, two via
`bool(getattr(...))` (`bool("false")` is `True`) on blocking paths; a red
documentation gate; and a missing over-trigger control test for the
fallback→ADVISORY rule.

Work-queue item 11 closed with live full-dedicated evidence: the orchestrator has
no `docker.sock`, `sandbox-runner` holds it, and execution through it returns
exit 0 with real stdout for a valid file and exit 1 with a real `SyntaxError` for
a broken one.

Open decision, not a defect: `ADVISORY` does not block, so an LLM outage still
produces a `COMPLETE` mission — now labelled `deployment_safe: False` rather than
falsely green.

Stack rebuilt after these changes: 56 containers, full-dedicated, and the running
orchestrator image verified to contain the `_setting_bool` fix.

### PM SOW factory plan filed (2026-08-17) — docs only

`docs/PM_SOW_FACTORY_PLAN_2026-08-17.md` is the current initiative. Research
bar: ISO/IEC/IEEE 29148-style verifiable acceptance, Cone of Uncertainty
range estimates, LLM FinOps mission-level spend cap. §6 lists the new test
modules that must ship with each slice. **No application code in this
commit.**

### Honesty gates, Gemini 3.7, tests-as-QC (2026-08-16/17)

Merged to `main` as PR #460 (`0b6ee4c`). Commits `2544eac`, `4f94ba0`,
`8d753d7`, `06bb923`. Full-dedicated stack rebuilt; orchestrator image
contains `_select_sandbox_command` and the tighter classifiers. See the
2026-08-16/17 section at the top of this file and
`docs/CURRENT_TODO.md` Current Status.

### Full Whole-App Remediation Plan Phase 3 (2026-07-06): documentation accuracy

Executed `docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §6, closing findings
#15/#28. `docs/METRICS_SOURCE_MODULES.md` (rewritten 2026-07-03) omitted
four entire source modules, not just the four metric names the finding
headline named: `services/orchestrator/orchestrator/llm_delegation/metrics.py`,
`services/pod-worker/pod_worker/main.py`,
`services/audit-worker/audit_worker/main.py`, and
`services/agent-runtime/agent_runtime/main.py` had no coverage at all, even
though `pod_worker_task_latency_seconds`, `agent_runtime_task_latency_seconds`,
`audit_worker_task_latency_seconds`, and `factory_llm_tokens_total` were
already live in real alert rules
(`deploy/monitoring/prometheus/rules/thefactory-alerts.yml`) and Grafana
dashboards. Added complete, source-verified metric tables for all four
modules rather than patching in just the four named metrics — matching this
doc's own stated "verified against source" standard — bringing 23 additional
real metrics under documentation (e.g. `pod_worker_tasks_processed_total`,
`agent_runtime_circuit_open_total`, `factory_llm_estimated_cost_usd_total`,
`factory_llm_requests_total`). Also fixed the stale casing mismatch (finding
#28): `docs/METRICS_SOURCE_MODULES.md:19`'s `factory_missions_active` label
values and `orchestrator_metrics.py:57`'s comment both said lowercase
`queued`/`running`/`verified`; the real `_ACTIVE_GAUGE_STATES` set
(`orchestrator_metrics.py:79`) and the `MissionStuckInRunning` alert query
both use uppercase — fixed both to `QUEUED`/`RUNNING`/`VERIFIED`
(comment-only change in the `.py` file, no behavior difference). Verified:
`scripts/validate_documentation.py` passes (76 metadata files, 119 link
files, 17 docstring files, 1 migration guide, 3 architecture diagram sets),
`ruff check` clean on the one touched Python file. Documentation-only phase
— no test suite run or Docker rebuild needed, matching the plan's own §6
exit criteria. Next: Phase 4 (Electron/Windows installer buildout).

### Full Whole-App Remediation Plan Phase 2 (2026-07-06): frontend UI correctness/accessibility

Executed `docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §5, closing findings
#3/#11/#12/#13/#14/#21/#22 plus the `global-search.tsx` dead-code cleanup
(CSP `unsafe-inline` explicitly deferred to Phase 4 per the plan). See the
top of this file ("If you are picking this up cold") for the full per-item
list. Two findings needed a genuine decision rather than a mechanical fix,
both resolved with explicit user sign-off: Alerts persistence required new
backend surface (a Redis-backed ack overlay plus a new
`POST /internal/operations/alerts/{alert_id}/state` endpoint, since the
alerts have no incident-record table — they're recomputed fresh from live
health signals on every request) and chat session retention (a time-based
30-day expiry alongside the existing 30-session count cap, rather than
building new server-side encrypted storage). The guided-tour keyboard-trap
fix was verified live in a browser (`document.activeElement` confirmed
receiving focus, Escape correctly dismissed and restored prior focus) —
previously the card had `tabIndex={-1}` with no `.focus()` call, so its
keyboard handler never received a single event. Verified: full Mission
Control Vitest suite (113 tests), `tsc --noEmit`, `npm run build`, full
backend suite, `ruff check .` — all clean. Live-data flows (the actual
Alerts acknowledge round-trip, the fast-navigation stale-response race)
were not exercised end-to-end since the backend stack wasn't running during
this pass — noted explicitly rather than claimed as verified. Next: Phase 3
(documentation accuracy).

### Full Whole-App Remediation Plan Phase 1 (2026-07-06): script/tooling safety guardrails

Executed `docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §4, closing findings
#6/#7/#8/#9/#10/#19/#20/#24/#25/#27/#29. See the top of this file ("If you
are picking this up cold") for the full per-item list. Highlights: every
destructive script now defaults to a safe preview requiring an explicit
`--execute`/`-Execute`/`-Yes` flag to mutate anything (DR drill, both
qualification scripts, git-history-scrub, Postgres restore); CI's
`qualification.yml` explicitly passes `--execute` since that job's stack is
disposable; `normalize_document_headers.py` had **zero** safety gate at
all — discovered mid-fix when a stray invocation clobbered 64 docs' headers
(reverted with explicit user sign-off, then fixed with a `--execute` gate
plus atomic writes); `force_stop.py` now detects condensed-vs-full-dedicated
topology via `docker ps` before choosing the teardown form; found and fixed
`operator_route_auth_matrix_qualification.py`'s `_load_env_file()`
unconditionally overwriting `os.environ` from `.env` at import time — the
actual root cause of the "pre-existing, unrelated" test flake
(`test_prompt_guard_mode_defaults_to_block`) noted as left-untouched at the
end of Phase 0; the full backend suite is now 100% clean (0 failures).
Verified: full suite, `ruff check .`, `scripts/validate_documentation.py`,
all three compose profile forms resolve, and every changed script's
dry-run/refuse path exercised directly. Next: Phase 2 (frontend UI
correctness/accessibility).

### Full Whole-App Remediation Plan Phase 0 (2026-07-05): production runtime defaults hardened

Executed `docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §3, closing findings
#1/#2/#18/#23/#26. See the top of this file ("If you are picking this up
cold") for the full per-item list and verification evidence (full backend
suite, `ruff check .`, `docker compose config` merge re-verification for
both dev and prod overlays, and in-container guard verification against the
rebuilt `deploy-orchestrator`/`deploy-api-gateway` images). One pre-existing,
unrelated test flake (`test_prompt_guard_mode_defaults_to_block`, an
order-dependent full-suite-only failure) was confirmed identical on the
pre-Phase-0 baseline at the time — **later root-caused and fixed during
Phase 1** (see above), not left permanently unaddressed.

### Full Whole-App Remediation Plan (2026-07-05): 4-phase ordered plan, validated against external standards, execution not started

`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` turns the findings below into
an ordered execution sequence. Each phase cites the findings it closes and,
for genuine design decisions, the external standard consulted — this is a
sequencing/justification document only, no implementation.

- **Phase 0 — harden production runtime defaults** (findings #1/#2/#18/#23/
  #26): `RQCA_ENFORCEMENT_ENABLED` compose default, MinIO default
  credentials, `GATEWAY_ADMIN_BYPASS` warn-vs-fail-fast inconsistency,
  hardcoded `CORS_ALLOW_ORIGINS`, agent-runtime weak default secret.
  Grounded in [OWASP Top 10:2025 A02 Security Misconfiguration](https://owasp.org/Top10/2025/A02_2025-Security_Misconfiguration/)
  and this codebase's own existing fail-fast precedent (the adjacent
  CORS-wildcard check already in `api_gateway/main.py`).
- **Phase 1 — script/tooling safety guardrails** (findings #6/#7/#8/#9/#10/
  #19/#20/#24/#25/#27/#29): inverts every destructive script to
  dry-run-by-default, following the Terraform/Ansible/`kubectl --dry-run`
  pattern; the git-history-scrub fix aligns with `git-filter-repo`'s own
  fresh-clone safety model.
- **Phase 2 — frontend UI correctness/accessibility** (findings #3/#11/#12/
  #13/#14/#21/#22 plus CSP `unsafe-inline` and `global-search.tsx`
  dead-code): straightforward, no architecture decisions; the CSP
  nonce-vs-`unsafe-inline` trade-off is flagged as best resolved together
  with Phase 4, once dynamic rendering is required anyway.
- **Phase 3 — documentation accuracy** (findings #15/#28).
- **Phase 4 — Electron/Windows installer buildout** (findings #4/#5/#16/
  #17 plus the §8 gap list), last, since it's the only phase with real
  architecture decisions and its rebuild should inherit every earlier
  phase's fixes. Core decision: replace static export with the same
  `output: 'standalone'` Next.js server the Docker/web-app path already
  runs, launched as an Electron-main-process child process — the
  community-standard pattern for this exact Next.js/Electron problem
  ([DoltHub](https://www.dolthub.com/blog/2024-09-11-building-an-electron-app-with-nextjs/)),
  resolving the build-mode split and the broken-API-routes finding in one
  change. Code signing: Azure Artifact Signing over an EV certificate,
  since a 2024 Microsoft SmartScreen policy change means EV no longer
  bypasses the warning any better than OV
  ([Microsoft Learn](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)).
  Three sub-decisions explicitly flagged for user sign-off rather than an
  assumed default: Docker-lifecycle-on-quit behavior, the Docker
  Desktop/WSL2 prerequisite story, and an auto-start decision.
- Full reference list (11 external sources) in the plan doc's §10.
- **Not done in this pass:** no implementation. Next action: execute
  Phase 0 — see "Full Whole-App Code Review Remediation" under Active Work
  above.

### Full Whole-App Code Review (2026-07-05): read-only, five slices, ~30 findings, remediation plan pending

A full, read-only code review of the entire application, requested after an
initial Electron/Windows-only review plan was expanded to cover "every part
of the app." Explicit user instruction: **findings-only, don't fix anything
as you go**, so a single ordered upgrade plan can be written afterward as a
separate step. Full report: `docs/FULL_APP_CODE_REVIEW_FINDINGS_2026-07-05.md`.

- **Established ground truth first:** the app currently runs as a web app —
  `start_app.bat` starts the Docker Compose backend, then opens a plain
  Next.js standalone server in the default browser — not as a packaged
  Electron app. The Electron build is a separate, parallel path.
- **Slice A — Mission Control frontend UI:** 13 findings. Most notable:
  Alerts page "Acknowledge"/"Mark Resolved" only mutate local React state
  with no API call (reverts on refresh, misleads operators); mission/detail/
  artifact data fetches have no stale-response guard (wrong mission's data
  can render under a new mission's header after fast navigation); a literal
  `✕` renders as 6 raw characters instead of "✕" in mission detail
  (unquoted JSX text); non-semantic clickable `<div>`s with no keyboard
  access in two places; the guided-tour dialog never calls `.focus()`. No
  XSS vector found anywhere (no `dangerouslySetInnerHTML` in scope).
- **Slice B — Electron/Windows packaging:** the single most architecturally
  significant finding of the whole review — **the packaged Electron app's
  14 `app/api/*` routes (vault, session, review/approve, gateway proxy,
  etc.) cannot function at all**, because Next.js static export (required
  for the Electron build) is incompatible with dynamic App Router routes;
  `scripts/build-electron.mjs` physically renames `app/api` out of the way
  before building, proving the authors already know this. Also: zero
  Docker-lifecycle code anywhere in the Electron main process (the Docker
  check is cosmetic — a non-blocking dialog, window loads regardless);
  release artifacts are unsigned (no `CSC_LINK`/cert anywhere); NSIS has no
  dependency checks and no custom install/uninstall scripts;
  `deleteAppDataOnUninstall` doesn't touch the real vault at
  `~/.thefactory/vault.json`. See §8 of the findings doc for the 7-point gap
  list on what a real one-click installer needs.
- **Slice C — `services/agent-runtime/`:** clean overall (real circuit
  breaker, bounded retry/backoff, correct consumer-group ack semantics).
  One finding: `SERVICE_API_KEY` defaults to the well-known literal
  `"worker-key"` if unset.
- **Slice D — Deploy/infra/CI:** most notable — `deploy/docker-compose.
  yaml:326` sets `RQCA_ENFORCEMENT_ENABLED: ${RQCA_ENFORCEMENT_ENABLED:
  -false}`, silently reverting this session's own hardened code-level
  default (`true`) back to `false` in every profile including production,
  confirmed via `docker compose config` merge; the production overlay never
  overrides MinIO credentials either, falling back to `minioadmin`/
  `minioadmin123`. Also: `GATEWAY_ADMIN_BYPASS=true` in prod only warns
  instead of failing fast like the adjacent CORS-wildcard check;
  `docs/METRICS_SOURCE_MODULES.md` (rewritten in the prior documentation
  audit) omits 4 real in-use metrics. Dockerfile hygiene and CI security
  scanning (pip-audit/bandit/Trivy/gitleaks) both confirmed clean.
- **Slice E — `scripts/` (58 scripts) and `Makefile`:** most notable — a
  duplicate `demo:` Makefile target silently shadows the intended one; the
  real (non-dry-run) DR drill and two qualification scripts default to
  destructive live-container/auth mutation with no confirmation gate; the
  git-history-scrub script unconditionally rewrites history with no
  dry-run/backup; `OPERATIONS_RUNBOOK.md`'s own recovery steps violate its
  own compose-file-pairing warning. ~25 scripts reviewed with no material
  findings; no SQL injection or `shell=True` command-injection found
  anywhere.
- Four background review agents (one per slice A/B/D/E) ran in parallel,
  each explicitly instructed read-only; Slice C was a direct 3-file
  self-review. All four agents returned substantive, non-placeholder
  findings on this run.
- `scripts/validate_documentation.py` passes with the new findings doc
  included.

### Documentation Audit and Reduction (2026-07-03): fictional docs deleted, license/classification errors fixed, one real code bug found

A full inventory-and-accuracy audit of theFactory's documentation, requested
to reduce the doc set to what a production application should ship and
ensure the survivors reflect current code. Two passes: an initial
inventory/classification/reduction pass, then a targeted verification pass
over the ~40 docs not deeply checked in the first pass.

- **Inventory:** 105 "active" docs (89 under `docs/`, 16 root/app/GitHub-
  template files) plus 212 already-segregated historical files under
  `docs/archive/`/`docs/evidence/`.
- **Deleted 3 docs with no salvageable content** — they described systems
  that were never implemented: `EQUIVALENCE_VERIFIER.md` (a fictional
  `EquivalenceReport`/3-plane AIM-comparison system; the real
  `equivalence_verifier.py` is a deterministic per-check contract
  validator), `IS_AGENT.md` (a fictional "Integration Specialist" agent
  class; the real `is_agent.py` seeds Knowledge Lake bootstrap docs),
  `PORT_COORDINATOR_AND_LOGICNODE_SCHEMA.md` (a fictional Redis ephemeral
  port allocator; the real `port_coordinator.py` orchestrates PORT-mission
  two-phase extraction — and its LogicNode-schema half duplicated content
  already correctly superseded by `LOGICNODE_SCHEMA.md`). Also dropped
  `diagrams/ENTERPRISE_ARCHITECTURE_DIAGRAMS.md` (redundant with
  `ARCHITECTURE_DIAGRAMS.md`, with unverified claims). The real
  `equivalence_verifier.py`/`is_agent.py`/`port_coordinator.py` modules are
  now documented accurately as new sections in `SUPPORTING_MODULES.md`.
- **Archived 8 completed, point-in-time plans/incident reports** to
  `docs/archive/2026-07-03/`: `AUDIT_PLAN.md`, the 2026-06-30 findings/
  session-log pair, `PROTOCOL_BUS_LANE_ACTIVATION_PLAN.md` (PBLA Stage 1,
  now code-complete), `PROTOCOL_BUS_MISSION_BATTERY_PLAN.md`,
  `UPDATE_PLAN_VERIFICATION_HARDENING_2026-06-29.md`,
  `STACK_REMEDIATION_PLAN_2026-07-01.md`,
  `AGENT_PROTOCOL_BUS_DATA_SYSTEMS_PLAN.md`.
- **Pruned this file and `CURRENT_TODO.md`** — both had accumulated months
  of dated "Latest/Recently Completed" entries (1504 and 1120 lines).
  Trimmed to current status plus the most recent review sweep; older
  entries moved to `docs/archive/2026-07-03/{HANDOFF_CURRENT,CURRENT_TODO}_
  OLDER_HISTORY.md`.
- **Critical: `LICENSE_STRATEGY.md` claimed the repo was MIT-licensed**,
  quoting MIT text and describing a forward-looking "open-core" plan built
  on that premise. The real root `LICENSE` was at the time a **Dual AGPL-3.0/Commercial** (subsequently transitioned to full open-source MIT on 2026-10-26)
  license with a patent notice covering the core architecture, and a CLA
  that is **already mandatory today** (not "may be added later" as the doc
  claimed). Rewrote the doc from the real `LICENSE` file, and fixed the
  README license badge, which was also wrong (said MIT, linked to the earlier
  dual-license file).
- **Critical: `DATA_CLASSIFICATION_POLICY.md` described a fictional 4-tier
  `PUBLIC`/`INTERNAL`/`CONFIDENTIAL`/`RESTRICTED` taxonomy** with an
  elaborate retention/access-control matrix, none of which exists in code.
  Rewrote grounded in the real `DataClassification` enum
  (`TIER_0_PUBLIC`/`TIER_1_INTERNAL`/`TIER_2_SENSITIVE`/`TIER_3_REGULATED`)
  and its actual (much thinner) enforcement — a single binary
  regulated-vs-not gate in `security_compliance.py`, not a four-tier
  handling framework.
- **7 more docs substantially rewritten** after a verification pass found
  they described entire class-based APIs, config keys, and exception types
  that don't exist, while omitting the real (differently-designed) modules:
  `AGENT_SCALING_AND_HEARTBEAT.md` (no `AgentScaler`/`HeartbeatService`
  classes — both real modules are function-based), `LLM_DELEGATION.md` (no
  `LLMDelegator`/`PROVIDER_REGISTRY`/Ollama offline mode — the real package
  is 12 flat function-based modules with a real circuit breaker in
  `health.py`), `PROMPT_REGISTRY_AND_ASSETS.md` (no `PromptRegistry`
  class — real assets are flat `{prompt_id}.v{N}.json` files with a real
  SHA-256 integrity-manifest feature the old doc omitted entirely),
  `LLM_SAFETY_AND_DOCUMENT_PARSER.md` (no `LLMSafetyFilter`/
  `LocalOnlyViolation` — omitted the real `shared_runtime/prompt_guard.py`/
  `pii_guard.py` it was supposed to document), `METRICS_SOURCE_MODULES.md`
  and `OBSERVABILITY_STACK.md` (documented ~30 metric and 6 alert names
  that would return zero results against real Prometheus/Grafana — e.g.
  `GatewayDown`/`HighErrorRate` instead of the real `ApiGatewayDown`/
  `ApiGateway5xxRateHigh`), `DEPENDENCY_ABSORPTION_DOCTRINE.md` (added a
  "Current Implementation Status" section distinguishing the real 6-outcome
  classifier from the doc's aspirational 7-step decision hierarchy and
  Shadow Equivalence Mode, since most of this doc is intentionally
  forward-looking policy, not a description of shipped behavior).
- **Several minor fixes**: `SENSITIVE_CODE_HANDLING_POLICY.md`'s fictional
  `pii_guard.py` tier-branching and LLM-routing-override claims;
  `COMPLIANCE_EVIDENCE_MAPPING.md`'s nonexistent `deploy/redis/certs/*`
  path; `LOCAL_FIRST_COMPLIANCE_PLAN.md`'s three already-shipped items
  still marked "Outstanding" (`shared_runtime/atomic_io.py`,
  `shared_runtime/errors.py`, Electron crash handling); `SETTINGS_
  REFERENCE.md`'s 3 undocumented settings fields;
  `KNOWLEDGE_LAKE_AND_EMBEDDINGS.md`'s `index_documentation()` dead-code
  claim; `DEPLOYMENT_DR_PLAYBOOK.md`'s internal check-count inconsistency
  (said 17 in one place, 13 in another; the real count is 23, matching the
  README badge); `dr_validation_runbook.md`'s RTO/MTTR conflation (15 min
  vs. the canonical 30 min), missing compose-file pairing flags (the exact
  `docker compose down -v` gotcha documented in project history), and a
  stale all-"NOT RUN" drill schedule; `dedicated_agent_canary_runbook.md`'s
  outdated compose profile invocation.
- **One real code bug found incidentally during the audit, not a doc fix:**
  the api-gateway's `_build_sensitive_input_scan` handler tagged
  sensitive-input missions with the invented string `"TIER_2_RESTRICTED"`,
  which never matched the orchestrator's real `DataClassification` enum
  value (`"TIER_2_SENSITIVE"`). This didn't crash anything (a different,
  defensively-guarded metadata key is what `storage_missions.py` actually
  parses into the enum), but `security_compliance.py`'s classification-
  based checks silently never recognized an api-gateway-tagged mission as
  anything but unclassified. Fixed to write `"TIER_2_SENSITIVE"` directly,
  with a regression test proving the mismatch via `git stash` and a
  cross-service consistency assertion (`DataClassification(value)` must
  not raise).
- Ran `scripts/validate_documentation.py` after every batch of changes —
  passing throughout. Full backend suite re-run after the code-bug fix:
  1348 passed, 5 skipped. `ruff check` clean. `api-gateway` Docker image
  rebuilt and the fix verified inside the container.

### Mission Control API Routes Review (2026-07-03): vault and gateway proxy had zero authentication

A security review of the Mission Control frontend's Next.js API routes
(`apps/mission-control/app/api/`, ~6.1k lines including `lib/server/`) — the
final "everything else" slice of the systematic backend review effort. Two
parallel finder passes covered the whole slice (local/repo/gateway routes,
and vault/session/review/operator/pm/builder routes + `lib/server/`); one
sub-agent needed relaunching after an initial premature/placeholder result.

- **Critical, confirmed by two independent passes: vault CRUD routes had
  zero authentication.** `GET`/`POST`/`DELETE /api/vault`
  (`vault/route.ts`) and `POST /api/vault/test` (`vault/test/route.ts`)
  imported only the vault storage functions — never
  `isAuthorizedVaultRequest` (defined in `vault/auth.ts`, which correctly
  supports either a timing-safe `x-vault-admin-key` header compare or an
  operator session) or `requireOperatorRequestSession`. `isAuthorizedVaultRequest`
  is unit-tested in `auth.test.ts` but was dead code — never wired into any
  route handler. Any unauthenticated local caller could: list every vault
  slot (`GET`), overwrite any secret including `OPERATOR-API-KEY` with an
  attacker-controlled value (`POST`), delete any secret outright (`DELETE`),
  or probe whether a slot was populated and get back its format-validity
  verdict without ever unlocking the app (`test`). Fixed by wiring
  `isAuthorizedVaultRequest` into all four handlers, returning 401 when
  unauthorized.
- **Critical: the gateway catch-all proxy had no operator-session gate at
  all.** `/api/gateway/[...path]` (`gateway/[...path]/route.ts`) is the path
  the browser client uses for nearly all backend traffic (mission creation,
  every `/v1/*` and `/internal/*` call) — unlike every sibling privileged
  route (`local/open-vscode`, `local/open-output-folder`,
  `local/output-folder-status`, `repo/import`, `repo/review`, all of which
  call `requireOperatorRequestSession` as their first line), this route
  never checked the caller's session at all. It injects the
  operator/internal API key itself from the vault regardless of caller
  identity, so any request reaching the Next.js server — not just requests
  from within the unlocked app UI — could act with that privilege,
  including auto-injecting live Gemini/OpenAI/Anthropic provider keys into
  mission-creation payloads. Fixed by adding the same
  `requireOperatorRequestSession` gate used by every sibling route, as the
  first statement in the shared `proxy()` handler.
- **Investigated and judged consistent with established design, not fixed
  as anomalies:** `operator/mission-state`, `pm/feature-contract`,
  `review/approve`, and `review/verify` all resolve to a single shared
  privileged backend credential (vault `OPERATOR-API-KEY` or the
  server-wide `INTERNAL_SERVICE_API_KEY`) after passing the operator-session
  gate, rather than forwarding any per-caller credential — but this matches
  this app's single-operator-role session model consistently across every
  privileged route, not a deviation isolated to these four; treating it as
  a bug would require a larger multi-operator authorization redesign, not a
  targeted patch. The `MISSION_CONTROL_BYPASS_AUTH`/`OPERATOR_SESSION_BYPASS`
  dev-bypass flags are explicit opt-in env vars with no default-on path,
  matching the same accepted pattern as `GATEWAY_ADMIN_BYPASS` on the
  backend side. `builder/review`'s file-content embedding into responses is
  constrained to a hardcoded root list (no path traversal) and gated by the
  operator session; a preexisting-secret-in-repo hygiene concern, not a
  logic bug in the route itself. ZIP archive handling (`repo/archive.ts`)
  was independently re-verified as correctly hardened against zip-slip and
  decompression bombs (bounded entry count, bounded total/per-file bytes,
  in-memory streaming with no filesystem extraction target to traverse
  into) — the prior "Harden repo ZIP import flow" fix holds up under this
  pass. `open-vscode/route.ts`'s `cmd.exe` command-string construction is a
  code smell (manual quote-escaping rather than argv-array passing used
  everywhere else) but not currently exploitable, since the only path
  reaching it is validated against a strict `mission-\w+` regex upstream —
  flagged for future hardening if that validation is ever loosened, not
  patched in this pass.
- Confirmed after fixing: grepped every `route.ts` in the API surface for
  the auth-check call; only `session/unlock` and `session/logout` lack one,
  which is correct by design (unlock is the auth entry point itself; logout
  must be callable to clear a session without first requiring one).
- Every fix has a regression test independently proven to fail against the
  pre-fix code via `git stash`. Frontend suite: 104 passed (20 test files).
  `tsc --noEmit` clean.

### shared_runtime Review (2026-07-03): artifact re-verification gap and diagnostic-bundle secret leak

A security/correctness review of `shared_runtime/` (~1.7k lines: `agent_auth.py`,
`agent_keys.py`, `crypto_keystore.py`, `crypto_signing.py`, `prompt_guard.py`,
`pii_guard.py`, `atomic_io.py`, `protocol.py`, `errors.py`,
`logging_config.py`, `__init__.py`) — the shared security library imported
by every backend service (orchestrator, api-gateway, pod-worker). Two
parallel finder passes covered the whole slice.

- **Fixed an artifact re-verification gap.** `get_build_artifact`
  (`orchestrator/routes/internal.py`) only recomputed an artifact's
  `verified` flag from a real cryptographic check when a `signature_record`
  was present in the stored record. `build_artifacts.py` sets
  `verification["verified"] = True` unconditionally at build time and only
  *adds* a `signature_record` if signing succeeds — a broad `except
  Exception` swallows signing failures (keystore unavailable, disk full,
  etc.) with just a log line. For any artifact that was never signed, the
  `verified: true` flag was therefore a write-time-only assertion, never
  independently re-checked against the artifact's currently stored bytes —
  a corrupted or tampered `artifact_text` would report `verified: true`
  forever. Fixed by adding a fallback branch: when no signature exists but
  a `artifact_digest_sha256`/`bundle_digest_sha256` was recorded, re-hash
  the currently stored `artifact_text` and compare via
  `hmac.compare_digest`, exactly mirroring the signature-verification
  branch's re-check-at-read-time behavior.
- **Fixed a diagnostic-bundle secret leak.** `MaintenanceManager.create_diagnostic_bundle`
  (`system_maintenance.py`) sanitized environment variables for
  `POST /internal/maintenance/diagnostics` bundles by excluding only names
  containing `_KEY`/`_SECRET`/`_PASSWORD` — real vars shipped in this
  repo's own `.env.example` (`VAULT_TOKEN`, `VAULT_ROLE_ID`) carried no
  matching substring and were included verbatim, and connection-string vars
  (`POSTGRES_URL`, `REDIS_URL`, `LANGGRAPH_CHECKPOINTER_POSTGRES_URL`) embed
  a plaintext password in the URL's userinfo segment regardless of the var
  name (`postgresql://postgres:CHANGE_ME_...@postgres:5432/...`). Fixed by
  expanding the name-based denylist (`_TOKEN`, `_CREDENTIAL`, `_ROLE_ID`
  added) and adding value-level regex redaction of any `scheme://user:pass@`
  userinfo segment, applied to every retained env var regardless of name.
- **Investigated and refuted / deferred as accepted design tradeoffs:**
  RIR-module signature verification failures are explicitly documented as
  "best effort" and non-fatal (`phases_runtime.py`'s
  `_verify_rir_module_signatures`, `pod_worker/refined_ir.py`'s
  `write_refined_ir_module`) — logged but never block the mission; this
  looks intentional given the docstring's own framing, not an oversight,
  but is worth revisiting now that signing is load-bearing for compliance
  reports too. `crypto_keystore.load_or_create_signing_key` has a low-blast-
  radius TOCTOU race if two processes race to create a signing key against
  an empty shared keystore path simultaneously — each artifact's public key
  travels with its own signature record so per-artifact verification still
  succeeds either way; no consumer was found that trusts a keystore-derived
  public key independent of the embedded one, so practical impact looks
  limited. The plaintext signing-key fallback (`ARTIFACT_SIGNING_KEY_SOURCE=auto`)
  is permitted by default off any `ENVIRONMENT` string other than exactly
  `"production"` — matches documented dev/staging convenience intent, a
  soft string-match gate rather than a hard one, not changed. A stale
  docstring in `pii_guard.py` referenced a `scan_envelope()` function that
  doesn't exist — fixed to list the real exported functions. `atomic_io.py`
  writes rely on `tempfile.mkstemp`'s default 0600 mode (which `os.replace`
  preserves) rather than setting permissions explicitly — reviewed and
  confirmed this is not actually loosened by umask on POSIX (umask can only
  remove bits from a requested mode, never add them), so the originally
  suspected world-readable-diagnostic-bundle risk doesn't materialize in
  practice; left unchanged.
- Every fix has a regression test independently proven to fail against the
  pre-fix code via `git stash`. Full backend suite: 1348 passed, 5 skipped.
  `ruff check` clean on all touched files. Rebuilt `deploy-orchestrator`,
  `deploy-api-gateway`, and `deploy-pod-a-worker` (all three import
  `shared_runtime`) and verified the fixes directly inside the rebuilt
  containers.

### Verification & Compliance Gates Review (2026-07-03): permissive-by-default gates, plus 2 confirmed idempotency bugs

A correctness/security review of theFactory's PORT-mission verification and
compliance-gate layer: `equivalence_verifier.py` (693 lines),
`port_coordinator.py` (252 lines), `security_compliance.py` (333 lines),
`rqca_agent.py` (792 lines). Two parallel finder passes covered the whole
slice (equivalence + port coordination, and security-compliance + RQCA),
with a third targeted re-run after the first compliance/RQCA pass returned
a premature placeholder with no real findings.

- **Critical, confirmed by two independent review passes: the
  security-compliance and RQCA enforcement flags defaulted to `false`,
  making both gates warn-only rather than blocking out of the box.**
  `security_compliance.py`'s `should_block = bool(failed_required) and
  (enforcement_enabled or regulated_context)` and `phases_runtime.py`'s
  `blocked = rqca_enforcement_enabled and qc_verdict == "FAIL"` both only
  block when the corresponding `Settings` flag is explicitly enabled (or,
  for security-compliance, when the mission is separately tagged
  `REGULATED`/`TIER_3_REGULATED`). With default settings, a mission whose
  generated code contains a hardcoded secret (`_check_secret_patterns`
  fails, `required=True`) or whose runtime QC verdict is `FAIL` still gets
  `security_compliance_ready=True`/`runtime_qc_ready=True` and proceeds
  straight to delivery — `status` reads `"warned"`, not `"blocked"`, with no
  distinct audit-event signal to distinguish "detected but not enforced"
  from "no issue found" without reading into the stored report body.
  **User-confirmed product decision (mirrors the `PROMPT_GUARD_MODE` default
  change from the api-gateway review): both
  `MISSION_SECURITY_COMPLIANCE_ENFORCEMENT_ENABLED` and
  `RQCA_ENFORCEMENT_ENABLED` now default to `true`.** Operators can still
  opt out via env var for staged rollouts.
- **Fixed a PORT two-phase extraction re-entrancy gap.** `_prepare_specialist_plan`'s
  extraction branch (`mission_flow_v2/phases_build.py`) was the only
  sibling branch in that function with no `_chain_event_exists` guard —
  every other expensive/state-mutating branch checks a completion chain
  event before re-running (a comment immediately below this exact branch,
  for the scaling-decision fix, explicitly documents this same bug class
  having been found and fixed there already). Mission state stays at
  `specialist_assigned` for the entire extraction+generation two-phase
  flow, so nothing in the transition-based dedup protects a second
  invocation while `port_phase` is still `"extraction"` — it would re-run
  two LLM calls (`generate_aim`, `generate_specialist_plan`), mint fresh
  non-deterministic `port_source_aim`/`port_source_logicnodes`, and append
  a duplicate `MISSION_PORT_EXTRACTION_COMPLETE` chain event. Fixed with the
  same guard pattern used by every sibling branch.
- **Fixed a security-compliance report idempotency gap.** `_prepare_security_compliance_report`
  (`mission_flow_v2/phases_delivery.py`) had no cache check, unlike its RQCA
  sibling (`_prepare_runtime_qc`, which explicitly caches `runtime_qc_report`
  with a documented rationale for exactly this scenario). Since this
  completion-gate preparer re-runs its entire body on every retry (e.g. an
  orchestrator restart recovering a mission still blocked by a later gate),
  the report was unconditionally rebuilt and re-signed every retry —
  overwriting the prior `signature_record` — and `record_audit_event` fired
  again on every retry since it (unlike the chain-event append immediately
  above it) was never deduplicated. Fixed with the same cache-and-reuse
  pattern as `_prepare_runtime_qc`.
- **Investigated and refuted / deferred as architectural, not quick-patch,
  items:** `equivalence_verifier.py`'s acceptance-criteria/concept-coverage
  checks are disclosed, advisory-only (`required=False`) keyword heuristics
  — a real false-negative risk in principle, but cannot itself flip a
  `passed`/`blocking` verdict since the load-bearing checks
  (`generated_output_exists`, `artifact_format_matches_contract`,
  `language_content_signature`, etc.) are separate and required. The
  Python-fallback language-content-signature detector only covers 8 of ~19
  supported target languages — a real, disclosed coverage gap (documented
  in the check's own docstring referencing a real prior incident), left
  as-is pending a scoped follow-up rather than expanded in this pass.
  `port_coordinator.py`'s `extraction_degraded` flag is computed but never
  consumed by any downstream gate — a real "write-only" wiring gap, but
  fixing it properly requires deciding whether a degraded extraction should
  become a required (blocking) check in `equivalence_verifier.py`, which is
  a design decision better scoped on its own. RQCA's Docker-unavailable
  fallback (`_dry_run_report`) reports `verdict: DRY_RUN` → `qc_verdict:
  ADVISORY`, which never blocks regardless of `rqca_enforcement_enabled` —
  this is an inherent limitation of "we couldn't actually execute the code"
  rather than a bug to patch reflexively; blocking on environmental Docker
  unavailability would fail closed for a different, non-security reason and
  wasn't part of the user's enforcement-default decision above. The regex-
  based secret/dangerous-pattern scanners in `security_compliance.py` are
  trivially evadable by generated code (string-concatenated secrets,
  `getattr`-obfuscated `eval`/`exec`, `os.system`/`getattr(subprocess,
  "run")` forms the `(Popen|run|call)` alternation misses) — accepted as a
  known heuristic-scanner limitation, same category as the weak-regex
  finding accepted in the api-gateway review. Report-signing failures are
  silently swallowed with only a log line, leaving an unsigned report with
  no distinguishing marker — a minor integrity-observability gap, not
  patched in this pass.
- Every fix has a regression test independently proven to fail against the
  pre-fix code via `git stash`. Full backend suite: 1346 passed, 5 skipped.
  `ruff check` clean on all touched files. Rebuilt `deploy-orchestrator` and
  verified the new enforcement defaults directly inside the rebuilt
  container via `docker run --rm deploy-orchestrator:latest python -c
  "from orchestrator.settings import load_settings; ..."`.

### pod-worker Review (2026-07-03): poison-message data loss, plus 4 smaller confirmed bugs

A correctness review of `services/pod-worker/pod_worker/` (~5.1k lines:
`main.py`, `language_extractor.py`, `ast_extractor.py`, `js_ast_extractor.py`,
`java_ast_extractor.py`, `concept_catalog.py`, `refined_ir.py`,
`tracing.py`) — the service that executes agent work items dispatched by
the orchestrator and performs source-code extraction for AIM generation.
Three parallel finder agents covered the whole slice (main/tracing,
language-extraction layer, AST extractors + refined_ir/`__init__`).

- **Critical: `_consumer_loop`'s catch-all exception handler silently
  orphaned failed stream entries forever.** `main.py` (`_consumer_loop`, the
  Redis-Streams consumer group loop): the branch for the four
  explicitly-handled exception types (`ProtocolValidationError`,
  `json.JSONDecodeError`, `KeyError`, `TypeError`) correctly writes to the
  DLQ and acknowledges the entry, but the generic `except Exception` branch
  only logged a warning — `acknowledge` stayed `False` and no DLQ write
  happened. Since nothing in this loop ever calls `XCLAIM`/`XAUTOCLAIM` to
  reclaim pending entries, an unexpected exception (e.g. an httpx timeout
  deep in `_handle_running_mission`) permanently orphaned that message in
  the consumer group's pending-entries list: never processed again, never
  visible in the DLQ, no operator signal beyond one log line. Fixed to match
  the existing pattern: write to DLQ, then acknowledge.
- **Fixed a companion silent-data-loss bug in `_write_dlq`.** The function
  caught its own `xadd` failures and only logged them, while both call
  sites in `_consumer_loop` still unconditionally set `acknowledge = True`
  regardless of whether the DLQ write actually succeeded — a transient
  Redis blip during the DLQ write would silently and permanently drop the
  original message (removed from the pending-entries list, never landing in
  the DLQ). `_write_dlq` now returns whether the write succeeded, and both
  call sites only acknowledge on success; on failure the entry stays
  unacknowledged and visible via `XPENDING`.
- **Fixed a `refined_ir.py` name-field bug.** `build_refined_ir_module`
  computed a `RefinedIRFunction`'s `name` as
  `str(node_payload.get("node_name") if isinstance(node_payload, dict) else concept)`
  — since `node_name` is opportunistic (not a required LogicNode field), a
  payload dict that simply omitted the key returned `None` from `.get()`,
  and `str(None)` is the literal string `"None"`, not empty, so it slipped
  past validation and silently corrupted the RIR's `name` field instead of
  falling back to the concept name. Fixed with an explicit
  `node_name if node_name else concept` fallback.
- **Fixed a JS/TS function-detection regex gap.** `JavaScriptExtractor`'s
  `_function_pattern` only matched parenthesized arrow-function arg lists
  (`(x) => ...`) and `function` expressions, silently dropping every
  paren-less single-arg arrow function (`x => x + 1`) — a mainstream JS
  idiom — from `ExtractionResult.functions` with no error or log. Added a
  `\w+\s*=>` alternative.
- **Fixed a `PythonAstExtractor` truncation inconsistency.** The regex pass
  (`super().extract()`) truncates source to `_MAX_SOURCE_LENGTH` (512 KB)
  internally before scanning, but `extract_python_ast()` was called with the
  original, untruncated source — for files over the cap, AST-derived
  `functions`/`classes` could report line numbers past what the regex pass
  ever saw (inconsistent with `ExtractionResult.concepts`), and the size
  guard meant to bound `ast.parse()` cost was silently bypassed for the AST
  path only. Fixed by passing the same truncated source to both.
- **Fixed a Java static-import edge case.** `JavaAstExtractor.extract`
  built `result.imports` directly from `ast_result.imports` without
  filtering; a malformed/partial `javalang` parse can leave
  `JavaImportInfo.qualified_name` as an empty string, which was injected
  into the imports list as a bare `""` entry. Added a truthy filter.
- **Investigated and refuted / deferred:** `_dependency_status`-style
  broad exception handling in the JS/Java AST extractors is correctly
  defensive (both wrap parsing in `try/except`, return `success=False` with
  an error string, and every caller falls back to the regex-derived result
  on failure — no crash risk, no silent wrong-but-successful result).
  `pod_worker/__init__.py` being empty is a non-issue (the orchestrator
  imports the `pod_worker.language_extractor` submodule directly, not
  `pod_worker` itself). `refined_ir.py`'s `effects`/`purity` field semantics
  are confusingly named (an "extraction confidence" threshold gates an
  `effects` list that reads like a runtime-purity marker) but not
  functionally wrong — left as-is, flagged for a future naming cleanup.
  Duplicate `concept_id`s reused across languages in `concept_catalog.py`
  are currently harmless (dedup is scoped per single-language, per-call) but
  noted as a latent trap if any future code aggregates `concept_id` as a
  cross-language key. JS dynamic `import()`/`export ... from` extraction and
  arrow-function-as-callback-argument coverage gaps are real but scoped
  enhancements, not correctness bugs, and the AST extractor path they'd
  affect is disabled by default (`JS_AST_EXTRACTOR_ENABLED=false`).
  **Deferred (needs a design decision, not a quick patch): `_run_agent_pipeline`
  invokes `agent.execute()`/`.validate()`/`.report()` synchronously inside
  the async event loop with no `asyncio.to_thread`/executor offload — a
  CPU-bound or blocking specialist agent call stalls the entire consumer
  loop and heartbeat loop for the process.** A scoped fix (wrapping the call
  in `asyncio.to_thread`) risks introducing thread-safety bugs if agent
  internals assume single-threaded execution; this needs its own review of
  `agent_base.py`'s execution model before changing, not a reflexive patch.
- Every fix has a regression test independently proven to fail against the
  pre-fix code via `git stash`. Full backend suite: 1342 passed, 5 skipped.
  `ruff check` clean on all touched files. Rebuilt both `deploy-pod-a-worker`
  and `deploy-orchestrator` images (the orchestrator image bundles
  `pod_worker.language_extractor` for AIM generation) and verified every fix
  directly inside the rebuilt containers via `docker run --rm ... python -c
  "..."`.

### api-gateway Review (2026-07-03): 10 unauthenticated routes, plus 5 smaller confirmed bugs

A correctness/security review of `services/api-gateway/api_gateway/main.py`
(~2.8k lines) — the single caller-facing entry point that proxies to the
orchestrator's `/internal/*` routes. Four parallel finder passes covered the
whole file (auth/security helpers, mission-creation+scanning, LLM
builder-preview proxy, mission/operations routes), followed by a fifth
targeted pass to triage 11 additional candidate findings against the actual
code and orchestrator-side handlers.

- **Critical: 10 routes had zero caller authentication.** By systematically
  grepping every `@app.get`/`@app.post` route against every
  `_require_reader_access`/`_require_operator_access` call site: `create_mission`
  (`POST /v1/missions`), `get_mission_pod_assignment`, `get_mission_chain_trace`,
  `create_pm_feature_contract`, `get_mission_logicnodes`, `get_mission_knowledge`,
  `get_mission_knowledge_graph`, `get_mission_audit_reports`,
  `get_mission_audit_artifacts`, `get_mission_audit_events`,
  `get_mission_build_artifacts`, `get_mission_build_artifact`,
  `download_mission_artifact`, and `create_builder_preview` all forwarded
  straight to the orchestrator's `/internal/*` endpoints (using the
  gateway's own privileged internal-service key) with no check on the
  *caller's* credentials at all — any anonymous request could read mission
  prompts, source code, audit trails, and build artifacts for any
  `mission_id`, or create new missions / trigger a paid LLM builder-preview
  call. Fixed by adding `x_api_key`/`authorization` header params plus a
  `_require_reader_access(...)` call as the first line of each, matching the
  existing correct pattern already used by `get_mission`/`list_missions`/
  `get_mission_events`. `update_mission_state` was checked and confirmed
  already correct — it uses a different, deliberate pass-through pattern
  (`_resolve_mutation_forward_headers`) that forwards the caller's own key to
  the orchestrator, which is the actual enforcement authority for mutation
  routes via its own `MUTATION_AUTH_DEP`; this is by design, not a gap.
- **Fixed a hybrid-mode operator-access bypass.** `_require_operator_access`'s
  `hybrid`-mode `X-API-Key` branch granted access on any non-empty header
  with zero validation against configured gateway keys — inconsistent with
  its own `api_key`-mode branch and with `_require_reader_access`'s hybrid
  branch, both of which correctly call `_require_api_key_role`. Fixed to
  match.
- **Fixed an X-Forwarded-For rate-limit bypass.** `_client_identifier`
  trusted the caller-supplied `X-Forwarded-For` header unconditionally, with
  no reverse-proxy config anywhere in `deploy/` that strips or overwrites it
  — any anonymous caller (no `x-api-key`) could set a fresh random value on
  every request and trivially bypass IP-based rate limiting. Fixed with a new
  `GATEWAY_TRUST_PROXY_HEADERS` env flag (default `false`); the header is
  only honored when an operator explicitly confirms a trusted proxy sits in
  front of the service.
- **Changed `PROMPT_GUARD_MODE` default from `"log"` to `"block"`** (user
  confirmed via explicit product decision). Previously, critical/high-risk
  prompt-injection attempts (OWASP LLM01) were recorded in
  `sensitive_input_scan`/`prompt_input_scan` metadata but the mission
  proceeded to persistence anyway — a permissive-by-default posture
  inconsistent with the stated design intent. Operators can still opt back
  into observability-only mode via `PROMPT_GUARD_MODE=log`.
- **Fixed an Anthropic `max_tokens`/`thinking_budget` mismatch.**
  `_anthropic_builder_preview` hardcoded `max_tokens: 1200` while
  `thinking.budget_tokens` scales with the caller-configurable
  `thinking_budget` (up to 65536 via `BuilderPreviewRequest`). Anthropic
  requires `max_tokens` strictly greater than `thinking.budget_tokens`, so
  any request with `thinking_mode="enabled"` and a budget >= 1200 was
  rejected by Anthropic on every call, silently degrading to the offline
  fallback. Fixed by scaling `max_tokens` to `budget_tokens + 1200`
  (fixed output headroom) whenever thinking is enabled.
- **Fixed a Gemini-3 model-detection gap.** `_is_gemini_3_model` only
  matched hardcoded `gemini-3-`/`gemini-3.1-`/`gemini-3.5-` prefixes, missing
  plausible real model names like `gemini-3.0-pro` (a very likely name given
  3.1/3.5 imply a 3.0 predecessor) and the bare `gemini-3`. Both would
  silently fall into the legacy `thinkingBudget` config path instead of
  Gemini 3's `thinkingLevel` config. Replaced with a regex
  (`^gemini-3(\.\d+)?(-|$)`) that generalizes to any `gemini-3[.minor]`
  model id without introducing false positives (verified `gemini-30-ultra`
  still correctly returns `False`).
- **Fixed an OpenAI refusal-content extraction gap.** `_extract_openai_text`
  only read `block.get("text")` from Responses API content blocks; a
  `refusal`-type block carries its text under the `refusal` key instead,
  so a refusal-only response silently extracted to `None` with no
  diagnostic detail. Fixed to fall back to `block.get("refusal")`.
- **Investigated and refuted** (finder-agent candidates that turned out to
  be false positives or by-design behavior, each independently re-verified
  against the actual code before being dismissed): a "silent pod-manager
  fallback" (pod-manager routing is a pure in-process dict lookup with a
  static default — there's no network call or reachability failure to mask);
  "chain_trace forgery" (`get_mission_chain_trace` is a plain read-only GET
  proxy with no caller-supplied body — no forgery vector exists); "PII-scan
  field exclusions" (attachments only carry file metadata, never inline
  content, through this endpoint — there's no file-content field to miss);
  "`_dependency_status` exception swallowing" (caught exceptions correctly
  degrade the health flag to `False` and log a warning — this is exactly the
  right behavior for `/readyz`); "unvalidated provider string" (an unknown
  provider safely falls through to the offline fallback via a dict `.get()`
  returning `None`); "markdown lstrip over-stripping / mixed-provenance
  labeling" (no such lstrip exists in this file, and the `source` field is
  set consistently and correctly for every response path). One item —
  weak base64/secret regex patterns in the PII/prompt-injection scanners —
  was confirmed as a real but *documented, accepted* limitation: broad
  heuristic detection, not a hard security control, acceptable as
  defense-in-depth logging.
- Added regression tests for every fix, each independently proven to fail
  against the pre-fix code via `git stash`. Full backend suite
  (`pytest tests/services/ --ignore=tests/services/test_agent_base_unit.py`):
  1337 passed, 5 skipped. `ruff check` clean on all touched files. Rebuilt
  `deploy-api-gateway:latest` and verified every fix (auth params present,
  `PROMPT_GUARD_MODE=="block"`, `GATEWAY_TRUST_PROXY_HEADERS==False`,
  Gemini-3 detection, refusal extraction) directly inside the rebuilt
  container via `docker run --rm deploy-api-gateway:latest python -c "..."`.

### Agent Orchestration Core Review (2026-07-02): AIM extraction was silently non-functional in production

A correctness review of `agent_base.py`, `agent_registry.py`,
`agent_personas.py`, `agent_integrations.py`, `agent_scaling.py`,
`is_agent.py`, `dependency_absorption.py`, `aim_generator.py` (~5.3k lines) —
the layer that runs each of the 40+ specialist/pod agents and builds the
Application Intelligence Map for source-analysis missions.

- **Critical, most significant finding of the review effort so far: AIM
  source-code extraction was silently non-functional in the deployed
  orchestrator container.** Two independent bugs, both masked by a broad
  `except Exception` in `_extract_file` that only logged a warning and
  returned an empty/zero fallback:
  1. `_extract_file`'s import of `pod_worker.language_extractor` computed its
     search path as `Path(__file__).resolve().parents[2]` — correct in
     local dev (`services/pod-worker` is a sibling of `services/orchestrator`)
     but resolving to the filesystem root inside the built container, since
     the Dockerfile only copies `services/orchestrator`'s *contents* to
     `/app` (no `services/` ancestor exists there at all). This had
     apparently never been verified against an actual built container.
  2. Even when reachable, the code filtered `result.concepts` for
     `domain == "import"` — a domain value the real pattern catalog never
     produces (real import-like concepts are tagged `"module_patterns"`
     alongside unrelated module declarations). `ExtractionResult` has its
     own dedicated, correctly-populated `imports` field that the code never
     used at all.
  - Fixed both: `aim_generator.py` now tries both the local-dev and
    container candidate paths (checking which actually exists) and reads
    `result.imports` directly; the Dockerfile now copies
    `services/pod-worker/pod_worker` to `/app/pod_worker` (no new pip
    dependencies — the extractor modules only need the standard library,
    with optional AST libraries for JS/Java that already gracefully degrade
    to regex-only extraction when absent). **Verified working inside a
    freshly rebuilt container**, not just locally — `docker run --rm
    deploy-orchestrator:latest python -c "..."` confirms `detected_imports`
    and `function_count` are now populated for real source text.
  - Also fixed the import-count cap: `detected_imports` was capped at
    `sorted(...)[:50]`, alphabetically favoring early-alphabet names and
    silently dropping real dependencies (e.g. "requests", "sqlalchemy",
    "uvicorn") for any codebase with 50+ distinct imports — these fed into
    `dependency_absorption.py`'s inventory as the AIM's fallback
    `detected_dependencies` source of truth. Raised the cap to 1,000 and
    folded it into the existing `truncated` signal instead of a silent cut.
- **Fixed a scaling-decision idempotency gap.** `_prepare_specialist_plan`
  (`mission_flow_v2/phases_build.py`) computed a fresh `ScalingDecision`
  (with new random partition IDs) every time it ran, with no "already
  decided" guard — unlike every other side effect in the same function. This
  function is explicitly re-entrant by design (the PORT two-phase flow
  re-enters it, and any retry while the mission is still at
  `specialist_assigned` would too), so a second invocation would mint fresh
  partition IDs that don't match the emitted-partition-ID tracking from the
  earlier `_emit_partition_work_items` fix, orphaning already-emitted or
  completed partition work. Fixed with a guard: skip recomputation if
  `metadata["scaling_decision"]` already exists.
- **Fixed a Java-detection false negative.** `detect_required_languages`
  (`is_agent.py`) already had a reasonably Java-specific regex
  (`^import [A-Z]|^package [a-z]`) but then required the literal word
  "java" to *also* appear somewhere in the prompt or source text before
  indexing Java bootstrap docs — legitimate Java code with a prompt like
  "port this billing module" never mentions "java" by name and was silently
  skipped. Removed the redundant gate.
- **Investigated and deferred as lower-confidence/lower-impact:**
  `make_specialist_for_language`'s case-sensitive language lookup (agent_base.py)
  and `make_agent`'s silent fallback to a generic `SpecialistAgent` on a
  registry/factory-map mismatch — both real risks in principle, but zero
  callers of the former exist anywhere in the codebase today;
  `dependency_absorption.py`'s version-conflict-resolution ordering (first
  source wins, no conflict surfaced) and stdlib-import miscategorization;
  `agent_scaling.py`'s silent clamping of a misconfigured `max_instances`.

Validation: full backend suite — 1332 passed, 5 skipped, 0 failed (1328
baseline + 4 new regression tests). `ruff check` clean. `orchestrator` Docker
image rebuilt and the AIM extraction fix specifically verified by running
Python directly inside the rebuilt container image.

### Storage Layer Review (2026-07-02): audit-chain fork race fixed, several candidates refuted

A correctness review of the orchestrator's DB storage layer
(`storage_missions.py`, `storage_artifacts.py`, `storage_agents.py`,
`storage_pods.py`, `storage_logicnodes.py`, `storage_core.py`, `storage.py`,
`models.py`, ~3.1k lines) — the layer every mission-flow phase reads and
writes through, and the layer underneath every fix from the previous review
pass.

- **Fixed: tamper-evident audit chain could silently fork.**
  `insert_agent_action_event` (`storage_agents.py`) read the latest
  `event_digest_sha256` for a `project_id` and inserted the next
  hash-chained event as two separate, unsynchronized statements (pool
  connections are `autocommit=True`, and there was no transaction or lock
  around the pair). Two concurrent events for the same project could both
  read the same `prev_digest` and both chain onto it — no unique constraint
  or trigger would catch this, since `agent_action_events` has no such
  guard. Fixed by wrapping the read-then-chain sequence in a transaction with
  a `pg_advisory_xact_lock(hashtextextended(project_id, 0))` at the top,
  serializing concurrent writers per project.
- **Investigated and refuted as live bugs** (verified against actual callers,
  not just the code in isolation):
  - `get_build_artifact` returning `artifact_text=None` for object-storage-
    offloaded artifacts — this is the intended design; its one real caller
    (`routes/internal.py`'s `GET /internal/missions/{id}/build-artifacts/{id}`)
    already checks `storage_backend == "s3"` and redirects to a presigned URL
    instead of expecting inline text.
  - `row_to_mission`'s `len(row) >= 7` column-count inference — every actual
    SQL query in the file selects exactly 7 columns; the "6-column" fallback
    branch is dead code, never exercised.
  - `models.py`'s `MissionRecord.risk_assessment` and
    `MissionAttachment.purpose` inconsistent-Optional/free-form-string
    concerns — both fields have zero readers anywhere in the codebase today.
  - Self-loop `MISSION_COMPLETION_BLOCKED` events accumulating rows in
    `mission_state_events` — intentional design (the code's own comment
    frames it as a checkpoint event); the metrics layer already avoids
    double-counting it.
- **Deferred, not fixed this pass** (lower confidence/impact — see
  `docs/CURRENT_TODO.md` for the full list): `storage_pods.py` pod-name
  case-sensitivity (real risk in principle, but only one current caller and
  it's always consistently cased); unconditional S3 re-upload on every
  `upsert_build_artifact` retry (efficiency, and its main trigger was already
  closed by the previous session's lifecycle fix); no digest verification of
  caller-supplied `digest_sha256` against actual `artifact_text`;
  `models.py`'s `VALID_TRANSITIONS` table being pure documentation, never
  actually enforced by `transition_mission_state` (a real design gap, but
  wiring it in is a bigger behavioral change than this pass's scope).

Validation: full backend suite — 1328 passed, 5 skipped, 0 failed (1327
baseline + 1 new regression test). `ruff check` clean. `orchestrator` Docker
image rebuilt and verified to contain the fix.

### Mission Flow v2 + LLM Delegation Review (2026-07-02): 7 backend bugs fixed

A deep correctness review of two backend slices — the Mission Flow v2
lifecycle driver (`services/orchestrator/orchestrator/mission_flow_v2/`) and
the LLM delegation layer (`services/orchestrator/orchestrator/llm_delegation/`)
— using parallel finder agents reading full files (not diffs), each candidate
independently verified against the actual code before fixing. Seven real bugs
found and fixed, all with new regression tests:

- **Critical — recovery re-invocation silently regenerated PM feature
  contracts on every orchestrator restart.** `advance_mission_lifecycle_v2`
  (`mission_flow_v2/lifecycle.py`) iterated its full transition table from
  `queued` on every call, regardless of the mission's actual current state.
  The lifecycle-recovery loop (`lifecycle_recovery.py`) restarts one of these
  driver tasks for every mission sitting in `queued`/`running`/`verified` on
  every orchestrator startup — so any in-flight mission had its
  `queued->pm_intake` preparer (`_prepare_pm_intake`) unconditionally
  re-invoked, burning a fresh LLM call and overwriting
  `metadata["feature_contract"]`/`metadata["mission_charter"]` with a new,
  non-deterministic result before the atomic `transition_mission_state`
  compare-and-swap finally caught the state mismatch and exited. Fixed by
  reading the mission's actual current state once at the top and skipping to
  the matching transition-table entry before running any preparer.
- **Partition-emission retry could duplicate already-succeeded work.**
  `_emit_partition_work_items` (`mission_flow_v2/phases_intake.py`) only
  marked emission complete after every partition in a scaling batch
  succeeded; a mid-batch validation or Redis failure meant a retry re-emitted
  every partition from scratch — including ones that already succeeded, with
  a fresh random `event_id` each time that defeats event-level dedup. Fixed
  by tracking per-partition emitted IDs and persisting progress on failure so
  a retry only emits the remaining partitions.
- **Runtime QC re-executed on every completion-gate retry.**
  `_prepare_runtime_qc` (`mission_flow_v2/phases_runtime.py`) had no cache
  check, unlike the testdata-manifest step right above it in the same
  function — every retry of the verified→complete completion gate (which
  recurs on every orchestrator restart while blocked by an earlier gate)
  re-ran the real sandboxed QC execution and a second LLM assessment call
  from scratch. Fixed with a cached-report short-circuit.
- **Greedy JSON-extraction regex discarded valid LLM decisions.**
  `_extract_decision_payload` (`llm_delegation/text.py`) used
  `re.compile(r"\{.*\}", re.DOTALL)`, which spans from the first `{` to the
  last `}` in the *entire* response — any reasoning-with-example-braces or a
  second JSON block anywhere in the text merges into one unparseable blob,
  silently discarding a perfectly valid agent decision and falling back to a
  degraded default. Replaced with a proper balanced-brace scanner
  (string/escape aware) that tries top-level JSON objects from last to
  first, matching the common "reasoning, then the actual answer" LLM output
  shape.
- **Unrecognized `intake_status` values failed open instead of closed.**
  `_normalize_pm_feature_contract` (`llm_delegation/normalizers.py`) defaulted
  any LLM `intake_status` value outside `{"ready", "needs_clarification"}`
  (e.g. a hallucinated "unclear"/"pending") to `"ready"` — silently letting a
  genuinely underspecified mission skip clarification. Fixed to default to
  `"needs_clarification"`, the safe/conservative option.
- **Windows drive-relative path could bypass the source-bundle traversal
  guard.** `_write_artifact_to_disk` (`mission_flow_v2/phases_build.py`)
  checked the raw path fragment for `".."`-prefix/`os.path.isabs()` before
  writing a generated file — a Windows drive-relative path like
  `C:evil.txt` is neither, and pathlib's join behavior for such fragments is
  drive-letter-dependent (verified live: it can silently discard the mission
  directory and resolve elsewhere entirely). Fixed by validating the actual
  resolved, joined path is still inside the mission directory rather than
  pattern-matching the fragment.
- **Defensive hardening:** `_build_prompt` (`llm_delegation/prompts.py`) now
  tolerates a non-numeric `risk_score` instead of an uncaught `float()`
  crash mid-CEO-delegation-prompt-build (not a demonstrated live bug — the
  field is currently always LLM-normalizer-controlled — but cheap, safe
  insurance in a mission-critical path).

Validation: full backend suite (`python -m pytest tests/services/
--ignore=tests/services/test_agent_base_unit.py`) — 1327 passed, 5 skipped, 0
failed (1319 baseline + 8 new regression tests). `ruff check` clean on every
touched file. Each fix's regression test was confirmed to fail against the
pre-fix code (via `git stash`) before being accepted.

**Deferred, not fixed this pass** (lower confidence or lower impact — see
`docs/CURRENT_TODO.md` for the full list): unguarded `int()` cast on LLM
totals and a missing `isinstance` guard in `generators_artifacts.py`; an
unrecognized provider string silently routing to OpenAI and a fallback path
that doesn't re-check safety-block state in `providers.py`; several
telemetry-only accuracy issues in `normalizers.py`/`fallbacks.py`
(uncapped duplicate counts, no size cap on `generated_code`, missing
sanitization in `_fallback_vc_commit_strategy`); a p95-latency
floor-vs-ceiling inaccuracy in `health.py`.

### Older History (archived 2026-07-03)

Entries older than the 2026-07-02/07-03 review sweep above (Post-Review
Hardening, Findings Remediation Phases 0-4, Cold-start healthcheck fix,
Security Alert Remediation, Phase 8 Coverage, Phase 13 Backend/API Smoke,
Documentation Current-State Cleanup) were moved to
`docs/archive/2026-07-03/HANDOFF_CURRENT_OLDER_HISTORY.md` to keep this file
focused on current status plus recent history.

---

## Validation Snapshot

Findings-remediation validation (Phases 0-3, this pass):

- `python -m pytest -o addopts= --basetemp .pytest-tmp tests/services/ --ignore=tests/services/test_agent_base_unit.py`
  passed 1311, skipped 5, failed 0 (run after Phase 3; the ignored file has a
  pre-existing, unrelated import-path collection error).
- `python -m ruff check` clean on every file touched across all three phases
  (`generators_artifacts.py`, `fallbacks.py`, `llm_delegation/__init__.py`,
  `phases_build.py`, `phases_delivery.py`, `equivalence_verifier.py`,
  `models.py`, and their test files).
- `docker compose --env-file .env -f deploy/docker-compose.yaml -f deploy/docker-compose.full-dedicated-agents.yaml --profile full-dedicated-agents build`
  — exit 0, all ~48 buildable services built successfully.
- `docker compose ... up -d --scale minio=0 --scale neo4j=0` (later
  superseded by the user's own `start_app.bat` run, which brought
  `minio`/`neo4j` up too) — exit 0.
- Live fleet check: 59/59 `deploy-*` containers healthy or Up, 0 unhealthy, 0
  stuck.
- `curl http://127.0.0.1:8101/readyz` → `ready: true`, all dependencies
  healthy including `db_ready`, `neo4j_ready`, `object_storage_ready`.
- `curl http://127.0.0.1:8100/readyz` → `ready: true`.

Passing checks from the prior work:

- `python -m pytest -o addopts= --basetemp .pytest-tmp tests/services/test_equivalence_verifier_unit.py tests/services/test_runtime_qc_unit.py tests/services/test_lifecycle_interface_unit.py tests/services/test_storage_missions_unit.py tests/services/test_api_gateway_helpers_unit.py tests/services/test_orchestrator_endpoints_extra.py`
  passed with 88 tests.
- `python -m pytest -o addopts= --basetemp .pytest-tmp tests/services/test_build_artifacts_unit.py tests/services/test_storage_unit.py tests/services/test_llm_delegation_unit.py`
  passed with 98 tests.

- Full dedicated-agent Docker rebuild completed successfully.
- API gateway `/readyz` returned ready with orchestrator and Redis healthy.
- Orchestrator `/readyz` returned ready with Redis, Postgres, Qdrant, Milvus,
  Neo4j, object storage, and protocol-bus dependencies healthy.
- Mission Control returned the production shell at `http://127.0.0.1:3100`.
- `python scripts\phase13_smoke.py --gateway-base-url http://127.0.0.1:8100 --orchestrator-base-url http://127.0.0.1:8101 --timeout-seconds 240 --poll-seconds 5 --output-file docs\evidence\phase13_smoke_latest.json`
- `C:\Users\kevin\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe scripts\validate_documentation.py`
- `git diff --check`

Phase 13 validation also completed in the prior slice:

- `python scripts\phase13_smoke.py --timeout-seconds 240 --poll-seconds 5 --output-file docs\evidence\phase13_smoke_latest.json`
- focused Phase 13 pytest and Ruff checks
- `scripts/export_openapi.py --check`

Production audit status is now 23/23; `INF-008` is closed.

Latest Phase 8 / INF-008 validation:

- `python -m pytest -o addopts= --basetemp .pytest-tmp-phase8 tests/services/test_mission_flow_v2.py --cov=services/orchestrator/orchestrator/mission_flow_v2 --cov-report=term-missing --cov-report=xml:coverage-phase8.xml` passed with 81 tests and 91.56% line / 71.69% branch coverage.
- `python -m pytest -o addopts= --basetemp .pytest-tmp-phase8-combined tests/services/test_mission_flow_v2.py tests/services/test_lifecycle_interface_unit.py tests/services/test_runtime_unit.py tests/services/test_orchestrator_endpoints_extra.py tests/services/test_storage_missions_unit.py --cov=services/orchestrator/orchestrator/mission_flow_v2 --cov-report=term-missing --cov-report=xml:coverage-phase8-combined.xml` passed with 170 tests and 92.43% line / 74.70% branch coverage.
- `python scripts/production_review_audit.py --json` passed 23/23 checks.

Security alert remediation validation:

- `python -m ruff check services\orchestrator\orchestrator\rqca_agent.py tests\services\test_runtime_qc_unit.py`
- `python -m pytest -o addopts= tests/services/test_runtime_qc_unit.py --basetemp .pytest-tmp` passed with 14 tests.
- Mission Control `npm run lint` passed.
- `docker build --pull -f services\orchestrator\Dockerfile -t thefactory-orchestrator:security-refresh .` passed.
- In-image `dpkg-query` reported OpenSSL `3.0.20-1~deb12u2`.
- Local Trivy CLI was not installed, so a local Trivy rescan was not run.

---

## Next Actions

### Priorities — refreshed 2026-08-17 (SOW factory)

`docs/PM_SOW_FACTORY_PLAN_2026-08-17.md` is the current initiative.
`docs/WORK_QUEUE.md` remains the factory-wide ordered list.

1. **P0 of the SOW plan** — persist real `mission_type` through the gateway,
   alias unofficial repo types, flip live enforcement, pass source into PM
   intake. New tests: `test_api_gateway_mission_create_types.py`.
2. **P1** — SOW schema, pure estimator, persist approved bid, Chat Accept SOW.
   New tests: `test_sow_estimator_unit.py`, `test_sow_document_unit.py`,
   `sow-panel.test.ts`.
3. **Finish the live proof matrix** through that SOW path. Still owed: a
   PORT/transform, failure injection, and provider fallback.
4. **Exercise the Delta gate against a live bus** with
   `EVENT_DRIVEN_CONTROL_PLANE_ENABLED=true` on **one** mission first.
5. **Sandbox privilege** — done in condensed topology: `sandbox-runner`
   owns `docker.sock`; orchestrator uses `SANDBOX_EXECUTOR_URL`. Do not
   put the socket back on the orchestrator.
6. **Electron decisions still need sign-off**: Docker lifecycle on quit,
   Docker Desktop/WSL2, auto-start. Held Dependabot: electron 43,
   next-ecosystem, vitest, playwright.

DONE since the 2026-08-12 list: QC invocation derivation, unmet-dep honesty,
artifact classification, tests-as-QC, `started_only`/syntax-only ADVISORY,
Gemini 3.7 Flash, AUTH_MODE fail-fast, UPG-20 evidence, PR #460 on `main`.

Older residual backlog (do not treat as the current #1; several items were
closed by the 2026-08-12→17 live runs):

1. **Post-restart Mission Control UX proof.** Restart the app, then submit a
   real browser mission through Mission Control asking for a modern Angular
   Snake game with a `start.bat` file. Confirm: (a) PM clarification cards
   appear or defaults can be accepted; (b) Live Progress shows ongoing work
   instead of looking hung; (c) Generated Output / Build Artifacts expose the
   real output-folder path and local open actions; (d) Continue with PM
   preloads prior mission context for follow-up work.
2. **Active repo ZIP migration next step.** Add the mission launch index guard,
   repo knowledge ingestion, and PM/pod-worker repository context loading so
   ZIP-imported repositories become internal database context rather than only
   approved source bundles.
3. **Existing live-stack top priority.** Submit one live mission through the
   real Mission Control chat UI (`http://127.0.0.1:3100/chat`, not the raw
   API — the stack is already up, rebuilt, and healthy). Pick a Pod B/C/D
   language that is also Python-dissimilar (Go, Rust, or C are all in scope
   for the new content-signature check) so one mission proves everything at
   once: (a) `pod_audit_verdicts.<pod>.agent_id` matches the pod's own audit
   agent, not `AGENT-13-PODA-AUDIT`; (b) the Beta lane fires — check
   `protocol:beta:*` on `protocol-bus-mcp` (port 8102) metrics/DLQ; (c)
   `MISSION_DEPLOY_READINESS_ASSESSED` appears in the chain trace (findings
   §6.4); (d) the mission's `equivalence_report.checks` includes
   `language_content_signature` with a sensible result; (e) fetch that
   mission's build-artifacts through `api-gateway` (`/v1/missions/<id>/build-artifacts`)
   to conclusively close stack-plan Finding 4 (a fresh mission, not an old
   pre-wipe ID). Two Chrome browser extensions are currently connected — pick
   one explicitly (via `list_connected_browsers`/`select_browser`) before
   driving the UI.
4. Decide whether to also flip `mission_equivalence_enforcement_enabled`
   (still `False`) now that the new language-content-signature check exists —
   this is a broader decision than Phase 2 scoped, since it would also start
   blocking on the pre-existing `artifact_format_matches_contract` and
   `language_alignment` checks, not just the new one.
5. Rerun a Pong-style UI artifact mission through the current PlanBuild path.
6. Run Mission Control UI smoke for Phase 13.
7. Run protocol-bus failure injection for Phase 13.
8. Run provider fallback proof for Phase 13.
9. Run full `make validate` and capture the current result.
10. Raise remaining Phase 8 `mission_flow_v2/` branch coverage or explicitly defer the old 85% branch target.
11. Add provider/key/model preflight in Settings.
12. Move provider/model selection into the app settings/vault path.
13. Rotate exposed provider keys before public or shared use.
14. ~~Fix pod-audit, Beta, generated-language verification, Compliance
    trigger~~ — **done**: commits `4445b6b`, `07883d7`, `a63dfaf`, `b70d711`.
    Live re-confirmation is Next Action #3 above.

---

## Operational Notes

- The default runtime path is Mission Flow v2.
- LangGraph remains optional and disabled by default.
- The current backend/API smoke proves the API path, not the full UI path.
- Archive docs are historical only.
- The local `.pytest-tmp/` warning can appear in `git status`; it is local
  generated output and should not be committed.

### Running the live-stack suite (added 2026-08-11)

Two settings are required or the run is worthless, and **both fail quietly**:

```bash
docker stop deploy-mission-control-1
LIVE_STACK_ENABLED=1 LIVE_HTTP_TIMEOUT_SECONDS=30 \
  LIVE_MISSION_CHAIN_TIMEOUT_SECONDS=600 OTEL_SDK_DISABLED=true \
  python -m pytest tests/services/test_live_mission_flow_integration.py -q -rs
docker start deploy-mission-control-1
```

Always pass `-rs`. Without the timeout override the suite **skips and still
exits 0**; without stopping the UI, mission creation returns 429. An `s` in the
output means nothing was verified, whatever the exit code says.

### RQCA / sandbox execution config (added 2026-08-11)

`.env` is gitignored, so these are **local-only** -- a fresh clone silently
returns `DRY_RUN` for every language until they are set. See `.env.example`,
which documents them and keeps the safe default of `false`.

- `RQCA_AGENT_ENABLED=true` -- inert on its own; needs the socket and workspace
  below, both of which compose provides.
- `SANDBOX_WORKSPACE_HOST_ROOT=<absolute host path>` -- required whenever the
  orchestrator runs in a container. Sandboxes are *sibling* containers, so the
  daemon resolves `--volume` sources on the host, not inside the orchestrator.
  Without it the daemon mounts an empty directory it created itself and every
  run fails with "no such file".
- Compose mounts `/var/run/docker.sock` on `sandbox-runner` (`group_add: ["0"]`)
  -- the socket is `root:root` 0660 and the service runs as uid 10001. The
  orchestrator does not mount the socket; it POSTs to `SANDBOX_EXECUTOR_URL`.

**To add a language:** add one entry to `_LANGUAGE_RUNTIMES` in `rqca_agent.py`
(`base_image` + `run_command`, with `{filename}` and `{stem}` substituted).
Constraints that are invisible from the config file and each of which broke a
language during bring-up:

- `/workspace` is **read-only** -- build output and caches must go under `/tmp`.
- `HOME` is not writable -- go, ghc, kotlinc, julia, R and zig all need `HOME`
  or their cache directory redirected there explicitly.
- There is **no network** -- nothing may fetch a compiler or package at run time.
- `--entrypoint=sh` is pinned, because `ocaml/opam` prefixes `opam exec --` and
  `sbtscala` launches sbt; otherwise a language's behaviour depends on an image
  default rather than on its config.

`test_every_runtime_respects_the_sandbox_constraints` renders every command and
fails on workspace writes or toolchain fetches, so adding language 20 does not
require re-running all 19. Still verify a new language with a real hello-world
through the sandbox before trusting it.
