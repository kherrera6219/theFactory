# Phase 03 Supervised Trusted Services Without Compose Evidence (2027-01-01)

Document version: 1.0.0
Last updated: 2027-01-01
Status: Draft
Audience: Maintainers, swarm coordinators, implementation agents and reviewers

- **Branch / Base Commit:** `v4/phase-3-supervised-services` (base `HEAD` `db9dbeb4c77c8300d8f12b7ac03e990f95e98d9a`, `pyproject.toml` version `3.1.1`)
- **Work Orders Covered:**
  - `03.1` — Draft 2020-12 service manifest schema & profiles (`company-lite`, `full-6db`), deterministic `s6-rc` + config double-build SHA-256 verification (`AUD-18`, `GAP-20`, `GAP-22`, `GAP-23`)
  - `03.2` — Python wheel packaging (`thefactory-3.1.1-py3-none-any.whl`), resource path resolution, ECDSA P-256 PKI bootstrapper & dual-CA rotation, tracing forced failure spans & flush, optional-store probe decoupling, `local_artifact_store` desktop opt-in + HMAC + strict perms, and Ollama loopback guard (`AUD-06`, `AUD-37`, `GAP-06`, `GAP-21`)
  - `03.3` — Additive `V022` durable write-ahead spend reservations (`llm_spend_reservations`), PgBouncer-safe advisory-locked admission, and live PG16 20-way 2-process concurrency + `ambiguous` cutover gate proof (`AUD-23`, `AUD-38`, `AUD-40`)
  - `03.4` — Ordered `<= 30,000 ms` 5-phase drain planner (`--plan-drain`), Windows `SetConsoleCtrlHandler` shutdown wiring, and Phase 02 probe fidelity fixes (`os_caption`, `hcs_status`) (`AUD-36`)
- **Companion Machine-Readable Artifacts:**
  - `docs/evidence/phase-03-exit.json`
  - `reports/phase-exits/phase-03.json` (gitignored mirror at `.gitignore:62`, byte-identical to `docs/evidence/phase-03-exit.json`)
  - Prior phase baseline: [phase02_rust_runtime_2027-01-01.md](phase02_rust_runtime_2027-01-01.md)

> **Honest scope note:** All Phase 03 manifests, packaging, PKI, durable spend ledger, probe fixes, and ordered drain planning are implemented and verified locally (including live Windows CLI checks, deterministic double-build SHA-256 checks, and live disposable PostgreSQL 16 concurrency proofs). **Full multi-service Trusted VM guest boot and end-to-end build/repair execution inside the guest remain pending Phase 04 Job VM integration.**

---

## 1. Deliverables Summary (`03.1`–`03.4`)

### 1.1 Service Manifests & Deterministic `s6-rc` Config Generation (`03.1`, `AUD-18`, `GAP-20`, `GAP-22`, `GAP-23`)

- `contracts/runtime/v1/service-manifest.schema.json` — Draft 2020-12 strict schema (`additionalProperties: false`).
- `contracts/runtime/v1/service-manifest.company-lite.json`:
  - `14` resident services, `13` enabled (`jaeger` disabled).
  - Memory budget: `5,184 MB` resident + `512 MB` + `192 MB` = **`5,888 MB <= 6,144 MB`** hard VM cap (`4` retired/host entries at `0 MB`).
  - `migration_owner: "orchestrator"`, `scheduler_owner: "orchestrator"`, `hermetic_verified: true`, acyclic DAG.
- `contracts/runtime/v1/service-manifest.full-6db.json`:
  - `17` resident services, `17` enabled (adds `seaweedfs`, `milvus`, `neo4j` in phase 5).
  - Memory budget: `9,280 MB` resident + `512 MB` + `512 MB` = **`10,304 MB <= 12,288 MB`** hard VM cap.
  - `migration_owner: "orchestrator"`, `scheduler_owner: "orchestrator"`, `hermetic_verified: true`.
- `scripts/generate_service_configs.py` — pure-stdlib deterministic LF-normalized generator producing `redis.conf`, `postgresql.auto.conf`, `s6-rc/<service>/{run,finish}`, and `MANIFEST.sha256` with `--output-dir` and `--verify-deterministic`. Supports both `command` and the `executable`+`args` manifest schema.
  - Live double-build SHA-256 verification against `company-lite`: **`OK: deterministic MANIFEST.sha256 verified (30 files)`** (exit `0`).

### 1.2 Python Wheel Packaging, Paths, PKI & Service Hardening (`03.2`, `AUD-06`, `AUD-37`, `GAP-06`, `GAP-21`)

- **`pyproject.toml` wheel packaging (`GAP-06`):** Added `[build-system]` (`setuptools>=69.0`, `setuptools.build_meta`) and `[tool.setuptools]` (`packages = ["shared_runtime"]`, `include-package-data = false`) without altering existing tool configs.
  - Build smoke test produced **`thefactory-3.1.1-py3-none-any.whl`** in a temp scratch directory (exit `0`); zero leftover `build/` or `*.egg-info/` directories in repo.
- **`shared_runtime/paths.py` (`95%` coverage):** `resolve_repo_root`, `resolve_schema_path`, `resolve_protocol_path`, `resolve_signing_key_path`, and `parse_otlp_host_port`. Wired minimally into:
  - `shared_runtime/crypto_signing.py` (preserving existing win32/dev tempdir fallback and strict-env error)
  - `services/agent-runtime/agent_runtime/main.py`
  - `services/audit-worker/audit_worker/main.py`
  - `services/pod-worker/pod_worker/main.py`
  - `services/api-gateway/api_gateway/main.py`
  - `services/orchestrator/orchestrator/settings.py`
  - (`dashboard/main.py` and `protocol_bus/mcp_server.py` had no hardcoded `/app/` paths and were left untouched.)
- **`shared_runtime/pki_bootstrap.py` (`92%` coverage; combined `paths` + `pki_bootstrap`: `93.10%`):** 12-service `DEFAULT_INTERNAL_SERVICES`, ECDSA P-256 Root CA (`0600` key) + dual-EKU (`serverAuth` + `clientAuth`) and SAN leaves with 16-byte positive RFC 5280 serials, `leaf_ttl_days` validation (`90..=365`), `cert_needs_rotation`, `rotate_expiring_leaves`, and `rotate_ca_with_overlap` (dual-CA `ca-bundle.pem`).
- **`shared_runtime/tracing.py` (`AUD-37`):** Skips OTLP exporter setup gracefully when `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=""`; added `FORCED_FAILURE_SPAN_REASONS`, `should_force_sample_span`, `record_forced_failure_span`, and `flush_traces`.
- **Optional-store probe decoupling:**
  - `services/orchestrator/orchestrator/app_lifecycle.py`: `probe_jaeger` parses `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` via `parse_otlp_host_port`; `probe_jaeger_ready` returns `None` when disabled or explicitly `""`.
  - `services/api-gateway/api_gateway/proxy_helpers.py`: `is_internal_object_store_url` returns `False` when `OBJECT_STORAGE_ENABLED=false` and no `OBJECT_STORAGE_ENDPOINT` is configured (preserving existing behavior otherwise).
- **`services/orchestrator/orchestrator/local_artifact_store.py`:** Single-tenant desktop production opt-in (`company-lite` + `local_single_tenant_desktop` / `LOCAL_SINGLE_TENANT_DESKTOP=true`), explicit honesty fields (`worm_compliance_tier: "best_effort_tamper_detection_only"`, `sec_17a4_compliant: false`), optional `LOCAL_ARTIFACT_HMAC_KEY` sidecar signing, `verify_local_object_integrity`, and strict `chmod` error propagation under `LOCAL_ARTIFACT_STRICT_PERMS=true`.
- **`services/orchestrator/orchestrator/llm_delegation/adapters_ollama.py`:** Added `ALLOWED_OLLAMA_API_PATHS` and `validate_ollama_base_url` (scheme, no-creds, loopback guard under `local_only_enforced` / `LOCAL_ONLY_LLM_ENFORCED=true`), wired into `OllamaAdapter._invoke`.
- **Tests:** `tests/services/test_phase3_packaging_and_services.py`.

### 1.3 Durable Write-Ahead Spend Reservations (`03.3`, `AUD-23`, `AUD-38`, `AUD-40`)

- **`services/orchestrator/orchestrator/migrations/V022_durable_spend_reservations.sql`:** Transactional, idempotent `llm_spend_reservations` table with CHECK constraints, `PRIMARY KEY (mission_id, request_id)`, and indexes `idx_llm_spend_reservations_mission_state` and `idx_llm_spend_reservations_state_lease`.
- **`services/orchestrator/orchestrator/spend_reservations_db.py` (`97.39%` branch+line coverage):** PgBouncer-safe (`prepare_threshold=None`), `Decimal` precision, mission-scoped `pg_advisory_xact_lock(hashtext(%s))`, counts unexpired `reserved` + all `ambiguous`, plus `settle_spend_reservation`, `release_spend_reservation`, `mark_spend_reservation_ambiguous`, `list_ambiguous_reservations` (primary DB), and `reconcile_ambiguous_reservation`.
- **`services/orchestrator/orchestrator/llm_cost_ledger.py`:** `_durable_reservations_enabled` toggle (settings attribute then `DURABLE_SPEND_RESERVATIONS_ENABLED`, default false); in-memory path untouched when disabled; fail-closed durable path on `try_reserve_mission_spend`; optional `settings=None` on `release_mission_spend_reservation`; exports `settle_mission_spend_reservation` and `mark_mission_spend_ambiguous`.
- **Tests:** `tests/services/test_durable_spend_reservations.py` and live PostgreSQL 16 test coverage in `tests/services/test_storage_sql_postgres.py`.

### 1.4 Rust Runtime Services, Probe Fidelity Fixes & Ordered Drain (`03.4`, `AUD-36`)

- **`runtime/crates/runtime-core/src/{service_manifest.rs,shutdown.rs,bridge.rs,pki.rs}`** (`#![forbid(unsafe_code)]`) exported via `lib.rs`.
- **`runtime/crates/runtime-windows/src/shutdown_signal.rs`:** `SetConsoleCtrlHandler` -> `AtomicBool`, wired into `supervisor` `--serve` loop (`250 ms` poll).
- **`runtime/crates/runtime-windows/src/whpx_probe.rs` (closes Phase 02 probe follow-ups):**
  - `os_caption`: reads HKLM `ProductName` with `CurrentBuildNumber >= 22000` correction -> **`"Microsoft Windows 11 Home"`**.
  - `hcs_status`: invokes `computecore.dll!HcsEnumerateComputeSystems` with `HcsCloseOperation` and `LocalFree` -> **`"access_denied"`** (matching Phase 01 empirical result unprivileged).
- **`runtime/crates/supervisor/src/{lib.rs,main.rs}`:** Added `--validate-manifest <path>` and `--plan-drain <path>`.
- **`runtime/Cargo.toml`:** Added `Win32_System_Registry` and `Win32_System_Console` features to `windows-sys`.
- **`runtime/crates/supervisor/tests/integration.rs`:** Added manifest validation and drain-plan integration test.

---

## 2. Automated Verification Gates

### 2.1 Rust Workspace (`03.1`, `03.4`)

| Gate | Result | Exit Code |
| --- | --- | --- |
| `cargo fmt --manifest-path runtime/Cargo.toml --all -- --check` | Clean | `0` |
| `cargo clippy --manifest-path runtime/Cargo.toml --workspace --all-targets -- -D warnings` | Clean (`pedantic`, `unwrap_used`, `expect_used`, `panic` = `deny`) | `0` |
| `cargo test --manifest-path runtime/Cargo.toml --workspace --locked` | **`54 passed, 0 failed`** (`runtime-core` 34, `runtime-windows` 11, `supervisor` integration 6, `broker` 3) | `0` |
| `cargo build --manifest-path runtime/Cargo.toml --workspace --locked` | Clean (`runtime/target/debug/thefactory-supervisor.exe`) | `0` |
| `cargo deny --manifest-path runtime/Cargo.toml check` | `advisories ok, bans ok, licenses ok, sources ok` (`syn` 2/3 duplicate warning only) | `0` |
| `cargo audit --file runtime/Cargo.lock` | `96` dependencies scanned, **`0` advisories** | `0` |

### 2.2 Python Packaging & Services (`03.2`)

| Gate | Result | Exit Code |
| --- | --- | --- |
| `ruff check` (all owned Python files) | `All checks passed!` | `0` |
| `mypy` (`shared_runtime` + edited service modules) | `Success: no issues found in 31 source files` | `0` |
| `pytest` (6 suites: phase3, pillar7, v280 hardening, crypto_signing_unit, services_coverage_80, agent_harness_phase3) | **`130 passed`** | `0` |
| Coverage (`shared_runtime.paths` / `shared_runtime.pki_bootstrap`) | `95%` / `92%` (`93.10%` combined) | `0` |
| Wheel build smoke test | `thefactory-3.1.1-py3-none-any.whl` built into temp scratch dir (clean repo) | `0` |

### 2.3 Durable Spend Reservations & Live PG16 Concurrency (`03.3`)

| Gate | Result | Exit Code |
| --- | --- | --- |
| `ruff check` (all 4 Python files, `C901 <= 10`) | `All checks passed!` | `0` |
| `mypy` (`spend_reservations_db.py`, `llm_cost_ledger.py`) | `Success: no issues found in 2 source files` | `0` |
| Offline `pytest` (`test_durable_spend_reservations.py`, `test_audit_a08_a10_a16.py`, `test_migrations_unit.py`, `test_llm_cost_ledger_unit.py`) | **`47 passed`** (`spend_reservations_db.py` coverage **`97.39%`** branch+line, 1 missed line: L39 direct fallback) | `0` |
| Live disposable PG16 (`test_storage_sql_postgres.py`) | **`8 passed in 2.77s`** — `V001-V022` schema/indexes + idempotent re-apply; **`20`-way concurrency across `2` spawned processes x `10` threads** (`multiprocessing.Barrier(2)`) under `$1.00` cap (`$0.10` each) -> strictly **`10` `(True, 'reserved')`**, **`10` `(False, 'spend_cap_exceeded')`**, sum `$1.00`; idempotent replay, `reserved -> settled`, `reserved -> released`, `reserved -> ambiguous` (blocks `list_ambiguous_reservations` and cap even after lease expiry, resists release), expired `reserved` frees lease, `reconcile_ambiguous_reservation` clears blocker | `0` |
| Test container cleanup | `docker rm -f thefactory-p3-pg-test` verified empty (`LEFTOVER=''`); `thefactory-app-*` stack healthy and untouched | `0` |

---

## 3. Live CLI & Determinism Verification (Windows 11 Home x64, Sanitized)

All checks executed locally against `runtime\target\debug\thefactory-supervisor.exe` and `.venv\Scripts\python.exe`. Zero usernames, SIDs, or user-profile paths were captured (`sanitized: true`).

### 3.1 `--probe-json` (exit `0`)

- `protocol_major.protocol_minor`: `1.0`, `status: "ok"`, `error_code: "none"`
- `os_caption`: **`"Microsoft Windows 11 Home"`** (Phase 02 follow-up fixed)
- `arch`: `"x86_64"`, `is_admin`: `false`
- `whpx_available`: `true`, `hcs_status`: **`"access_denied"`** (Phase 02 follow-up fixed), `hyperv_wmi_status`: `"skipped_native_whpx"`, `recommended_backend`: `"whpx"`
- `free_ram_mb`: `19982.2`, `free_disk_gb`: `170.2`
- `port_conflicts`: `[8100, 8101, 8102]` (live `v3.1.1` stack listeners detected)
- `excluded_port_range_count`: `9` (`2869`, `8884`, `50000-50059`, `51152-51251`, `51352-51451`, `51552-51651`, `55510-55609`, `56679-56778`, `63564-63663`)

### 3.2 `--validate-manifest` (both exit `0`)

| Profile | Resident Services | Enabled Services | Resident RAM | VM Cap | Hard Max VM Cap | Migration / Scheduler Owner | Hermetic |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `company-lite` | `14` | `13` | `5,184 MB` | `5,888 MB` | `6,144 MB` | `orchestrator` / `orchestrator` | `true` |
| `full-6db` | `17` | `17` | `9,280 MB` | `10,304 MB` | `12,288 MB` | `orchestrator` / `orchestrator` | `true` |

Startup orders verified acyclic:
- `company-lite`: `jaeger`, `postgres`, `pgbouncer`, `qdrant`, `redis`, `audit-worker`, `orchestrator`, `api-gateway`, `dashboard`, `pod-a-worker`, `pod-b-worker`, `pod-c-worker`, `pod-d-worker`, `protocol-bus-mcp`
- `full-6db`: `jaeger`, `neo4j`, `postgres`, `pgbouncer`, `qdrant`, `redis`, `audit-worker`, `protocol-bus-mcp`, `seaweedfs`, `milvus`, `orchestrator`, `api-gateway`, `dashboard`, `pod-a-worker`, `pod-b-worker`, `pod-c-worker`, `pod-d-worker`

### 3.3 `--plan-drain company-lite` (exit `0`)

Total budget: **`30,000 ms` / `30,000 ms`**, `retry_after_seconds: 5`, `5` ordered phases (`SIGTERM` -> `SIGKILL`):

| Phase | Name | Budget (ms) | Cumulative Deadline (ms) | Services |
| ---: | --- | ---: | ---: | --- |
| 1 | `api_intake_stop` | `1,000` | `1,000` | `dashboard`, `api-gateway` (`700`/`900 ms`) |
| 2 | `redis_intake_stop` | `5,000` | `6,000` | `protocol-bus-mcp`, `pod-d-worker`, `pod-c-worker`, `pod-b-worker`, `pod-a-worker` (`3,800`/`4,000 ms`) |
| 3 | `job_vm_drain_and_destroy` | `12,000` | `18,000` | `[]` *(slot reserved for Phase 04 ephemeral Job VMs)* |
| 4 | `spend_audit_otel_flush` | `5,000` | `23,000` | `orchestrator` (`3,800`/`4,000 ms`), `audit-worker` (`2,800`/`3,000 ms`) |
| 5 | `store_flush_and_shutdown` | `7,000` | `30,000` | `redis` (`2,800`/`3,000 ms`), `qdrant` (`2,800`/`3,000 ms`), `pgbouncer` (`1,300`/`1,500 ms`) before `postgres` (`3,800`/`4,000 ms`), `jaeger` (`enabled: false`, `1,800`/`2,000 ms`) |

### 3.4 Deterministic Config Double-Build Verification (exit `0`)

- Command: `.venv\Scripts\python.exe scripts/generate_service_configs.py --manifest contracts/runtime/v1/service-manifest.company-lite.json --verify-deterministic`
- Output: **`OK: deterministic MANIFEST.sha256 verified (30 files)`**

---

## 4. Remaining Scope & Phase 04 Handoff

- **Pending Phase 04 Job VM integration:** Booting all supervised services simultaneously inside the Trusted Linux VM guest and executing full end-to-end build/repair mission traversals across the Trusted VM and ephemeral Job VMs (populating drain phase 3 `job_vm_drain_and_destroy`) remain pending Phase 04.
- **Cutover flag default:** `DURABLE_SPEND_RESERVATIONS_ENABLED` defaults to `false` to keep the legacy in-memory path untouched until Phase 05/08A cutover; `LOCAL_SINGLE_TENANT_DESKTOP` and `LOCAL_ONLY_LLM_ENFORCED` remain explicit opt-ins.
- **Deferred external gates:** Multi-SKU Windows validation, privileged broker multi-user UAC/code-signing tests, and PE signing remain tracked on the Microsoft Partnership Make-Ready List in [CURRENT_TODO.md](../CURRENT_TODO.md).
