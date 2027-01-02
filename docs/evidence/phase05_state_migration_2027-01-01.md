# Phase 05 Reversible State Migration & Recovery Evidence (2027-01-01)

Document version: 1.0.0
Last updated: 2027-01-01
Status: Draft
Audience: Maintainers, swarm coordinators, implementation agents and reviewers

- **Branch / Base Commit:** `v4/phase-5-reversible-state-migration` (base `HEAD` `abe442795f776386f0d8de6c9856d9923dfb6538`, `pyproject.toml` version `3.1.1`)
- **Prior Merged Checkpoints:**
  - **PR #860 (`1ecb7a0e84264f6aaa9c0fbaa427bfdc1755bdb1`):** Phase 03 supervised trusted services + Phase 0/2/3 audit remediation (**33/33 CI green**).
  - **PR #861 (`0948a6fd4143a64afae06efa44e70ee9104fe9cb`):** Phase 04 disposable Job VM & dependency intake isolation (**33/33 CI green**).
  - **PR #862 (`bce3c37b434074ed2e60e2335c3144975f63da3f`):** 49 Phase 3/4 audit fixes (**33/33 CI green**).
  - **PR #863 (`abe442795f776386f0d8de6c9856d9923dfb6538`):** 7 final Phase 4 fixes (**33/33 CI green**).
- **Work Orders Covered:**
  - `05.1` — Inventory, `v3.1.0` Pillar 1–7 (`V018`–`V021`) + `V022` `llm_spend_reservations`, Git bare hubs + worktree `.git` pointer refusal, `%APPDATA%\theFactory Mission Control\` host state, `AUD-21` quiesce barrier, and `AUD-24` `DSAR_MISSION_ERASED` replay + `MissionDekRegistry` crypto-shredding
  - `05.2` — Streaming `TFBENV01` 64 KiB `AES-256-GCM` envelope encryption (`Argon2id` + raw KEK + live Windows DPAPI wrap/unwrap via `supervisor`) and `backup_full_stack.py` `--transport {compose,direct}` refactor
  - `05.3` — Draft 2020-12 `migration-state.schema.json`, Rust `MigrationPhase` / `ConsistencyLevel` / `WorkspaceFenceLock` (`AUD-35`) / `cutover_committed_at` (`AUD-40`), DPAPI DEK CLI verbs, pre-restore gates, and idempotent double-import
  - `05.4` — Reconciliation (counts/costs, SHA-256 hash chains, PG sequence checks, `V016`/`V017`/`V021` trigger verification, `V3_TO_V4_MIGRATION_COMMITTED` tombstone), `GAP-28` cold/offline recovery (`crash_consistent`), and 8-subcommand dry-run-default CLI
- **Companion Machine-Readable Artifact:**
  - [phase-05-exit.json](phase-05-exit.json)
  - Prior phase baseline: [phase04_job_vm_isolation_2027-01-01.md](phase04_job_vm_isolation_2027-01-01.md)

> **Honest scope note:** All Phase 05 deliverables, live Python↔Rust cross-checks, live Windows DPAPI round-trips, and disposable PostgreSQL 16 (`V001`–`V022`) migration rehearsal passed locally. **Live customer v3 Docker Desktop volume migration rehearsal and Enterprise KMS/TPM hardware escrow are NOT claimed tested here and remain deferred to real deployment / Microsoft Partnership Make-Ready testing in [CURRENT_TODO.md](../CURRENT_TODO.md).**

---

## 1. Deliverables Summary (`05.1`–`05.4`)

### 1.1 Inventory & Quiesce Barrier (`05.1`, `GAP-27`, `AUD-21`, `AUD-24`)

- `services/orchestrator/orchestrator/state_migration.py` (`889` lines):
  - Covers `v3.1.0` Pillar 1–7 PostgreSQL tables (`V018`–`V021`) plus `V022` `llm_spend_reservations`.
  - Exports/inventories Git bare hubs and refuses live `git worktree` `.git` pointer files verbatim across OS/drive paths.
  - Inventories host `%APPDATA%\theFactory Mission Control\` state: `vault/vault.json`, `vault/vault-admin-key.dpapi` (`same_user_dpapi_only: true`), `backend.env`, `embedded-port.json`, and `bound-repos.json`.
  - Tracks special stores: undeclared `minio-data`, `postgres-wal-archive`, and Neo4j `workspace_code_graph` (`dump` / `rebuild_from_git`).
  - Implements `AUD-21` quiesce barrier blocking cutover/export on ambiguous spend reservations.
  - Implements `AUD-24` `DSAR_MISSION_ERASED` tombstone replay after DR restore and `MissionDekRegistry` per-mission crypto-shredding.

### 1.2 Encrypted Streaming Snapshot (`05.2`, `AUD-08`, `AUD-24`, `GAP-27`)

- `shared_runtime/backup_encryption.py` (`827` lines after `#296` positional hex CLI alignment; zero new dependencies):
  - `TFBENV01` 64 KiB streaming `AES-256-GCM` envelope with `base_nonce ^ chunk_index`, `is_final` flag, `header_sha256` bound in every chunk and trailer AAD, and domain-separated trailer binding `artifact_sha256` + `chunk_count` + `plaintext_bytes`.
  - `Argon2id` passphrase KDF enforcing `MIN_ARGON2_MEMORY_KIB=65536`, `MIN_ARGON2_ITERATIONS=3`, `MIN_ARGON2_LANES=4` on both encrypt and decrypt (empty passphrase rejected), plus 32-byte raw KEK wrapping.
  - Symlink/reparse rejection, atomic `0o600` sibling `.tmp` writes cleaned up on any error, `dpapi_wrap_dek_via_supervisor` / `dpapi_unwrap_dek_via_supervisor` (list argv, `shell=False`, timeout, temp cleanup), and `MissionDekRegistry` with `crypto_shred_mission(mission_id)`.
- `scripts/backup_full_stack.py` (`897` lines; backwards-compatible `--dry-run` & `--transport compose` defaults):
  - Added `--transport {compose,direct}` (zero `docker` calls in `direct`), `%APPDATA%\theFactory Mission Control\` selective `host_state_archive` discovery (skipping `sandbox-workspace`/`dep-cache` caches while preserving explicit `--vault-path`), `--consistency {application_consistent,crash_consistent}`, `--snapshot-epoch`, `--pg-lsn`, `--minio-data-dir`, `--wal-archive-dir` (`auto_delete: false`), and `--encrypt` (env vars `BACKUP_ENCRYPTION_PASSPHRASE` / `BACKUP_ENCRYPTION_KEK_HEX` only; deletes plaintext outputs after encryption).
- Companion tests: `tests/scripts/test_backup_encryption.py` (`408` lines), `tests/scripts/test_p2_backup_dr_remediation.py` (`817` lines), `tests/scripts/test_backup_dr_scripts.py` (`89` lines).

### 1.3 Restore, State Machine & Fencing (`05.3`, `AUD-08`, `AUD-21`, `AUD-35`, `AUD-40`, `GAP-28`)

- `contracts/runtime/v1/migration-state.schema.json` (documented in `contracts/runtime/README.md`) — Draft 2020-12, `additionalProperties: false`, `schema_version: "1.0.0"`, `MigrationStateRecord` + `$defs/WorkspaceFenceLock`. Enforces `application_consistent` + required `cutover_committed_at` when `phase == "committed"` and forbids `cutover_committed_at` before commit.
- `runtime/crates/runtime-core/src/migration_state.rs` (`1089` lines; zero new crates, zero `unsafe`): `MigrationPhase` monotonic state machine (`inventoried -> exported -> verified -> restoring -> reconciling -> committed`, any pre-commit phase `-> aborted`, no transitions out of `committed`/`aborted`), `ConsistencyLevel` rejecting `crash_consistent` on `committed` or live cutover, `AUD-35` `WorkspaceFenceLock` + `check_fence_allows_write`, `AUD-40` `cutover_committed_at` point-of-no-return, `archive_manifest_sha256` idempotency lock, strict RFC 3339 timestamps, and atomic `save_atomic` / capped `load` rejecting symlinks, NTFS reparse points/junctions, non-regular files, and oversized files.
- `runtime/crates/runtime-windows/src/dpapi.rs` (`610` lines): `wrap_dek_file_dpapi` and `unwrap_dek_file_dpapi` with strict 32-byte/64-hex DEK validation, `zeroize::Zeroizing` buffers, atomic `create_new(true)` writes, symlink/NTFS reparse rejection, and capped reads.
- `runtime/crates/supervisor/src/{lib.rs,main.rs}` — 4 CLI verbs returning secret-free JSON receipts: `--validate-migration-state`, `--check-workspace-fence`, `--wrap-dek-dpapi`, and `--unwrap-dek-dpapi`, with integration tests in `runtime/crates/supervisor/tests/integration.rs`.
- Pre-restore gates enforce free disk space, schema range, archive digest integrity, and consistency level, with idempotent double-import behavior verified.

### 1.4 Reconciliation, Cold Recovery & CLI (`05.4`, `AUD-22`, `AUD-40`, `GAP-28`)

- `services/orchestrator/orchestrator/state_migration_reconcile.py` (`766` lines):
  - Reconciles tenant/project counts and cost totals.
  - Verifies SHA-256 hash chains across `agent_action_events`, `mission_audit_reports`, and `llm_usage_events`.
  - Verifies PostgreSQL sequence advancement past max legacy IDs.
  - Confirms `V016`/`V017`/`V021` immutability triggers before opening non-migration writers.
  - Appends signed `V3_TO_V4_MIGRATION_COMMITTED` tombstone.
  - Supports `GAP-28` cold/offline recovery strictly marked `crash_consistent`.
- `scripts/migrate_v3_to_v4.py` (`373` lines):
  - 8 subcommands (`inventory`, `export`, `verify`, `restore`, `reconcile`, `cutover`, `rollback`, `cold-recover`), dry-run by default.
  - Refuses secret flags on argv (`exit 2`), reading `MIGRATION_PASSPHRASE` / `MIGRATION_KEK_HEX` from env only.
- Companion test suite: `tests/services/test_phase5_state_migration.py` (`685` lines, incl. live PG16 rehearsal gated on `STORAGE_SQL_POSTGRES_URL`).

---

## 2. Interop Defects Caught & Fixed During Verification (`#294` → `#296`)

Live Python↔Rust cross-checks against compiled `runtime/target/debug/thefactory-supervisor.exe` caught 2 contract mismatches before doc closeout:

| ID | Defect Caught (`#294`) | Fix Applied & Re-Verified (`#296`) |
| --- | --- | --- |
| `P5-INTEROP-01` | `_run_supervisor_dpapi` in `shared_runtime/backup_encryption.py` sent raw binary bytes with `--input`/`--output` flags, while `supervisor` CLI expects positional hex paths (`<in-hex-file> <out-file>` / `<in-file> <out-hex-file>`). | Updated `_run_supervisor_dpapi` to positional argv with strict 64-char ASCII hex DEK encoding/decoding and temp cleanup in `finally`; added live Windows `test_supervisor_dpapi_live_roundtrip` — **PASS**. |
| `P5-INTEROP-02` | `check_fence_allows_write` in `services/orchestrator/orchestrator/state_migration.py` checked `min_epoch < lock.cutover_epoch`, inverted relative to Rust `migration_state.rs` (`lock.cutover_epoch < min_epoch`). | Aligned Python predicate with Rust (`lock.cutover_epoch < min_epoch`, still denying `caller_owner != lock.owner`); added live `test_check_fence_allows_write_matches_supervisor_cli` covering `(v4, 0/4/5/6)` and `(v3, 0/5)` — **PASS**. |

---

## 3. Automated Verification Gates

### 3.1 Rust Workspace (`runtime/`)

| Gate | Result | Exit Code |
| --- | --- | --- |
| `cargo fmt --manifest-path runtime/Cargo.toml --check` | Clean | `0` |
| `cargo clippy --manifest-path runtime/Cargo.toml --workspace --all-targets --locked -- -D warnings` | Clean | `0` |
| `cargo test --manifest-path runtime/Cargo.toml --workspace` | **`118 passed, 0 failed, 0 ignored`** (`broker`: `3`, `runtime-core`: `79`, `runtime-windows`: `18`, `supervisor` lib: `0`, `supervisor` bin: `3`, `supervisor` integration: `15`, doc-tests: `0`) | `0` |
| `cargo deny --manifest-path runtime/Cargo.toml check` | `advisories ok, bans ok, licenses ok, sources ok` | `0` |
| `cargo audit -f runtime/Cargo.lock` | `96` crates scanned, **`0` vulns** | `0` |

### 3.2 Live Python↔Rust Cross-Checks (`thefactory-supervisor.exe`)

| Cross-Check | Result |
| --- | --- |
| `--validate-migration-state` (committed `application_consistent` record) | **PASS** (`RC=0`) |
| `--check-workspace-fence` matrix (`v4` `0`/`4`/`5`/`6` + `v3` `0`/`5`) | **PASS** (after `min_epoch` fix in `#296`) |
| `--wrap-dek-dpapi` / `--unwrap-dek-dpapi` live Windows DPAPI round-trip | **PASS** (after positional hex CLI fix in `#296`) |

### 3.3 Python, Mutation, Disposable PG16 & Hygiene

| Gate | Result | Exit Code |
| --- | --- | --- |
| `ruff check` (Phase 05 Python files) | Clean (`All checks passed!`) | `0` |
| `mypy` Win32 + `--platform linux` (production Python files) | Clean (`0` issues) | `0` |
| Targeted interop pytest (`test_backup_encryption.py`, `test_phase5_state_migration.py`, `test_enterprise_structural_guards.py`) | **`32 passed, 1 skipped`** (`test_live_pg16_phase5_migration_rehearsal` skipped without `STORAGE_SQL_POSTGRES_URL`) | `0` |
| Full Phase 05 offline pytest suite (`#294`) | **`62 passed, 1 skipped`** | `0` |
| `scripts/run_mutation_check.py --min-score 80 --max-mutants-per-file 6` | **`66/79 = 83.5%` PASS** | `0` |
| Disposable PG16 `V001`–`V022` (`test_storage_sql_postgres.py` + `test_durable_spend_reservations.py` + `test_phase5_state_migration.py`) | **`41 passed, 0 skipped`** (`test_live_pg16_phase5_migration_rehearsal` **PASS**, `0` leftover containers) | `0` |
| Secret scan on diff + untracked Phase 05 files | **`0` hits** | `0` |

---

## 4. Remaining External Scope

- Live customer `v3` Docker Desktop volume migration rehearsal (including real user `%APPDATA%` / `minio-data` / `postgres-wal-archive` volumes) remains deferred to real deployment / **Microsoft Partnership Make-Ready List** testing in [CURRENT_TODO.md](../CURRENT_TODO.md).
- Enterprise KMS and TPM hardware key escrow remain deferred to enterprise deployment / partnership qualification.
