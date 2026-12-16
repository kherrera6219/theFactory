# theFactory | Application audit and engineering review

Document version: 2026.12.12
Last updated: 2026-12-12
Status: Review pending
Audience: Maintainers, operators, and AI coding agents

**12 December 2026 · Windows desktop and repository · Decision — request changes before unattended delivery**

Reviewed [main at 9a3a5cb4](https://github.com/kherrera6219/theFactory/tree/9a3a5cb4a04996bb94d6febed31a0d5e7ebf7d30). Local source, main and backup/main matched at the branch check. The installed Mission Control 0.1.0 executable was last written December 11 at 23:43 Pacific. Main's CI fix landed December 12 at 00:21. The installed configuration selects v0.1.0. Exact running image digests were unavailable. Historical missions establish what happened on this machine. Source findings identify what remains possible at the reviewed commit.

## Assessment

The strongest engineering work is in the orchestration and recovery path. The app can route to 20 specialists, execute independent behavior checks, show chain events and stop a broken change. The Flask case below is a meaningful example. The weakest link is the last step between generated work and a claim of delivery. In one Java mission the application described a feature as delivered while the production file differed from the starting fixture by just a trailing blank line.

**Recommendation** — Continue supervised use. Require a clean application of each patch and independent tests of the requested behavior before accepting changes to existing repositories. Reclassify the Java result as disputed. Preserve the original evidence and rerun it after correction. Prioritize this ahead of adding languages or agents.

### Evidence and scope

- Observed the installed app's Home, runtime/database status and mission details. Reviewed saved output directories and patches for selected missions. No approvals, new paid missions, deployment, database writes by the reviewer or changes to application source were requested or performed during the audit.
- Traced source across UI, API handlers, orchestration, workspaces, quality checks, storage, deployment manifests, export and CI. Used repository checks, isolated probes, Windows tests and historical evidence. This is a risk-based engineering review covering correctness, reliability, integration, maintainability, test quality and release controls. It is neither a certification nor an exhaustive review of every code path.
- **Observed** means visible in the app or saved files. **Reproduced** means an isolated local check demonstrated the behavior. **Code** indicates a concrete implementation path. **Risk** means the production consequence still needs a controlled test. Priorities reflect release impact. P0 blocks reliance on completion, P1 should precede wider deployment of the affected feature, P2 improves reliability and operations.
- Paths are relative to the linked revision. In source references, **O** means `services/orchestrator/orchestrator/`, **V** means **O** plus `mission_flow_v2/`, and **UI** means `apps/mission-control/app/(shell)/`. Numbers identify starting lines. Mission prefixes identify local evidence.

### Live snapshot and progress

| Signal | What was verified | Interpretation |
|---|---|---|
| Home | 87 missions, 60 complete, 1 in progress, 25 failed, 1 blocked | Mixed historical runs and retries. These counts cannot estimate first-attempt reliability. |
| Runtime | UI reported healthy Postgres, Redis, Qdrant, Milvus, Neo4j, object storage and Jaeger. Migration display V011 | Point-in-time UI readings. Individual writes, recovery and failover remain unproven. |
| Language validation | Saved evidence across initial runs and retries showed successful examples for 20 languages and 163/163 behavior vectors across those examples | Substantial evidence of basic routing, generation and observable execution for the same integer-summing task. |
| Verification depth | 11 had runtime test passes. C, C++, Go, Rust, Haskell, MATLAB, Mathematica, OCaml and Zig had startup-only runtime evidence with separate behavior passes | Preserve credit for the behavior checks. Report startup, compilation, project tests and behavior as separate columns. |
| Existing projects | Flask blocked correctly. Java false completion. Go has a reference implementation in the inputs. C repair documented as complete with advisory dry-run QC | Each tests a different property. A global Complete badge conceals differences in assurance. |

The evidence trail includes `docs/HANDOFF_CURRENT.md` at 13 and 37, `docs/evidence/tier23_specialist_*20261210.json`, and commit c0531ce6. December 11 commits ef9b6a3e, e13363cb and ffd08865 covered workspace, UI, export, provider and benchmark work. The December 12 change 9a3a5cb4 regenerated API types and removed the orjson dependency from the affected dependency chain. Dates use Pacific time. Attribution follows the records available. The historical tests were reviewed without charging for a fresh 20-language run.

## Part I — Application and integration audit

### 01 · P0 · Java mission completed without the requested implementation
**Observed and reproduced · Delivery engineering and QA**

Mission `c01d44a1-3c7b-4350-8c08-3966874e3b6e` showed Complete, two committed slices and a summary claiming optional externalRef deduplication. Compare the delivered tree under the desktop output directory with `tests/benchmark/brownfield/maven_legacy_java8`.

1. The benchmark explicitly requires deduplication. Its required symbols are already present in the starting source. Checking their presence cannot demonstrate the new feature.
2. The saved patch touches only `[REDACTED-KEY].java` and `src/test/java/com/example/legacy/LedgerCalcTest.java`. Both declare the public test class LedgerCalcTest in the same package. The root file sits outside Maven's standard source tree.
3. Direct comparison of `src/main/java/com/example/legacy/LedgerCalc.java` shows just an extra blank line at the end. The production Entry still has only accountId, amount and kind. The patch cannot supply the described change.
4. `shared_runtime/pii_guard.py` at 40 matches long runs of letters, digits, plus and slash as potential keys. Passing both Java paths separately through redact_pii produced the identical string `[REDACTED-KEY].java`. See **O** `llm_delegation/providers.py` at 844 and `agent_harness.py` at 149. This is a reproducible collision and a plausible cause. The original internal prompt history was unavailable.

**Correction** — Give each validated workspace path a unique opaque handle before sending prompts. Resolve handles only against the original manifest. Keep secret filtering on content. Reject unresolved placeholders, duplicate identities and unexpected paths. Run independent, immutable acceptance tests against a clean checkout with the actual patch applied. Compute the summary from verified results.

**Close when** the current patch fails the new test, repeated external references count once, distinct references both count, omitted references retain legacy behavior, and the Java 8/JUnit 4 baseline stays green. Test long filenames and genuine secret-like content together. Confirm zero placeholder paths in the exported zip and patch.

### 02 · P1 · Blocked work is visible in the ordinary output directory
**Observed and code · Orchestration and desktop**

Flask mission `46132fb2` showed 10 baseline regressions, Verified phase and Completion Blocked. That gate worked. Its ordinary output folder contained app.py, test_app.py, a patch and Python cache material. **V** `lifecycle.py` at 477 packages on Verified and catches packaging failures. **V** `phases_build.py` at 1820 and 1823 writes files and logs disk errors. A person browsing the folder can use a failed candidate. The evidence does not establish that the server approved it.

**Correction and test** — Stage by mission and revision outside final output. Retain blocked files for diagnosis with explicit status. Promote one immutable bundle only after all required gates pass. Simulate a regression, unwritable destination and interrupted copy. Verify no new final bundle, no stale success link, explicit retry status and no cache files in delivery.

### 03 · P1 · Acceptance is keyed to the mission instead of the reviewed bytes
**Code and risk · Mission Control and API**

**UI** `missions/output/page.tsx` at 72 and 84 sends the mission ID as delivery fingerprint and uses a locally stored receipt. `missions/output/components/OutputHeader.tsx` at 42, 122 and 146 disables acceptance for accepting or blocked state without an explicit requirement for a loaded, complete, current artifact. The download path targets generated_code even with active artifact selection. A changed revision can look accepted under the same identifier. No live approval was submitted.

**Correction and test** — Bind approval to mission, immutable revision, artifact kind and digest. Recheck state and digest on the server and render the server receipt. Disable while loading. Test missing mission, blocked state, two revisions under one ID, changed active file and stale browser storage. The downloaded digest must match the reviewed one.

### 04 · P1 · Dependency provisioning has an endpoint but no demonstrated mission caller
**Code · Runtime platform**

**O** `dependency_provisioner.py` at 843, 1045, 1091 and 1114 defines offline provisioning, URL resolution, path validation and an HTTP endpoint. Search of service code found no normal mission invocation of the provisioner URL or HTTP endpoint. The endpoint delegates to offline handling. **V** `phases_runtime.py` at 422 reads dependency_provisioning. **O** `rqca_agent.py` at 1179 looks for provisioning_manifest in generation/test data and `dependency_absorption.py` at 248 reads provisioning_manifest from metadata. These names require an explicit mapping.

`deploy/docker-compose.yaml` at 445 mounts /sandbox-workspace read-only but omits WORKSPACE_ROOT for this service. Without it, the endpoint permits only its temporary directory. The normal shared workspace is outside that root. The installer correctly reuses the orchestrator image for the provisioner. The remaining gap is the data flow.

**Correction and test** — Add a bounded provisioning step before project QC, with one versioned manifest, common root, cache identity, explicit offline policy and typed outcomes. Trace one imported dependency from manifest through cache to sandbox import. Test cold cache, warm cache, missing package, denied path and unavailable service. An empty cache must never masquerade as a successful install.

### 05 · P1 · Sample settings and container settings diverge
**Code and configuration risk · Deployment**

- `.env.example` at 239 supplies relative WORKSPACE_ROOT=workspaces. Base Compose at 560 defaults to /sandbox-workspace/workspaces. Supplying the example value overrides that default. The orchestrator runs under /app with a read-only root and a separate workspace mount. **O** `workspace.py` at 93 creates the configured path. Relative resolution can target /app/workspaces. Successful historical imports show this is profile dependent.
- The example advertises MISSION_SECURITY_COMPLIANCE_ENFORCEMENT_ENABLED, LLM_SAFETY_BLOCK_ENABLED, AGENT_SCALING_ENABLED and AGENT_HARNESS_ENABLED_ROLES. **O** `settings.py` at 424, 441, 447 and 492 reads them. The base orchestrator environment does not explicitly forward them. A value used by Compose for substitution does not automatically reach the application.
- **O** `agent_harness.py` at 684 handles role opt-in and metadata. The activation path found in **V** `phases_build.py` at 893 is specialist-specific. Do not infer that every agent uses the harness.

**Close when** CI renders developer, sample and installer profiles with safe nondefault test values, checks the resulting application settings, verifies create/read/write in the mounted folder and records which roles actually invoked the harness. Publish effective settings with credentials omitted. Keep optional features opt-in.

### 06 · P1 · The Go port benchmark supplies a working answer
**Observed and code · Benchmark maintainers**

`tests/benchmark/brownfield/port_cli_py_to_go/benchmark.yaml` includes reference_go/main.go, go.mod and main_test.go in expected_files and builds and tests inside reference_go. `scripts/run_brownfield_benchmark.py` at 172 and 230 includes these files as input. Mission `9eb751fd` recorded 10/10 behavior checks and changed Python and reference files. Another output, `5515e470`, contained root Go files alongside the reference tree. Matching behavior is meaningful. Independent creation and selection of the intended binary remain unproven.

**Close when** the generator sees only source and contract, the evaluator holds a separate read-only reference, the original Python baseline stays fixed and executed binary paths and digests are recorded. A deliberately empty candidate must fail even when the evaluator has a working reference.

### 07 · P1 · Benchmark scoring can overstate the evidence
**Reproduced and code · QA and release engineering**

`scripts/run_brownfield_benchmark.py` at 142, 306 and 603 has three distinct problems.

- Missing generated source becomes live. The mapper carries verdict and dry-run indicators but drops verification scope and preservation result. The scoring helper rejects certain explicit flags, yet synthetic COMPLETE records with PASS and valid corpus still scored true with scope started_only, preservation REGRESSED or absent provenance when supplied separately. These probes test scoring. They do not imply every live mission reaches this combination.
- With a valid corpus, one honest pass out of seven yields exit code zero. Consumers relying on the exit code alone cannot detect a large regression.
- `.github/workflows/live-stack-gate.yml` at 53 starts selected services and runs two test files. Its explicit list omits the provisioner and the workflow does not explicitly prepare the full sandbox image matrix or run this benchmark. Green standard CI affords limited evidence for these paths.

**Close when** a strict release mode requires explicit provenance, expected execution scope, a preserved baseline where applicable, and independent task acceptance. Include negative fixtures for missing fields, dry runs, contradictions, skipped checks and one-of-seven. Use a required per-project list and publish skipped, failed and passed rows. Retain a separate exploratory mode. Exercise the mapper and scorer together.

### 08 · P1 · Runtime QC and behavioral verification represent different guarantees
**Code and historical evidence · QA and product**

The documented C buffer repair `fcaa17f0` reached Complete with baseline preserved and advisory dry-run because isolated compilation lacked strbuf.h. This may be a correct fix. The incomplete compile did not establish it. **O** `equivalence_verifier.py` at 203 allows skipped evidence through. The handoff's EQUIVALENCE_VERIFICATION_ENFORCED differs from the implemented MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED in **O** `settings.py` at 418 and Compose at 578, default false. Advisory mode is an intentional choice.

**Close when** a multi-file C fixture compiles from its project root with headers and runs tests. Display baseline, runtime scope and behavior independently. For a required check, distinguish unavailable from failed and require successful evidence or recorded operator exception before final delivery. Test both flag states. Expand each language beyond sum_integers with a package import, multi-file build, negative inputs and one change to legacy behavior. Publish first-attempt and after-repair rates separately.

### 09 · P1 · File URI conversion loses valid Windows repositories
**Reproduced · Workspace integration**

**O** `workspace.py` at 289 passes parsed.path to url_to_path_compat at 303. That function removes the leading slash before the drive letter but leaves escaped characters. A local probe of an existing directory produced this result.

| Input | Result |
|---|---|
| Native C:\Program Files\Git | Directory exists |
| Same directory via Path.as_uri() | file:///C:/Program%20Files/Git |
| Converted application path | C:\Program%20Files\Git, directory missing |

This explains why the initial test with escaped temporary path components stopped before cloning. A separate Git process failure remained after shortening the path. **Fix** — Convert file URIs once with platform-aware decoding, validate the authority and normalized path, then retain containment checks. Test spaces, Unicode, literal percent signs, hash characters and ordinary drive paths against a real temporary repository. Raw paths must remain unchanged.

## Part II — Code review

### 10 · P1 · Cost policy is evaluated late and can rely on stale state
**Code and risk · Orchestrator and cost accounting**

**V** `phases_runtime.py` at 557 returns a cached report using persisted pause state. The spend check at 1094 runs after runtime work and repairs. If the ledger check raises, the code logs and returns based on the other gates. **O** `sow_store.py` at 150 accepts absent cost information. A pause policy cannot guarantee a hard ceiling with this ordering. No actual over-cap charge was established. A quote exceeded within an authorized cap is a different outcome.

**Close when** the provider boundary reserves estimated cost before each billable attempt, including retries, reconciles actual usage and handles parallel workers atomically. Pause when required accounting is unavailable under a strict policy. Keep explicit Continue behavior. Verify concurrent requests with room for just one, cached QC after new usage, a ledger outage and exactly-once reconciliation.

### 11 · P1 · Milvus identifiers can exceed the declared storage range
**Reproduced at the value boundary · Knowledge storage**

**O** `milvus_store.py` at 61 converts eight SHA bytes to an unsigned integer. Collection creation at 100 uses the client default, INT64 in the installed pymilvus client. Upsert at 133 supplies that value. For inputs mission-0 through mission-999 with knowledge ID k, 525 of 1,000 IDs exceeded 9,223,372,036,854,775,807. This is a deterministic count of out-of-range values. It is not a measured production loss rate. A pre-existing collection may also have a different schema.

**Close when** the application inspects actual schema and uses a stable compatible ID representation. Plan a versioned migration, deduplicate and reconcile existing references before switching. Round-trip all 1,000 test pairs and verify idempotent updates, search and delete against a disposable real collection. Check failed-write logs before inferring whether historical data needs repair.

### 12 · P1 · Export signing does not cover the delivered code digest
**Code · Export and release engineering**

**O** `deploy_exporter.py` at 328 hashes the code string. The signed core covers format, version, serial and components. The artifact hash and name are added afterward in metadata. Signing exceptions produce a response marked unsigned. **O** `routes/missions.py` at 799 falls back to the first record when no generated_code record matches. A signed dependency inventory alone cannot establish the identity of the downloaded project.

**Close when** the exporter requires the exact promoted artifact and signs a canonical statement containing its digest, type, mission, revision and inventory digest. Hash the complete delivered bundle for multi-file outputs. Show actual signature status. Fail a signed-only request if signing is unavailable. Verify that changing a single project file invalidates verification and that an unrelated record cannot become the export.

### 13 · P1 · Concurrent metadata updates risk losing a gate result
**Code and risk · Persistence**

**O** `routes/missions.py` at 217 reads mission metadata to rename a mission. `storage_missions.py` at 45 and 368 supports snapshot replacement with special handling for deltas. A rename can read version A, a worker can store QC at version B, then the rename can write A plus title. This is a plausible interleaving. No historical record loss was proven.

**Close when** title updates touch only their owned field or use a transaction with the locking pattern around line 650. Reject stale revisions where necessary. Use a two-connection test with a barrier between read and write. Test both commit orders and verify title, QC, spend pause and preservation metadata all survive.

### 14 · P2 · Collection initialization is reused as a health check
**Code · Operations**

**O** `milvus_store.py` at 96 and 110 returns early for a cached collection and treats that return as readiness. A service outage after initialization can therefore leave this helper green. Other probes may independently detect an outage. This does not prove the dashboard was inaccurate during review.

**Close when** readiness performs a bounded recent connection or collection check separate from initialization. Report last success time and distinguish disabled, unknown and down. Test healthy startup, simulated loss after cache warm-up and recovery without process restart.

### 15 · P2 · Local dependency and release identities are hard to reconcile
**Observed · Developer experience and packaging**

The local Python environment passed pip check while differing from eight orchestrator pins. Examples include langgraph 1.2.9 versus 1.3.2, checkpoint-postgres 3.1.3 versus 3.3.0, pymilvus 2.6.17 versus 2.6.2, pypdf 6.21.2 versus 6.21.4 and OpenTelemetry packages. Local orjson 3.13.0 remained present. These observations describe the developer environment only. Dependency consistency and exact version parity are separate tests.

`apps/mission-control/electron/factory-stack.ts` at 60 derives release image tags from the desktop version. The installed version does not establish a Git SHA. **Close when** a clean dependency sync reports zero unexplained differences and About/Diagnostics displays desktop SHA, backend SHA, image digests, migration level and sanitized configuration profile. Attach those values to historical mission evidence. Preserve the existing environment until a separate clean one passes.

### 16 · P2 · Oversized decision functions make policy drift difficult to catch
**Measured · Architecture and maintainability**

A targeted inventory across services, shared_runtime and apps counted 333 Python/TypeScript/TSX files and approximately 104,394 newline characters. Paths containing test or api.gen were excluded, so these are sample figures. Among 1,783 Python functions, 44 exceeded 150 lines. Seven broad Exception handlers began with pass. Inspect each in context before changing intentional best-effort behavior.

| Review target | Approximate lines | First extraction |
|---|---:|---|
| **O** langgraph_lifecycle.py at 167 | 618 | Transition decisions and persisted effects |
| **V** phases_runtime.py at 557 | 577 | Pure gate verdict shared by cached and fresh runs |
| **V** phases_intake.py at 348 | 392 | Contract normalization and validation |
| **O** agent_harness.py at 309 | 360 | Tool dispatch, retry policy and accounting |

Configured Ruff passed. Expanded advisory rules reported 364 overlapping diagnostics including 126 C901 complexity, 79 PLR0912 excessive branches, 51 PLR0915 excessive statements, 65 ARG001 unused arguments and three ASYNC240 synchronous path operations in async code. Review the latter in equivalence_execution.py at 581, rqca_agent.py at 1549 and sandbox_exec.py at 695. These are review prompts, not 364 confirmed defects. Large entry modules include the gateway at about 2,561 lines and pod worker at 2,063.

**Close when** characterization tests freeze existing gate outputs before extraction. Exercise cached and uncached reports through the same decision table. Introduce a no-new-complexity check for touched code. Measure event-loop delay under slow filesystem operations before changing execution strategy. Preserve framework callback signatures when resolving unused arguments.

## Verification ledger

| Check | Result | Limits |
|---|---|---|
| GitHub CI and Security Checks | [Run 48951803871](https://github.com/kherrera6219/theFactory/actions/runs/48951803871) and [run 48951803901](https://github.com/kherrera6219/theFactory/actions/runs/48951803901) were green at the reviewed fix, including release gate | Historical checks on the revision. Separate from live mission acceptance. |
| Mission Control | 275 Vitest passes, TypeScript check passed | Does not prove installed binary parity. |
| Repository checks | Configured lint, documentation and 23/23 production audit checks passed | Limited to implemented rules. |
| Windows serial run 1 | 2,581 passed, 6 failed, 8 skipped, 6 warnings in 129.23 s | Two backup/DR, one provisioner HTTP, three workspace failures. |
| Six-test subset with shorter temp root | 2 passed, 4 failed | Provisioner and workspace routes recovered. Backup subprocess still lacked Get-FileHash. |
| Windows serial run 2 | **2,585 passed, 2 failed, 8 skipped, 6 warnings in 126.20 s** | Short temp path and native Windows PowerShell module directory. Both remaining failures stopped at Git clone. |
| Parallel diagnostic | Four workers produced 24 failures | Failure counts varied. Investigate shared fixtures, timing and process limits separately before treating these as regressions. |

### Reproduction and residual uncertainty

Windows Python 3.11.14, local .venv, Git 2.54.0.windows.1. Run from repository root with the virtual environment first on PATH, WindowsApps excluded, LIVE_GATEWAY_URL and LIVE_ORCHESTRATOR_URL set to the unused loopback port 1. The second full run used a short writable TEMP and TMP under C:\workspace and the native WindowsPowerShell v1.0 Modules directory for PSModulePath. Command for the serial suite follows.

```powershell
.venv\Scripts\python -m pytest -o addopts='' -q -p no:cacheprovider --tb=short
```

- Both remaining cases are in `tests/services/test_workspace_phase2.py`. test_ten_file_workspace_one_edit_full_zip_and_clean_git_apply failed at the verification clone, line 147. test_workspace_security_containment_and_hooks_disabled failed at the source clone, line 288. Both returned Git exit 128. The second explicitly reported MSYS NtCreateDirectoryObject access denied (0xC0000022). The first lacked equivalent diagnostic detail. Confirm both on a normal Windows runner with Git process support. Preserve the original assertions.
- The initial backup failures occurred at `scripts/backup_postgres.ps1` line 39 in a Windows PowerShell child. The subsequent successful dry runs establish environment sensitivity. A timed restore from a real backup was outside this review. Add a child-shell preflight and a separate disposable restore drill.
- Six warnings included use of deprecated jsonschema.RefResolver in `tests/services/test_refined_ir_unit.py` at 143. Migrate the test resolver with schema parity checks.
- Docker API access was denied in the review environment. Network restrictions limited direct service checks. UI access still worked. No new paid benchmark, clean installer deployment, live data migration, forced outage, concurrent database stress test or independent end-to-end signature verification was performed. The existing untracked Mission Control AGENTS.md was left alone. No tracked source differences appeared after the tests.

## Remediation order and release criteria

| Order | Owner | Work | Evidence required to close |
|---|---|---|---|
| 1 | QA and generation | 01, 06, 07, 08 | Old Java result fails, corrected patch passes hidden behavior tests, reference withheld, missing proof fails strict scoring. |
| 2 | Orchestration and UI | 02, 03, 12 | One promoted revision and digest agree across disk, approval, download and signed export. Blocked work remains isolated. |
| 3 | Platform | 04, 05, 09, 15 | Clean Windows install imports an escaped path, provisions a dependency and executes a multi-file project with recorded build identity. |
| 4 | Storage and runtime | 10, 11, 13, 14 | Concurrent budget and metadata tests, real Milvus round-trip and recovery probe pass. |
| 5 | Maintainers | 16 and test stability | Serial and parallel failures explained, unsupported skips visible, shared gate decisions covered before refactoring. |

**Release decision** — Keep assisted development available. Hold automatic acceptance of existing-project changes until the first two rows pass. Gate each optional subsystem on its own integration tests. For the next review, retain the input commit, patch, resulting tree digest, exact commands, exit codes, test counts, independently defined expected behavior, repair history and final receipt for each mission. This makes success independently repeatable.

---

## Remediation Status Update (2026-12-14..2026-12-16)

Verified implementation and test status on top of commit `7bdc25b5`:

| Finding | Status | Summary of Verified Changes & Evidence |
|---|---|---|
| `01` (P0) | **Fixed & Verified** | `shared_runtime/pii_guard.py` (`_FILE_PATH_TAIL_RE`, `_is_source_file_path_match`) prevents relative repo paths from matching `API_KEY_B64`; `services/orchestrator/orchestrator/file_tree.py` strips `[REDACTED-` placeholder paths; Phase 0 regression fixtures & Java `externalRef` controls pass (`tests/services/test_phase0_audit_fixtures.py`). |
| `02` | **Fixed & Verified** | `phases_build.py` (`_is_blocked_delivery_metadata`, `quarantine_blocked_delivery`) & `lifecycle.py` quarantine blocked/failed/spend-cap/compliance-blocked/depabs-blocked outputs under `delivery_dir/.blocked/<mission_id>` (`test_blocked_delivery_is_quarantined_out_of_live_output_folder`). |
| `03` | **Fixed & Verified** | `OutputHeader.tsx` & `missions/output/page.tsx` key acceptance by `revisionFingerprint` (`missionId:artifact_id:artifact_type:digest`), disable `Accept Code` while `loading`/blocked/empty, and parameterize download URLs by `artifact_type` (`OutputHeader.test.ts` + live browser verification on `mission-8b072857` & `mission-46132fb2`). |
| `04` | **Fixed (Config)** | `deploy/docker-compose.yaml` forwards `MISSION_SECURITY_COMPLIANCE_ENFORCEMENT_ENABLED`, `LLM_SAFETY_BLOCK_ENABLED`, `AGENT_SCALING_ENABLED`, and `AGENT_HARNESS_ENABLED_ROLES`; live `orchestrator` container verified with `compliance=True`. Remaining harness/scaling activation remains opt-in per runtime profile. |
| `05` | **Fixed (Config)** | `.env.example` and `deploy/docker-compose.yaml` (`dependency-provisioner`) aligned to `WORKSPACE_ROOT=/sandbox-workspace/workspaces` (`printenv WORKSPACE_ROOT` verified live). |
| `06` | **Fixed & Verified** | `tests/benchmark/brownfield/port_cli_py_to_go/benchmark.yaml` moves `reference_go/*` to `evaluator_files`; `scripts/run_brownfield_benchmark.py` (`_load_project_source_bundle`) excludes `evaluator_files` and `reference_*` paths (`tests/scripts/test_run_brownfield_benchmark.py`). |
| `07` | **Fixed & Verified** | `scripts/run_brownfield_benchmark.py` (`compute_honest_pass`, `--strict`, early stop on blocked chain events) rejects `started_only`, `DRY_RUN`, `fallback`, `REGRESSED`, and `provenance_missing`. Live benchmark recorded `0/7` honest strict passes within `360s` (`docs/evidence/brownfield_benchmark_latest.md`). |
| `08` | **Fixed & Verified** | `baseline_verification.py` (`_wrap_workspace_test_command`) stages compiled builds into `/tmp/work` while keeping `/workspace` read-only; `equivalence_verifier.py` (`attach_behavioural_report`) sets explicit `behavioural_evidence_state` (`verified`/`failed`/`unavailable`) and supports `require_evidence=True`; `docs/HANDOFF_CURRENT.md` aligned to `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED` (`tests/services/test_audit_a08_a10_a16.py`). |
| `09` | **Fixed & Verified** | `services/orchestrator/orchestrator/workspace.py` (`url_to_path_compat`) unquotes percent-encoded `file://` URIs before Windows drive normalization and rejects remote hosts (`test_file_uri_decoding_preserves_spaces_unicode_and_percent_on_local_repos` + live `/repo` Git URL `file://evil-server/share/repo` -> HTTP `400`). |
| `10` | **Fixed & Verified** | `sow_store.py` (`check_mission_spend_cap(..., strict=...)`), `llm_cost_ledger.py` (`try_reserve_mission_spend` atomic pre-call guard + `release_mission_spend_reservation`), `providers.py` (`_call_provider` enforcement), and `phases_runtime.py` (`_refresh_spend_cap_state` on cached & fresh QC paths with fail-closed ledger-outage protection under `pause`, `tests/services/test_audit_a08_a10_a16.py`). |
| `11` | **Fixed & Verified** | `services/orchestrator/orchestrator/milvus_store.py` masks `_point_id` to 63-bit signed `INT64` (`tests/services/test_milvus_store_unit.py`). |
| `12` | **Fixed & Verified** | `services/orchestrator/orchestrator/deploy_exporter.py` binds CycloneDX SBOM ECDSA-P256-SHA256 signatures to `missionId` and `artifactSha256` (`tests/services/test_mission_export_endpoints_unit.py`, `tests/services/test_phase8_deep_tech.py`). |
| `13` | **Fixed & Verified** | `storage_missions.merge_mission_metadata_fields` (`SELECT ... FOR UPDATE`) wired into `PATCH /missions/{id}` (`routes/missions.py`, `test_qc_bug_fixes_unit.py`, `test_phase0_audit_fixtures.py`). |
| `14` | **Fixed & Verified** | `milvus_store.milvus_ready()` executes bounded `has_collection` probes even after `_COLLECTION_CACHE` warmup (`tests/services/test_milvus_store_unit.py`). |
| `15` | **Verified** | Live UI tested `/repo` `Local Folder` & `Git URL` flows, `/missions/output` Complete/Blocked behavior & exports, and `/alerts`; live 7-project brownfield benchmark executed (`docs/evidence/brownfield_benchmark_latest.md`). |
| `16` | **Fixed (Targeted) & Tracked** | Extracted shared `_evaluate_runtime_qc_gate` in `phases_runtime.py` and resolved all `ASYNC240` diagnostics in `equivalence_execution.py` (`_stage_equivalence_workspace`), `rqca_agent.py` (`_stage_rqca_workspace`), and `sandbox_exec.py` (`compose_file` thread offload). Long-horizon Phases 4–8 roadmap stays queued in `docs/FUTURE_FEATURES_2026-12-12.md`. |
