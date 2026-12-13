# theFactory | Phased implementation plan

Document version: 2026.12.12
Last updated: 2026-12-12
Status: Proposed
Audience: Kevin Herrera, Gemini, developers, reviewers and release operators

**Scope** — Implement the [20 proposed features](FUTURE_FEATURES_2026-12-12.md) in the existing Windows application. Address the [16 audit findings](theFactory_Audit_2026-12-12.md) alongside their affected workflows. Starting revision [9a3a5cb4](https://github.com/kherrera6219/theFactory/tree/9a3a5cb4a04996bb94d6febed31a0d5e7ebf7d30).

## Start here

**First pull request** — Turn the false Java completion into a permanent regression fixture. Use the clean Java 8 project, a synthetic patch that changes only tests and a withheld check for repeated external references. Show that the old patch fails for the missing behavior. Preserve the original local mission. No model call, desktop rebuild or cloud spending is needed to begin.

**First product milestone** — From Mission Control, a project owner compares two candidate revisions, sees which approved behavior failed, accepts only the correct revision and downloads the identical verified package. Finish that single path before broadening language or workflow coverage.

**Implementation discipline** — A number such as F06 refers to a roadmap feature. A number such as A06 refers to an audit finding. Work items below are ordered review units, not calendar promises. All boxes start open. Recheck the live code before opening each item. If a fix already landed, link a passing regression test and record the verified revision instead of rebuilding it.

This is a proposed sequence. [Current TODO](CURRENT_TODO.md), [handoff](HANDOFF_CURRENT.md), [work queue](WORK_QUEUE.md) and the [governing design decisions](ADR_DESIGN_RECONCILIATION_2026-08-01.md) remain authoritative. When a phase is adopted, add its next open item to the active queue and record any priority change there.

## Release ladder

| Phase | What an owner can do at the exit | Features completed | Entry condition |
|---|---|---|---|
| 0 · Establish the baseline | Reproduce a disputed delivery on a known build | Supporting work | Current checkout and synthetic fixtures |
| 1 · Verified delivery | Compare a requirement and accept the exact working result | F01, F02 | Reproducible controls from 0 |
| 2 · Predictable execution | See prerequisites and control spend, recovery and data use | F03, F04, F11, F14 | Revision identity and safe staging from 1 |
| 3 · Supervised beta | Find the next decision and see which jobs are proven | F12, F13 | Evidence and execution policies from 1–2 |
| 4 · Returning projects | Revise an accepted app, retain decisions and restore a prior version | F05, F06, F10 | Stable accepted revisions and restart tests |
| 5 · Design and replay | Approve a prototype and teach a repeatable browser workflow | F07, F08 | Versioned change requests and local data boundaries |
| 6 · Modernization | Compare a port and verify a coordinated UI/API/data change | F09, F15 | Independent evaluators, version history and integrated journeys |
| 7 · Distribution and maintenance | Rehearse a release, reuse a kit and repair a shipped version | F16, F17, F18 | Assembled application passes agreed checks |
| 8 · Optional experiments | Compare permitted models or solutions against identical work | F19, F20 | Reliable outcomes, budgets and disposable revisions |

**Recommended stopping point for the first beta** — Phase 3. It is a useful product on its own. Ask pilot users to complete and review a second change before committing to the larger build in phases 5–8. Stopping at a milestone must leave the application usable.

### Existing boundaries to preserve

- Keep the PM as the owner's primary contact. Use Mission Flow v2 and one language specialist per mission. Coordinate multiple components through separate linked missions. Do not reopen the retired synthesis or four-pod designs.
- Execute generated code only through `sandbox_exec.py` and the existing sandbox runner. A missing runtime produces an explicit unsupported or unavailable result. Never run generated work on the Windows host for convenience.
- Keep PostgreSQL authoritative for project decisions and approvals. Use the existing vault for credentials. Do not store raw prompts, secrets, customer recordings or full test logs in routine events. Keep large objects outside the small launch metadata payload.
- Extend current services first. Add a service only after measuring an isolation, deployment or performance need. Keep the existing event chain, workspace snapshots and artifact store.
- Treat a preview, accepted version, published pull request and deployed release as different actions. No acceptance, spend increase, provider change, remote publish or data restoration follows implicitly from another decision.

### Code map

Paths in the work items use the following starting directories. New data names and wire formats are proposals. Verify the contract in the checkout before implementing them.

| Area | Directory and existing entry points |
|---|---|
| Orchestrator | `services/orchestrator/orchestrator/` — `mission_flow_v2/`, `routes/missions.py`, `storage_missions.py`, `storage_artifacts.py`, `migrations.py` |
| Projects and execution | Same package — `project_bus.py`, `storage_projects.py`, `workspace.py`, `workspace_indexer.py`, `sliced_execution.py`, `sandbox_exec.py` |
| Gateway | `services/api-gateway/api_gateway/routers/missions.py` and existing gateway schemas |
| Mission Control | `apps/mission-control/app/` — `(shell)/` screens, `api/` routes, `lib/` helpers and generated API types |
| Installed runtime | `apps/mission-control/electron/factory-stack.ts`, `deploy/docker-compose.yaml`, `deploy/docker-compose.installer.yaml`, `deploy/sandbox-images/` |
| Tests and evidence | `tests/services/`, `tests/scripts/`, `tests/benchmark/brownfield/`, `apps/mission-control/` and `docs/evidence/` |

## Phase 0 · Reproduce before changing behavior

**Why first** — An installed executable, a Git checkout and a running image with the same product version may contain different code. Historical results must remain attributable.

- [ ] **0.1 · QA** Create a scrubbed Java fixture using `tests/benchmark/brownfield/maven_legacy_java8/`. Reproduce two long Java paths mapping to one redacted name without using a real key. Create three candidate controls: no-op, test-only change and known correct implementation. For the feature contract, require the first two to fail and the third to pass. Add a separate test-only contract that is allowed to change only tests.
- [ ] **0.2 · QA** Add three independent controls. A Flask regression must stay blocked. An empty Go port must fail even with a working reference available to the evaluator. A browser work-order form must distinguish two success messages from two persisted jobs. Keep reference answers and withheld tests outside generator-visible files.
- [ ] **0.3 · Platform** Record Git SHA, desktop version, image digests, migration level, dependency lock identity, tool versions and enforced settings in a sanitized diagnostic snapshot. Compare a clean synchronized environment with the current development environment. Explain drift before troubleshooting a product defect. Preserve the existing install and its data. **A15**.
- [ ] **0.4 · Maintainers** Capture current fresh/cached QC decisions in table-driven tests. Identify which modules own the verdict. Baseline complexity in `phases_runtime.py`, `langgraph_lifecycle.py`, `phases_intake.py` and `agent_harness.py`. Extract only touched logic after test parity. Track the three async filesystem warnings from A16 with timings. **A16 begins**.

**Exit** — A clean runner produces expected results for known good and bad controls, including a distinct environment-unavailable result. A red test used to demonstrate the old behavior must be paired with its correction before merge, or test the independent fixture evaluator directly. Do not weaken CI to accommodate a known-bad example.

**Recovery** — Test fixtures and additive diagnostics can be disabled independently. Keep the sanitized baseline results and original mission evidence.

## Phase 1 · Verified delivery

**Owner outcome** — Open one requirement, run the example, see what passed and accept only the tested download. **F01, F02.**

- [ ] **1.1 · Generation** Separate stable path handles from prompt text before `shared_runtime/pii_guard.py` processes content. Resolve handles against the mission manifest. Preserve secret filtering. Permit validated new files only through an explicit manifest update. Reject placeholder paths, duplicate resolved identities and filenames that collide on Windows. Test long names, Unicode, new files, renamed files and paths differing only by case. **A01**.
- [ ] **1.2 · Storage** Protect metadata updates in `routes/missions.py` and `storage_missions.py`. Use field-scoped transactional updates or compare-and-swap on an expected revision. Add a two-connection test interleaving rename, QC and spend changes. Create stable revision identity before binding evidence. **A13**.
- [ ] **1.3 · PM and QA** Extend the SOW snapshot in `sow_store.py` with stable requirement IDs, expected examples, classification and human-review flags. Preserve accepted examples outside the candidate tree. Capture a baseline, then execute the actual patch on a clean base in the sandbox. Use `baseline_verification.py`, `equivalence_verifier.py` and `rqca_agent.py`. All required checks must have explicit scope and provenance. **F01, A01, A08**.
- [ ] **1.4 · Evaluation** Split input manifests from evaluator-only assets. Correct the Go reference exposure. In `scripts/run_brownfield_benchmark.py` share one typed result from mapper to scorer and strict exit code. Test missing source, failed preservation, contradictory fields, startup-only, skipped and one pass out of seven. Keep exploratory mode clearly separate. Update the documented behavioral enforcement setting to match `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED`. **A06, A07, A08**.
- [ ] **1.5 · Packaging** Stage by mission and revision in `mission_flow_v2/lifecycle.py` and `phases_build.py`. Produce an immutable candidate bundle and file manifest excluding cache material. Verify a clean extraction against the executed tree. Resolve the exact artifact in `deploy_exporter.py` and the export route. Sign the artifact and inventory digests together. Remove unrelated-record fallback. An interrupted copy or unsigned required export stays unpromoted. **A02, A12**.
- [ ] **1.6 · Approval** Extend `review_policy.py`, the mission route, gateway, `api/review/approve/route.ts`, `api/review/verify/route.ts` and `lib/server/review-approvals.ts`. Verify the expected revision and bundle digest server-side. Enforce idempotency. Write the receipt and promotion intent transactionally, then publish the exact staged package. Retry publication safely after a crash. Do not claim delivery until the stored bytes are verified. Preserve builder and repo approval semantics. **A03**.
- [ ] **1.7 · UI** Add requirement rows, before/after examples, evidence links and clear blocking reasons to `(shell)/missions/output/page.tsx`, `OutputHeader.tsx` and `DeliveryPanel.tsx`. Use the selected artifact identity for review and download. Start with Java input/output replay against the isolated runner. Add API examples in phase 3 and browser journeys in phase 5. The PM should be able to explain a failure from this same evidence. **F02**.

**Exit** — Reproduce the Java issue with a synthetic patch. Verify that the missing feature cannot be accepted through UI or backend. The correct revision passes duplicate, distinct and absent reference cases on Java 8 plus baseline tests. A blocked Flask patch is limited to the diagnostic workspace. Replacing the archive invalidates approval. Restart between approval and publication, then verify exactly one matching published package. Require these tests in the affected release lane.

**Recovery** — Fall back to read-only inspection and retain staged artifacts. Keep the last accepted version available. Never restore a permissive approval path to keep a run green.

## Phase 2 · Predictable execution

**Owner outcome** — Know what can run before paying, choose permitted data use and recover from a failure without repeating successful work. **F03, F04, F11, F14.**

- [ ] **2.1 · Platform** In `workspace.py`, normalize supported file URIs exactly once and retain path containment. Align mounted workspace roots across the example environment, runner, orchestrator, provisioner and installer. Forward supported feature switches explicitly. Verify actual effective values with nondefault, nonsecret sentinels. Test a Windows path with spaces, percent signs and Unicode. **A05, A09**.
- [ ] **2.2 · Runtime** Invoke the existing dependency provisioner from the mission path before project QC. Use one versioned manifest mapping across `dependency_provisioner.py`, `dependency_absorption.py`, `phases_runtime.py` and `rqca_agent.py`. Verify cache identity with the lockfile, platform and runtime. Exercise cold, warm, denied and missing cases in Compose. Do not silently grant network access. **A04**.
- [ ] **2.3 · Repo Import** Surface local detection, build command, baseline failures, unavailable services and exclusions from `workspace_indexer.py` in `(shell)/repo/page.tsx`. Show **fix setup**, **limit scope** and **cancel** before paid generation. Require a new SOW for changed scope. **F03**.
- [ ] **2.4 · Cost** Add atomic reservations at the provider-call boundary with `llm_cost_ledger.py`, `llm_delegation/providers.py`, `sow_store.py` and `sow_estimator.py`. Account for in-flight calls, retries, cancellations and uncertain provider outcomes. Require a model-specific upper bound for strict caps. Pause where it cannot be guaranteed. Expose plan differences, reserved amount, spent amount, sample count and next action in Chat and CostPanel. Keep required checks invariant across plans. **F11, A10**.
- [ ] **2.5 · Data and model settings** Add per-project permitted destinations, folder exclusions and local-only mode to provider selection, embeddings, tools, telemetry and fallback. Start with one supported local model adapter and an offline capability probe. Make unsupported jobs stop before paid calls. Apply policy before constructing outbound requests. Confirm using fake adapters and a disconnected desktop. **F14**.
- [ ] **2.6 · Recovery** Connect `mission_attention.py`, `rqca_repair.py` and `sliced_execution.py` to a typed list of recovery options. Distinguish platform failure, code failure, invalid generated test, spend pause and changed scope. Resume only from a matching base and checkpoint. Re-evaluate affected evidence and reconcile the ledger once. **F04**.

**Exit** — A fresh installed profile imports a project with spaces, provisions a pinned dependency, reports pre-existing failures accurately and completes an offline-supported job without external calls. Two simultaneous paid attempts with funds for one reserve at most one. A duplicate resume request cannot spend twice. An unknown provider bill stays pending until reconciled.

**Recovery** — Disable new providers and optional modes independently. Retain explicit pause, original workspace and pending reservations. Reconcile outstanding calls before allowing a retry.

## Phase 3 · Supervised beta

**Owner outcome** — One place to see what needs attention and which workflows are actually supported. **F12, F13.**

- [ ] **3.1 · Evaluation** Generate a machine-readable matrix from CI and separately labeled live trials. Record language, framework, runtime, task, revision, scope, attempt, cost, duration, pass/skip reason and evidence. Import historical 20-language results at their true scope. Run the four-workload set described below. Never substitute a best rerun for first-attempt results. **F12**.
- [ ] **3.2 · Mission Control** Use a common server-derived summary across Home, History, detail, Output and Projects. Make Home show actionable decisions, next step and cost first. Retain infrastructure drill-down. Add API request/response replay with synthetic data. Test keyboard navigation, loading/offline states and the return from a stale tab. **F13, F02 extension**.
- [ ] **3.3 · Operations** Inspect the actual Milvus schema. Choose a versioned compatible ID strategy. Rebuild into a separate collection from authoritative records, reconcile counts and search results and switch only after validation. Replace cached initialization as a readiness signal with a bounded current probe. Round-trip the 1,000 audit pairs, restart and simulate an outage. Display unavailable optional services accurately. **A11, A14**.
- [ ] **3.4 · Engineering** Finish A16 with one common QC decision function for cached and fresh paths. Extract narrowly scoped intake, lifecycle and harness logic behind characterization tests. Keep new complexity within the agreed baseline and document any exceptions. Repeat both serial and parallel tests on a normal Windows runner. Resolve or explain remaining Git process errors with evidence. **A16**.
- [ ] **3.5 · Release** Exercise the installer and update path in an isolated Windows profile. Check desktop/backend build IDs, dependencies, workspace persistence and current release evidence. Verify the complete required lane in CI, including provisioner and sandbox prerequisites. Keep unavailable workflows labeled. **A15 confirmation**.

**Exit** — Run the pilot acceptance matrix. Five unfamiliar users receive two candidate versions in varied order. Target at least four correctly identifying the usable version and failed requirement in 60 seconds. Stop if any known incorrect candidate can be accepted. Publish a scoped beta support matrix and residual limitations. If users have not been recruited, record the usability check as pending.

**Recovery** — Keep the earlier navigation available. Revert the collection selection only to a reconciled previous copy. Preserve the ability to rebuild from PostgreSQL. Do not fabricate readiness or verified results.

## Phase 4 · Returning projects

**Owner outcome** — Return after a restart and ask for a change without losing decisions or the previous release. **F05, F06, F10.**

- [ ] **4.1 · Projects** Extend `project_bus.py`, `storage_projects.py` and the existing V010 handoff and work items with versioned decisions. Store source, owner, project, effective revision, status and supersession. Give owners pin, edit, export and forget controls. Keep suggestions separate until approved. Read project facts from authoritative records first. **F05**.
- [ ] **4.2 · PM** Extend `ChatSowSection.tsx`, `sow_store.py` and the existing change-order estimator. Show added, removed, retained and affected criteria, impacted screens/files, spend delta and proposed checks. Mark inferred impacts as uncertain when static analysis is incomplete. Refuse a stale base and recompute the diff. **F06**.
- [ ] **4.3 · Versions** Build an accepted-version timeline on `workspace.py` and `sliced_execution.py`. Restore a previous version into a new workspace. Show separate plans for code, data and external effects. Keep the current accepted pointer until a replacement has passed review. **F10**.

**Exit** — On project A, pin Java 8, accept a feature, restart, add a second feature, reject a proposed Java upgrade and restore the first release into a new workspace. Project B must never pick up project A's decisions. Deleting a decision must remove it from future PM suggestions. A schema change without tested recovery must never appear reversible.

**Recovery** — Disable writes to new decision records and serve prior accepted versions read-only. Preserve history. Discard only a newly created disposable restore workspace after explicit disposition.

## Phase 5 · Prototype approval and workflow replay

**Owner outcome** — Approve the visual direction before the full build and record a workflow once for future regression checks. **F07, F08.**

- [ ] **5.1 · Design** Add a separately priced prototype option to Chat. Store design tokens, sample data, screen states, component references and comments against a prototype revision. Start with one browser form and a list at two viewport widths. Approve or reject each view. Show empty, loading, error and success cases. **F07**.
- [ ] **5.2 · Sandbox** Add a pinned, isolated real-browser capability to the existing sandbox runner. Validate resources, cleanup, offline assets and accessibility snapshots. Retain fast jsdom smoke checks with their own scope. Do not embed untrusted app code in a privileged Electron context. Unsupported projects receive a labeled static preview only.
- [ ] **5.3 · Recorder** Capture only explicitly approved sample workflows in a disposable preview. Store reviewed semantic steps, expected business outcomes, fixture identity and redacted failure evidence. Omit sensitive values at capture. Require confirmation to remap missing or ambiguous controls. Add consent, retention and deletion controls. **F08**.
- [ ] **5.4 · Comparison** Add before/after layouts and workflow results to Output. Treat visual sign-off as separate from behavior. Replay on every impacted revision. Exercise keyboard-only use and the supported display sizes. **F07, F08**.

**Exit** — Show a retry after signal loss. A page can display success twice and still save duplicate jobs. Detect that from stored fixture data. A new job at the same address must remain possible. A later priority-badge change must pass the original workflow. Test that a mock backend cannot be represented as a real integration.

**Recovery** — Disable recording and real-browser previews independently. Retain manual examples and static artifacts with their true scope. Existing required browser checks become unavailable rather than silently optional.

## Phase 6 · Modernization and integrated applications

**Owner outcome** — Port a working program or change several components with evidence for the assembled result. **F09, F15.**

- [ ] **6.1 · Ports** Extend `equivalence_execution.py` and `equivalence_verifier.py` with paired execution, deterministic fixtures and approved normalization rules. Keep reference source private to the evaluator. Compare structured outputs, errors, ordering, rounding, exit status and declared side effects. Save a minimal failing example. **F09**.
- [ ] **6.2 · Planning** Represent components as linked, acyclic project work items in `project_bus.py`. One mission per bounded component with explicit input and output revisions, interface examples and dependencies. Reject cycles and unresolved contract changes. Give the owner one integrated estimate with bounded child reservations. **F15**.
- [ ] **6.3 · Integration** Assemble accepted candidates in a disposable project workspace. Verify UI/API schema compatibility, a data migration on synthetic records, and an end-to-end workflow. Keep project acceptance separate from per-component success. Invalidate dependent results when a child revision changes. **F15**.

**Exit** — A Python-to-Go CLI preserves totals and meaningful errors without exposure to reference source. A mismatched TypeScript field and Python endpoint must fail integration while both unit suites pass. Repair one component, rerun dependents and retain all other verified work. No partial project promotion.

**Recovery** — Keep single-component workflows available. Pause dependent missions, release unused reservations and preserve the last accepted project manifest. Discard disposable data only.

## Phase 7 · Release and ongoing ownership

**Owner outcome** — Install a verified version, use its template and maintain it from a customer report. **F16, F17, F18.**

- [ ] **7.1 · Packaging** Start with one supported Windows or container target chosen from pilot demand. Extend `deploy_exporter.py`, `github_pr_exporter.py` and release evidence verification. Use a clean target to install, run the defining workflow, upgrade and rehearse rollback. Record environment prerequisites and signed artifact identity. Keep remote publication opt-in. **F16**.
- [ ] **7.2 · Maintenance** Accept a sanitized issue report against an exact release. Reproduce it on a disposable copy before suggesting a repair. Produce one failing case, an estimate, a change order and independent verification. Add an optional read-only schedule only after the manual path works, with a stop switch and explicit spend policy. **F17**.
- [ ] **7.3 · Templates** Extend Projects' existing catalog with versioned kits. Include approved examples, design tokens, tests and packaging defaults. Start with a dispatch form and reporting CLI. Strip project records, credentials and client-specific data. Validate each kit from an empty workspace before listing it. **F18**.

**Exit** — Two clean projects made from one kit remain independent. Install version one, reproduce an issue, verify the repair, install version two and demonstrate the rollback boundary. Unreproduced reports remain open. Confirm no unapproved network publication or background spend.

**Recovery** — Unlist affected kits, suspend schedules and retain known-good signed packages. Revert deployments only through their separately approved, rehearsed recovery plan.

## Phase 8 · Optional optimization experiments

**Owner outcome** — Use evidence to choose where an additional model or second implementation improves results. **F19, F20.** Start only with approved experiment cost and data boundaries.

- [ ] **8.1 · Evaluation** Freeze an unseen holdout set. Pair runs by task, project snapshot, budget and allowed provider. Record every attempt, model version, repair, human intervention, time and cost. Begin with offline analysis of existing runs. Label non-comparable observations. **F19**.
- [ ] **8.2 · Recommendation** Add an opt-in recommendation in Settings and the SOW quoting flow. Show sample size, verified success, cost per verified outcome, latency and uncertainty. Suppress thin or conflicting rankings. Retain manual selection. Test that disallowed providers are excluded before ranking. **F19**.
- [ ] **8.3 · Alternatives** Create two independent candidate revisions from the same base with a combined reservation and identical tests. Present tradeoffs, allow either or neither, and promote only the selected verified revision. Never merge two candidates automatically. **F20**.

**Exit** — Compare against the user's current default on held-out work. Adopt a recommendation only when it meets a predeclared quality floor and improves the chosen cost or time objective. Report ties or insufficient evidence honestly. Stop a trial with any data-policy breach, false acceptance or budget overrun.

**Recovery** — Disable experiments, release unspent reservations, restore manual model choice and preserve the audit trail. A failed experiment need not become a permanent feature.

## Shared engineering contracts

### Storage and compatibility

1. **Use existing IDs.** Start with the V010 project, project handoff, work items, current mission, SOW and build artifacts. V011 was the latest migration at review. Allocate the next free version at implementation time. Never edit an applied migration.
2. **Introduce immutable references.** A requirement snapshot has project ID, contract revision, requirement ID, kind, evaluation method and fixture digest. A candidate records parent revision, Git tree, bundle digest, manifest and build identity. A result links those records to an evaluator version, scope, outcome and sanitized evidence reference.
3. **Handle retries explicitly.** Deduplicate a check by revision, requirement, fixture and evaluator identity plus attempt ID. Keep each attempt. Deduplicate a user action by project, operation and request ID. Transactionally reject stale bases. Ensure a retried provider call cannot be billed against a new reservation without reconciling the previous attempt.
4. **Keep old results honest.** Add nullable references first. Historical missions show the evidence they have. Never backfill a passing result or acceptance from a historical Complete label. Test empty database, upgrade from a representative V011 copy, restart during migration, repeated startup and restore on a disposable copy.
5. **Release safely.** Add readers before writers. Roll out in observation mode, compare verdicts, then enable enforcement for pilot projects and newly created contracts. Known false deliveries remain blocked throughout. A rollback must preserve receipts and prevent outdated clients from silently accepting a new revision. Defer destructive cleanup to a separate reviewed change.

### One decision table shared by the API and UI

| Condition | Visible result | Permitted next action |
|---|---|---|
| Explicit mandatory failure or regression | Blocked | Inspect, repair or revise the SOW |
| Missing, skipped, dry-run-only or stale required evidence | Unverified | Fix setup or rerun the required scope |
| Human judgment required | Needs a decision | Review the exact evidence or request changes |
| Required automated checks passed on the current candidate | Ready for review | Try, compare, request a change or accept after required sign-offs |
| Matching server receipt, publication pending or failed | Accepted, delivery pending | Retry publication without paying for generation |
| Matching receipt and verified published bytes | Accepted and delivered | Download or start the next change |
| Candidate, approved criteria or evaluation inputs changed | Prior result retained as history | Evaluate the new revision before a new approval |

A failed required result overrides a later pipeline phase label. An unavailable dependency is different from a failed business rule. Expose advisory results and approved exceptions separately. Never count an exception as an independent pass.

### Acceptance matrix for the first beta

Run each row across five scenarios. Use controlled fixtures for the first 20 runs. Model-driven trials are a separate costed exercise.

| Workload | Feature request | Seeded regression | Environment problem | No-op control | Follow-up change |
|---|---|---|---|---|---|
| Java 8 ledger | Deduplicate external references | Distinct entries lost | Missing Maven dependency | Only tests change | Add a summary and retain deduplication |
| Flask orders | Filter by status | Pagination or create_app breaks | Missing dependency cache | API unchanged | Add sorting and retain filters |
| Browser dispatch | Retry saves one order | Two stored records | Browser runner unavailable | Only success message changes | Priority label retains retry behavior |
| Python to Go CLI | Match category totals | Wrong exit status | Go toolchain missing | Empty candidate with reference present | New flag preserves existing output |

In the beta, use deterministic browser fixture checks and scripted follow-up missions. Real browser recording arrives in phase 5 and the expanded port comparison in phase 6. If the chosen runner cannot verify a workload, leave it explicitly unsupported. A negative control counts as a correct evaluator result only if the expected blocker and reason match. It never counts as a successful delivery.

### Verification for every change

- Run focused tests first. Starting suites include `test_pii_guard.py`, `test_workspace_phase2.py`, `test_baseline_equivalence_phase6.py`, `test_sliced_execution_phase7.py`, `test_mission_flow_v2_phases_runtime.py`, `test_review_policy_unit.py`, `test_migrations_unit.py`, `test_project_bus_unit.py`, `test_sow_spend_cap_unit.py` and `tests/scripts/test_run_brownfield_benchmark.py`. Extend negative cases and run the matching existing suites.
- For API changes, review the contract first. Regenerate with `python scripts/export_openapi.py` and `npm --prefix apps/mission-control run gen:api`. Verify the schema and generated type changes together. Avoid hand-editing generated types.
- For routine local testing, use the repo's isolated live endpoint settings in a test shell. Keep real live tests separate. Run the repository's merge gates, including coverage, UI tests, Playwright, production audit and release checks where applicable. Use Windows CI and Electron tests for installed-app behavior.

```powershell
# Run from the repository root in an isolated test shell with dependencies installed.
$env:LIVE_GATEWAY_URL = 'http://127.0.0.1:1'
$env:LIVE_ORCHESTRATOR_URL = 'http://127.0.0.1:1'
python scripts/validate_documentation.py
python scripts/validate_schemas.py
python scripts/export_openapi.py --check
python -m pytest tests/services/test_pii_guard.py tests/scripts/test_run_brownfield_benchmark.py
# On a runner with Make and the project's toolchain installed
make validate
make test
make test-ui-e2e
make audit
# Where the Electron runtime is available
npm --prefix apps/mission-control run test:e2e:electron
```

- A skipped, unreachable or unauthorized live service is recorded as unverified. To claim a live result, use a separate authorized stack with a cost ceiling, the expected runner images, confirmed build identities and a nonzero executed count. Avoid running tests against the owner's active project data.
- Keep existing coverage floors. Validate the old and new desktop against the updated backend. Record screenshots for UI changes and include restart, cancellation, retry, stale-revision and interrupted-write cases where applicable.

### Phase closeout and handoff

For each work item, record the following in the active work log. Update the linked TODO and handoff when a phase starts or ends. Store only sanitized, reproducible test results in the repository.

| Field | Evidence to retain |
|---|---|
| Scope | Work ID, linked audit/feature IDs, commit or PR, affected profile and flags |
| Expected and actual result | One working path and one negative control, numbers passed/failed/skipped and reasons |
| Runtime | Desktop SHA, image identities, fixture digest and test commands |
| Cost and privacy | Total spend including repairs, whether external inference was used and data class |
| Recovery | Rollback or disable procedure exercised, residual issues and named next work item |
| Decision | Ready for pilot, hold, or revert, with the evidence supporting that decision |

**Completion rule** — Merge small, independently verifiable changes. A phase closes when its exit tests have run, the evidence is attached and the recovery path has been exercised. Keep unverified work open. Do not mark any phase done based on this planning document.
