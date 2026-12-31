# theFactory v4.0 — Gemini Neon swarm handoff

Document version: 1.0.0
Last updated: 2026-12-31
Status: Draft
Audience: Maintainers, swarm coordinators, implementation agents and reviewers

[Document ID TF-26-007](MASTER_INDEX.md#section-26) · [Current TODO](CURRENT_TODO.md)

**Windows first · Proposed execution plan 2.1**

This file contains the complete engineering brief, all 39 work orders, their dependencies and the release tests. Give the entire file to the swarm coordinator. The roles below describe work assignments. Map them to available agents in your environment. They do not change theFactory’s internal agent registry.

## Launch prompt for the coordinator

> Coordinate theFactory’s Docker removal and Rust conversion using this file. Begin with 00.1 on the current checkout. Record the actual revision, local changes, applicable repository instructions, release failures and available Windows test machines. Protect unpublished changes. Run the dependency schedule below within Kevin’s authorized scope and budget. Assign every write to one owner and have a different agent verify each result.
>
> Deliver a signed Windows application that runs without Docker Desktop, Docker Engine, Compose, Moby, WSL or a substituted container daemon. Keep the existing mission behavior, data, security controls and portable outputs. Prove isolated execution before converting the full runtime. Test both successful and deliberately failing fixtures. Never run generated or untrusted project code directly on the host.
>
> Continue independent work when a task is blocked. For each completed group, report the integrated commit, test evidence, costs, blockers and next eligible assignments. Do not mark a work order complete on the basis of generated code, a dry run or an agent’s own confidence. Keep implementation on isolated branches. Use disposable environments for migration, installation and signing rehearsals. Leave production changes and publication to the authorized release process.

## First dispatch

1. **Coordinator** establishes the baseline and names one integration owner. Read the current AGENTS.md, handoff and task list. Check the active branch and commit, changed file names, open pull requests and last failed workflow step. Compare to the reference commit without resetting, cleaning or uploading local work.
2. **In parallel with checkout review**, assign read-only discovery of the current release failure, Docker dependencies and available Windows isolation options. These investigators return evidence and proposed file lists. They do not edit the checkout.
3. **Once 00.1 is verified**, dispatch 00.2 and 00.4 in separate worktrees. The baseline recorder uses an immutable reference build. The release owner inspects PR #852 before changing it. If already resolved, provide proof and avoid duplicating the fix. The verifier tests the inventory handoff in 00.3 and repeats any affected baseline check on the integrated commit.
4. **First report to Kevin** includes the verified checkout, what changed since the plan, the release result, the untested Windows configurations and the proposed first isolation experiment. Re-estimate time and API spend after measuring the first group. Keep unknowns visible.

## Ownership rules

| Role | Sole write responsibility within the current assignment |
|---|---|
| Coordinator | Integration branch, task state, path reservations, dependency ordering and final combined diffs |
| Release | Workflow files, artifact transfer, verification scripts and build evidence |
| Contracts | Private lifecycle and job schemas, compatibility fixtures and shared receipt formats |
| Runtime | Rust workspace, Windows adapter, supervisor and privileged helper |
| Desktop | Electron client, desktop startup, preview integration, installer and maintenance |
| Services | Trusted Python packaging, orchestration, workers and messaging |
| Isolation | Execution boundary, provisioner, disposable guests and resource enforcement |
| Data | Database migration order, backup, restore, reconciliation and spend recovery |
| Languages | Toolchain pack manifests, target fixtures, quality checks and delivery templates |
| Verification | Independent tests, baseline measurements and failure reproductions in isolated test paths |
| Documentation | Controlled guides, generated indexes, registers, revision history and review package |

One agent may cover multiple roles. Start with one coordinator, two simultaneous writers and an independent verifier. Expand only for disjoint files and sufficient runner capacity. The coordinator assigns one owner to each file before editing starts. When responsibilities overlap, the path assignment takes precedence. Give the verifier a separate reviewer whenever it authors tests or fixes.

## Dispatch schedule

Each ID appears once as a primary assignment. All prerequisites refer to verified results on an integrated revision. Parallel work is allowed only when path reservations, test resources and data roots are separate.

| Group | Available after | Assignments | Result needed to advance |
|---|---|---|---|
| A | Start | 00.1 Coordinator | Trusted base SHA, current local changes and instructions |
| B | A | 00.2 Release + 00.4 Verification | Standalone inventory produced and baseline fixtures captured |
| C | B | 00.3 Verification | Artifact restored on another runner and release evidence recorded |
| D | C | 01.1 Desktop | Windows compatibility and resource matrix |
| E | D | 01.2 Isolation + 01.3 Desktop | Guest lifecycle and ordinary-user flows exercised. Recheck together after integration. |
| F | E | 01.4 Verification | Measured installation and isolation decision. Resolve Home support before committing to a restricted launch. |
| G | F | 02.1 Contracts | Agreed lifecycle schema, error cases and replay fixtures |
| H | G | 02.2 Runtime | Rust workspace and probe compile. Client can test against the frozen contract. |
| I | H | 02.3 Runtime + 02.4 Desktop | Process owner, IPC authorization and failure handling verified together. Runtime owns broker-side enforcement. |
| J | I | 03.1 Services + 04.1 Contracts | Service inventory and isolated-job contract agreed |
| K | J | 03.2 Services + 04.2 Isolation | Bundled Python and approved dependency retrieval |
| L | K | 03.3 Services + 04.3 Isolation | Startup order and containment tests pass independently |
| M | L | 03.4 Services + 04.4 Isolation | Drain, recovery, teardown and orphan checks pass on the same build |
| N | M | 05.1 Data + 06.1 Languages | Inventory the rehearsal copy and qualify pack manifests in separate environments |
| O | N | 05.2 Data + 06.2 Languages | Verified archive and real execution through the new contract |
| P | O | 05.3 Data + 06.3 Contracts | Restored copy, compatible receipts and portable exports |
| Q | P | 05.4 Data | Reconcile and switch only the disposable rehearsal copy. Verify all supported targets. |
| R | Q | 07.1 Desktop → 07.2 Desktop | Standalone package and first-run experience |
| S | R | 07.3 Desktop → 07.4 Desktop | Verified update, repair, retention and uninstall |
| T | S | 08.1 Release + 08.3 Verification | Equivalent build and regression checks pass before any old gate is retired |
| U | T | 08.2 Coordinator → 08.4 Verification | Domain owners retire old paths in order. Independent audit confirms zero Docker dependencies. |
| V | U | 09.1 Verification + 09.2 Documentation | Candidate evidence and controlled documentation refer to the same build |
| W | V | 09.3 Documentation → 09.4 Coordinator | Evidence package and release recommendation submitted to Kevin |

**Scheduling notes.** The rows show a conservative integration order. Within J–M the services and isolation teams may advance separately once their own predecessor passes. Data rehearsal can begin after 03.4. Language work needs both 03.4 and 04.4. Keep both teams on isolated copies. Join them for Q. The arrows in R, S, U and W mean sequential work. Keep the same worker if the swarm has limited capacity.

## Write boundaries and review

- Give each task a dedicated branch and worktree based on the recorded integration SHA. Issue an exact file allowlist, accepted interfaces, output location, test commands and cost allocation. Assign one owner for lockfiles and generated files. Never let workers merge one another's changes independently.
- Keep a single execution entry through `services/orchestrator/orchestrator/sandbox_exec.py`. The Isolation owner changes this entry. The Services owner changes callers and dispatch logic. Preserve existing restrictions while testing the new backend. Keep live routing and EDCP behavior intact.
- Freeze contract fixtures before downstream work. On disagreement, return a minimal reproduction to Contracts and pause only affected tasks. No side may alter a shared schema, golden output or required check to conceal a regression.
- Split 06.1 by the four language waves only for independent pack and fixture directories. One Languages owner assembles shared runtime tables. Contracts owns receipt compatibility. Desktop implements the UI reader after the schema is fixed. Verification checks at least one successful and one broken live fixture for every supported target.
- Generate the documentation register and indexes once per integrated revision from combined source changes. Preserve historical evidence. Changes to behavior and associated tests and guidance travel together.
- Verify the combined SHA after every integration. Invalidate affected results when dependencies change. If a check fails, isolate the relevant change on the integration branch, preserve logs and revert only that task if needed. Never overwrite uncommitted work.

## Cost, safety and time

Use the swarm's actual budget controls. Reserve a share of the authorized amount before dispatch. Track model cost, retries and runner time separately. Reconcile unknown charges before retrying. Use fixtures for repeated AI calls. Never share API keys, private source or customer data outside authorized environments. If no budget is supplied, do not infer approval for extra paid services or live provider experiments.

**Hold for a decision** if a proposed change drops a supported platform or security control, changes an external API beyond existing authority, uses live customer data, modifies the owner’s machine, or requires production credentials, publication or a main-branch merge without authorization. Continue independent work on approved test copies.

**Forecast from evidence.** Measure the first two groups and the Windows prototype. Then estimate the longest chain of remaining dependencies, review time, available machines and total projected cost. Count parallel branches by their longest elapsed duration. Include the 72-hour soak and external review separately. Additional agents do not shorten the soak.

## Task record to return after each assignment

```text
Work order / author / independent verifier
Base SHA / isolated branch / files reserved
Inputs and agreed contract revision
Expected outcome and rollback point
Files actually changed / resulting commit
Checks run / expected and actual results / evidence location
Combined SHA retested / remaining limitations
Model spend / runner time / unresolved charges
State (queued, working, blocked, in review, verified)
Next eligible work / decision needed
```

A task becomes verified only when the reviewer can reproduce the result on the combined commit. Untested and blocked cases stay visible. The coordinator alone updates the master checklist.

---

## Engineering brief and phase checklist

The customer installs one signed application, selects an AI provider, approves a spending limit and completes a verified change. They can open the delivered code outside theFactory. They never install Docker, a database, Python, Node.js or a compiler themselves.

> **The release decision** • Remove Docker completely from the active product, build, tests and release process. Skip the embedded WSL2/Moby rollout proposed in the earlier plan. Keep a frozen v3 reference for comparison and recovery outside the new distribution.

### Phase dependencies

| Phase | Deliverable | Prerequisite |
|---|---|---|
| 00 | Release repair and baseline evidence | Current checkout |
| 01 | Prove Windows isolation and installation feasibility | 00 |
| 02 | Convert runtime control to Rust | 01 |
| 03 | Start the trusted service stack without Compose | 02 |
| 04 | Isolate generated code and dependency handling | 01, 02 |
| 05 | Migrate data and prove recovery | 03 |
| 06 | Restore languages, previews and quality evidence | 03, 04 |
| 07 | Deliver installation, upgrades and removal | 05, 06 |
| 08 | Replace CI and retire remaining Docker paths | 07 |
| 09 | Qualify the release and demonstrate it | 08 |

**First prototype** • A clean-machine prototype, a visible isolation boundary and a measured Windows support decision. Defer scheduling the full conversion until that experiment passes.

**Baseline** • [GitHub main, 768027d](https://github.com/kherrera6219/theFactory/tree/768027d2b2de0883055dc312fcdb091626f20584). Targeted code and CI review only. The local PC checkout was unavailable. All work orders are proposed and unchecked.

---

## Architecture — What moves to Rust and what stays

Keep one authoritative mission engine. Convert the part that starts, supervises and stops local infrastructure first. Retain the current user interface, Python decisions and external contracts throughout the transition.

| Boundary | Proposed ownership | Conversion decision |
|---|---|---|
| Mission Control | Electron, React, TypeScript | Keep the UI, operator session, secure preview handling and settings. Replace direct Docker calls with a typed local client. |
| Windows control | Rust supervisor | Own health, locking, service lifecycle, resource limits, recovery and signed component selection. Run as the signed-in user by default. |
| OS integration | Rust Windows adapter | Limit elevated work to an installed broker with fixed operations for app-owned VMs. Introduce C# only if a measured Windows API gap warrants a small adapter. |
| Trusted services | Packaged Python and data services | Retain orchestration, routing, EDCP messaging, cost decisions, audit and verification policy. Use ordinary processes in a private service VM for the pilot. |
| Untrusted work | Separate disposable job VM | Run generated code, builds, tests, project scripts and browser checks here. Restrict each job to its inputs, scratch space and output channel. |
| Specialized computing | Existing vetted libraries | Consider C/C++ only for a measured bottleneck or required library. Defer a new UI framework, language rewrite and GPU work. |

### Proposed first deployment

**Host** • The desktop sends authenticated requests to the per-user supervisor. The supervisor can ask the broker to operate approved VM templates. It cannot submit shell text or arbitrary disk paths to the broker.

**Trusted VM** • A minimal signed Linux system runs packaged services under separate identities. Persistent data lives on a separate protected disk. Restrict outbound connections to configured providers and approved dependency sources.

**Job VM** • Create one disposable guest per trust boundary. Transfer a read-only project snapshot and verified dependencies. Return bounded outputs to quarantine, then destroy the guest. Never share credentials or writable host folders.

> **Tradeoff** • This is a Windows-native control layer with Linux guests. Hyper-V has hardware and Windows edition limits. The pilot must prove the cost of two guests is acceptable before further porting. No WSL, Moby, Podman or container daemon is part of the target.

---

## Phase 00 — Restore the release baseline

**Entry** • Published main and the open workflow change.

[Main CI](https://github.com/kherrera6219/theFactory/actions/runs/53044393664) failed during model inventory export because httpx was missing. [PR #852](https://github.com/kherrera6219/theFactory/pull/852) moved the export into a job with dependencies. [That run](https://github.com/kherrera6219/theFactory/actions/runs/53046104507) encountered a second missing import, thefactory_common. A passing unit suite alone cannot establish a reproducible build.

### Work orders

- [ ] **00.1  Reconcile the checkout.** At the repository root, record branch, HEAD, Git status and names of tracked or untracked changes. Compare with 768027d. Preserve local work separately. Review differences before touching startup, deployment or security paths. Record the actual installed version.
- [ ] **00.2  Fix the standalone export.** Supply the repository, orchestrator and shared_runtime import roots in the export environment or install their packages explicitly. Pin dependencies. Run the exporter in a clean process outside pytest and verify that every registered agent has an entry. Keep the signing job free of unnecessary dependencies.
- [ ] **00.3  Test the handoff.** Download the resulting artifact on a fresh runner. Verify its expected subdirectory, digest and valid JSON. Confirm the inventory contains no credentials. Exercise the restore step in a non-publishing job before checking main promotion.
- [ ] **00.4  Freeze comparison evidence.** Record a clean install, restart, new build, repository repair, port, cancellation and blocked mission. Use fixed inputs and provider fixtures. Capture outputs, cost decisions, checks, event order and a sanitized environment manifest. Classify any existing failures.

### Exit and recovery

**Pass** • A clean build produces a verified inventory and promotion evidence. Each baseline fixture has an expected outcome and a named reviewer. Record any unresolved blocker before performance comparisons.

**If blocked** • Keep release publication paused. A separate feasibility experiment can continue without representing the build as qualified. Revert only the isolated workflow change if it breaks other jobs.

**Code anchors** • [Inventory](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/scripts/export_agent_model_inventory.py#L1-L18) · [Test import paths](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/conftest.py#L16-L42) · [Shared taxonomy](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/shared_runtime/thefactory_common/taxonomy.py) · [Service environment](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/Dockerfile#L16)

---

## Phase 01 — Prove the Windows experience first

**Entry** • Baseline recorded.

The current [embedded provider](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/runtime-embedded-wsl2.ts#L179-L240) imports Linux and starts a Docker daemon. Its [command builder](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/factory-stack.ts#L60-L79) invokes Docker through WSL. Skip further investment in that route for v4.

### Work orders

- [ ] **01.1  Build a clean-machine matrix.** Test Windows 11 Pro and Enterprise x64 with Hyper-V enabled, available but disabled, and blocked by policy or hardware. Include Home as an unsupported-path test. Record edition, firmware virtualization, memory, disk, OS build and administrator requirements.
- [ ] **01.2  Demonstrate a complete vertical slice.** Launch a signed test service guest and a separate disposable job guest. Run one passing and one deliberately failing Python fixture without a model call. Collect results, cancel a long job, tear down and restart. Confirm no host toolchain, Docker CLI, WSL distribution or container engine is required.
- [ ] **01.3  Test normal-user behavior.** Try first use after consented feature enablement, reboot and sign-in. Require no routine elevation. If ineligible, explain the reason before downloading large files. Keep existing project access available where safe. Never run untrusted code on the host.
- [ ] **01.4  Measure before choosing.** Compare cold start, idle memory including VM workers, peak disk, first-job latency and cleanup against v3. Run both 16 GB and 32 GB configurations if available. Record the lowest configuration that meets the release acceptance matrix.

> **Decision required before expanding** • Hyper-V is a pilot choice. Microsoft excludes Windows Home from the Hyper-V role. If Home is required at launch, evaluate a different independently reviewed isolated backend before adopting this design. Do not present Pro-only success as proof of broad consumer support.

**Alternate path** • If Windows Home or a no-reboot install is essential, prototype a signed, bundled user-mode VM with software emulation on a clean Home machine. Measure startup and compile time against the same fixtures. Require the same isolation review and distribution checks. This option is unproven.

**Pass** • Record supported editions, normal-user operations and resource cost. Demonstrate reliable cleanup with one guest failure. Decide whether to proceed, revise the design or narrow the pilot explicitly.

**Recovery** • Remove only test guests identified by installation ID. Do not disable a system feature already used by another application.

**References** • [Hyper-V requirements](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/get-started/install-hyper-v) · [Windows management interface](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/refactor-wmi-v1-to-wmi-v2)

---

## Phase 02 — Move runtime control into Rust

**Entry** • Supported isolation backend chosen.

The current [RuntimeProvider](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/runtime-provider.ts#L60-L77) requires runDocker and host mounts. [Backend startup](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/backend-health.ts#L267-L377) performs image inspection, pulls, tags and Compose startup. Keep operational behavior while replacing the commands that implement it.

### Work orders

- [ ] **02.1  Define a private versioned contract.** Specify probe, install, start, status, stop, repair, remove and cancel. Include an installation ID, request ID, deadline and protocol version. Return structured progress, retryability and safe diagnostics. Reject unsupported versions before changing state.
- [ ] **02.2  Build a small Rust workspace.** Proposed crates are runtime-core for the state machine, runtime-windows for OS operations, supervisor for the user process and broker for the narrowly privileged helper. Keep OS handles and path conventions behind the Windows adapter. Avoid adding C# or C++ in this first pass.
- [ ] **02.3  Convert in stages.** Start with a read-only probe and compare results against recorded TypeScript events. Then move ownership locks, process start and stop, retry limits, health monitoring and repair. Give exactly one implementation authority to mutate state. Never replay live spending or network calls during comparisons.
- [ ] **02.4  Lock down local communication.** Bind the client to a user-restricted named pipe or equivalent authenticated IPC. Validate caller identity, operation, ownership and payload size. Permit only fixed broker actions on approved resources. Redact credentials. Keep app code, writable data and privileged binaries in separate locations.

### Conversion rule

For later macOS and Linux ports, keep the same lifecycle contract. Isolate Windows named pipes, key storage, path handling and VM operations in the Windows adapter. Require acceptable parity before changing providers. Leave AI routing, budget policy and the UI in their current languages unless profiling identifies a specific problem.

### Acceptance tests

**Pass** • Simulate a stale lock, double launch, wrong user, wrong VM ID, unsupported protocol, interrupted upgrade and crash during startup. Verify at most one owner, no cross-user effects, bounded retries and actionable status. Run Rust formatting, linting, dependency review and unit tests in CI.

**Recovery** • Disable the experimental supervisor in the development branch. Retain the reference traces and leave user data untouched. No production runtime can silently switch back to Docker.

**Code anchors** • [Startup lock](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/main.ts#L208-L215) · [Existing lock](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/runtime-provider.ts#L130-L183) · [Runtime tests](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/runtime-provider.test.ts#L71-L200)

---

## Phase 03 — Replace Compose with supervised services

**Entry** • Rust lifecycle and identity checks pass.

The base file declares 37 services. Of these, 21 have no profile, 12 describe sandbox images and four are optional dedicated managers. The lean overlay still leaves 18 unprofiled entries. These counts describe definitions, not observed running processes.

### Work orders

- [ ] **03.1  Build a service manifest.** Map every entry to an executable, version, digest, user, working directory, data location, dependency, health check, restart policy and shutdown deadline. Build the signed guest directly from reviewed packages and locked project artifacts. Do not use exported container filesystems as the ongoing build source.
- [ ] **03.2  Package trusted Python.** Bundle the interpreter, locked dependencies, schemas, protocol files and migrations. Replace fixed /app paths, container DNS, image names and bind mounts with resolved resource paths and private endpoints. Generate service identities per installation. Prevent secrets entering logs, crash reports and project exports.
- [ ] **03.3  Start in dependency order.** Validate disks and configuration, start data services, run migrations in one direct PostgreSQL session, then start messaging, orchestration, gateway, workers and dashboard. Register workers before enabling intake. Keep a single authoritative Mission Control server once desktop sessions, routes and vault access match.
- [ ] **03.4  Preserve behavior during shutdown.** Pause intake and schedulers, drain or checkpoint active jobs, flush audit records and stop services in reverse order. Recover pending messages on restart. Validate the optional manager mode without creating duplicate consumers.

### Concurrency safeguard

The current spend ledger keeps in-flight reservations in process memory. Before adding parallel supervisors, make reservations durable and keyed by mission and request. Test concurrent attempts, crash after submission and delayed settlement. Forbid automatic resubmission until ambiguous charges are resolved.

### Acceptance tests

**Pass** • One new build and one existing-project repair flow through the real service graph to the execution boundary. Required database loss blocks readiness. Optional store loss reports the exact capability affected. No accidental public listener, duplicate scheduler or second migration owner.

**Recovery** • Revert to the previous signed guest on a disposable test disk. Restore a compatible snapshot before restarting an older schema. Keep live v3 and v4 writers separated.

**Code anchors** • [Base deployment](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/deploy/docker-compose.yaml) · [Lean overlay](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/deploy/docker-compose.company-lite.yaml) · [Settings](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/settings.py#L339-L350) · [Lifecycle](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/app_lifecycle.py) · [Service and data map](#service-and-data-map)

---

## Phase 04 — Protect the host during every build

**Entry** • Phases 01 and 02 complete.

Keep the existing separation between privileged lifecycle work, dependency retrieval and untrusted execution. Rust memory safety alone cannot isolate a project’s build scripts. Test the replacement before retiring the original safeguards.

### Work orders

- [ ] **04.1  Define a job contract.** Supply an opaque workspace ID, approved toolchain digest, input manifest, resource budget, deadline, permitted outputs and network policy. Resolve the executable from an approved pack. Replace Docker availability checks with verified runner capabilities. Reject unknown operations and unsupported combinations.
- [ ] **04.2  Separate dependency intake.** Fetch only from approved sources with size limits, identity checks, locked versions and recorded digests. Do not execute project code or install hooks in the downloader. Stage vetted artifacts read-only. Run necessary build scripts inside the disposable job guest with outbound traffic disabled.
- [ ] **04.3  Enforce isolation.** Start a fresh guest with no host drives, provider keys, user profile or control credentials. Use an unprivileged account, read-only inputs, bounded writable scratch, CPU, memory, process, time and output limits. Deny network by default. Permit only job-local service communication for multi-service tests.
- [ ] **04.4  Collect and destroy.** Treat guest output as untrusted. Check paths, links, sizes and declared formats before import. Return status, check results and digests through a bounded channel. Destroy the job disk after cancellation, error or success. Reconcile orphans after a crash before accepting more work.

> **Failure rule** • If the guest, policy, identity, dependency check or teardown cannot be verified, block the job and report the reason. Do not substitute a local process, waive a check or convert a dry run into a pass.

**Pass** • Safe fixtures demonstrate blocked host writes, absent host secrets, denied outbound traffic, resource enforcement, private service communication and clean repeat execution. Review the boundary independently before general availability.

**Recovery** • Disable the affected capability, retain sanitized evidence and prevent reuse of failed guests. Keep unrelated projects available for inspection.

**Code anchors** • [Execution limits](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/sandbox_exec.py#L104-L122) · [Runner](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/sandbox_runner.py) · [Provisioner](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/dependency_provisioner.py) · [Group runner](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/sandbox_runner_compose.py)

---

## Phase 05 — Move projects without losing history

**Entry** • Phase 03 services ready on disposable data.

Provide a separate v3-side export path while the old installation is still available. The new application imports a portable, verified archive. A clean v4 install must never contact Docker to detect or recover old data.

### Work orders

- [ ] **05.1  Inventory and stop writes.** Identify installation, schema, tenants, projects, workspaces, Git references, accepted revisions, mission and audit history, spend, retrieval sources, artifacts and retention policies. Pause Night Shift, drain workers and resolve pending or unknown provider charges. Prevent both versions from controlling the same workspace.
- [ ] **05.2  Export a consistent snapshot.** Use supported logical database backup tools and a versioned manifest of relative paths, sizes, digests, record counts, ownership and application version. Protect the export with established encryption and access controls. Keep raw secrets out. Preserve a separately tested recovery copy and leave old volumes untouched.
- [ ] **05.3  Restore into a new data root.** Validate free space, archive structure, schema range and integrity before applying migrations. Restore authoritative records first, then artifacts, indexes and references. Reauthorize credentials through protected storage. Rebuild only demonstrably derived indexes. Record progress so interrupted imports can resume safely.
- [ ] **05.4  Reconcile and switch.** Compare project and tenant counts, Git heads and uncommitted changes, accepted bytes, audit continuity, cost totals and retention flags. Reopen representative projects and check retrieval boundaries. Require a reviewed reconciliation report before switching the active data pointer.

### Acceptance tests

**Pass** • Rehearse empty, standard, large and interrupted upgrades. Reject tampered, newer-schema and insufficient-space cases without partial activation. Importing the same archive twice cannot duplicate retained data, missions or charges.

**Recovery** • Before new writes, restore the previous pointer and verified snapshot. After new writes, freeze work, preserve the new data and reconcile a supported reverse export or forward repair. Never restore stale data over new work. If the prior stack is unavailable, preserve original media for controlled recovery.

**Code anchors** • [Volumes and protected legacy data](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/deploy/docker-compose.yaml#L1503-L1513) · [Spend reservations](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/llm_cost_ledger.py#L624-L652) · [Preservation checks](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/baseline_verification.py#L703-L760)

---

## Phase 06 — Restore live verification across 20 targets

**Entry** • Trusted services and isolated execution cooperate.

The prior [specialist evidence](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/docs/IMPLEMENTATION_STATUS.md#L41-L48) recorded 11 live test passes and nine start-only dry runs on the successful oracle attempts. That history guides priorities. Every target needs fresh evidence on the new runner.

### Work orders

- [ ] **06.1  Replace image names with signed packs.** Each pack declares language, architecture, compiler or interpreter, test harness, version, license, checksums, offline cache and supported validation scope. Separate optional pack downloads from application installation. Show size and version and support managed offline import.
- [ ] **06.2  Convert all execution consumers.** Route build checks, entrypoint sweeps, diagnostics, equivalent-behavior comparisons, overnight jobs, browser checks and multi-service tests through the job contract. Keep the preview ticket model and isolate the browser from desktop credentials. Test failure, expiry, cancellation and service discovery.
- [ ] **06.3  Update evidence and exports.** Replace docker_live assumptions in producers, consumers and TypeScript displays. Record runner, toolchain, scope, input digest, exit code and actual checks. Preserve historical receipts verbatim. Generate neutral build instructions and CI files by default. Never delete a customer's Dockerfiles.

| Wave | Targets | Proof required |
|---|---|---|
| A | Python, JavaScript, TypeScript, Go | Repair an existing app, run a browser test and compare a Python-to-Go port with both programs executed. |
| B | C#, Java, Kotlin, Scala, PHP, Ruby | Build a multi-file fixture and run real framework tests from an approved offline cache. |
| C | C, C++, Rust, Zig, Haskell, OCaml | Compile, link and execute. Include a broken build and a valid build producing an incorrect result. |
| D | R, Julia, MATLAB, Mathematica | Validate numerical fixtures against documented tolerances. Label subset, alternative runtime and licensing limits precisely. |

**Pass** • Require a positive and a negative execution case per supported target. Record missing capabilities as blocked. No full-parity claim until all 20 meet their published scope. **Recovery** • Withdraw only the failed pack and preserve the last verified version.

**Code anchors** • [Language tables](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/rqca_agent.py#L158-L378) · [Receipt](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/rqca_report_builders.py#L439) · [UI type](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/app/lib/types/analysis.ts#L258) · [Exporter](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/deploy_exporter.py#L730-L753)

---

## Phase 07 — Deliver one Windows installer

**Entry** • Data recovery and mission parity proven.

Keep the existing NSIS installer for the first release candidate. Retain Electron until measurements justify the disruption of replacing it. Distribution through Microsoft Store remains a separate qualification decision.

### Work orders

- [ ] **07.1  Build a complete package.** Bundle the desktop, required runtime, broker, minimal verified guest disks, interpreter, first supported toolchain, schemas and recovery utility. Exclude old Compose manifests, development secrets and Docker setup pages. Fail packaging on a missing component, unexpected binary, invalid signature or mismatched digest.
- [ ] **07.2  Make first use predictable.** Before changing the machine, show edition, hardware, policy and free-space results. Explain any required Windows feature, UAC prompt and restart. Preserve progress through reboot. Use a guided key entry or supported local provider, disclose where code travels, set a cap and run a small local verification before any billable call.
- [ ] **07.3  Protect upgrades.** Start with signed manual updates, the current product model. Validate publisher, release manifest and schema compatibility before staging a side-by-side update. Preserve user data, check readiness after switching and fall back only when data compatibility permits. Document the security update process.
- [ ] **07.4  Replace maintenance commands.** Stop owned services, remove owned registrations and dispose of the correct VM resources. Preserve user data on silent uninstall. Offer an explicit separate erase action subject to retention rules. Do not uninstall Docker, Windows features or another product’s VM.

### Acceptance tests

**Pass** • Interactive and silent installs complete without an external developer tool. Run setup with the network disconnected, then separately test online provider selection, deferred packs, reboot, repair, upgrade, offline launch and uninstall. Verify no keys or private repository content in diagnostics.

**Store check** • For the MSI/EXE route, check the standalone installer, silent invocation, trusted PE signatures and immutable versioned HTTPS URL. Confirm how OS prerequisites and optional downloads are presented before submission.

**Recovery** • Keep a known-good signed package and compatible snapshot. Stop rollout on failed repair, lost settings, orphaned resources or an unapproved download.

**Code anchors** • [NSIS](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/build/installer.nsh) · [Packaging](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/package.json#L42-L87) · [Updater](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/updater.ts) · [Maintenance](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/maintenance.ts) · [Microsoft rules](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msi/app-package-requirements)

---

## Phase 08 — Remove Docker from every active path

**Entry** • Installable release candidate.

The release pipeline still requires published images and a Compose-backed live stack. Replace each assurance before retiring the corresponding job. Run qualification on a machine capable of actually starting the chosen guest backend.

### Work orders

- [ ] **08.1  Replace build and release checks.** Build Windows artifacts and guest disks using native tools, locked packages and reproducible manifests. Test the installed stack on disposable, virtualization-capable runners. Replace container scans with OS package, dependency, binary and toolchain scans. Retain SBOMs, provenance, signing and approval checks for each shipped artifact.
- [ ] **08.2  Remove obsolete dependencies.** Retire runtime selectors, Docker CLI calls, WSL/Moby provisioning, Compose startup, socket proxies, image pulls and tagging, image build jobs, active Dockerfiles, installer cleanup and Docker-only diagnostics. Audit scripts, Make targets, environment defaults, CI service containers, container-based actions, developer setup and generated templates. Review optional deployments separately and retire or decouple any Docker requirement.
- [ ] **08.3  Replace regression coverage.** Port hardening, equivalence, sandbox, maintenance and workflow tests. Require a signed native build and real execution evidence before promotion. Keep the earlier checks on the frozen v3 reference only. Rehearse the release-only inventory restore and promotion without publishing.
- [ ] **08.4  Enforce removal.** Check source dependencies, installed file lists, guest package manifests and generated projects. Monitor process creation, named pipes, sockets, registry requests and network destinations across the entire lifecycle. Require a documented reason for each residual textual reference.

> **Exit test** • Install, launch, build, verify, preview, export, repair, update and uninstall on a clean machine with Docker, Compose, WSL and container daemons absent. Repeat with unrelated Docker tooling installed and confirm zero interaction.

**Allowed references** • Historical records, old receipt readers, migration notes, negative tests and user-supplied projects. None may restore an execution dependency.

**Recovery** • Reject the candidate and reopen the responsible phase. Keep branch protection intact. Do not substitute a skipped job for an equivalent check.

**Code anchors** • [CI gate](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/.github/workflows/ci.yml#L604-L625) · [Live stack](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/.github/workflows/live-stack-gate.yml#L55-L85) · [Image dependency](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/.github/workflows/release.yml#L168-L170)

---

## Phase 09 — Qualify the build for a Microsoft review

**Entry** • All replacement checks pass.

### Work orders

- [ ] **09.1  Validate the release candidate.** Repeat the release acceptance matrix checks against the exact signed build. Include restart recovery, provider outage, loss of disk space and a 72-hour supervised soak with capped or simulated spending. Record failures, repair attempts and repeated observations. Complete an independent review of privileged operations and guest isolation before broad distribution.
- [ ] **09.2  Update controlled documentation.** Update AGENTS.md, README, setup instructions, supported Windows editions, threat model, service diagrams, data flows, operator recovery, language maturity, changelog and handoff. Preserve document IDs. Regenerate the register, master index and revision history using the next available release. Run documentation, factual, architecture and base-revision checks.
- [ ] **09.3  Package the evidence.** Link every product claim to a commit, signed build, reproducible procedure, result, date and limitation. Include measured cost per accepted mission with retries, failed and blocked attempts. Review distribution rights for third-party packages and commercial rights under the current license before an enterprise pilot.
- [ ] **09.4  Decide and record.** Start with internal testing, then an opt-in Windows pilot. General availability requires the supported matrix, reviewed security boundary and demonstrated restore. Pause rollout on data loss, unexpected egress, false verification, uncontrolled spending or a broken update path.

### Eight-minute partner demonstration

| Time | Show the reviewer | Evidence to hand over |
|---|---|---|
| 0–2 min | Launch on a clean supported PC. Show prerequisites, provider choice and the spending limit. | Full uncut install recording and signed release manifest |
| 2–5 min | Import an existing repository, capture the baseline and show a failing test blocking delivery. | Scope, test IDs, failure receipt and budget ledger |
| 5–7 min | Repair, verify and build the exported project independently. | Patch, accepted artifact digest and independent test output |
| 7–8 min | Show the review trail and disclose remaining limits. | Security controls, recovery drill, pilot scope and outstanding risks |

**Partner request** • Ask for Windows packaging feedback and a technical pilot. Preserve BYOK. Present consumption-based Azure integration and a Marketplace VM as future options. Neither is a prerequisite for this release.

**Recovery** • Withdraw the affected candidate, preserve incident evidence and offer only a qualified earlier version with a compatible data path.

---

## Service and data map

Account for each base Compose definition. Preserve the observable behavior of optional services before deciding whether to consolidate them. Remove the old orchestration layer only after startup, failure and shutdown tests pass.

| Existing definitions | Proposed replacement | Data or behavior to verify |
|---|---|---|
| PostgreSQL, PgBouncer | Private service guest with a bundled server. Keep pooling until measured otherwise. | Projects, audits, versions, permissions and advisory locks. Apply schema upgrades through a direct session. |
| Redis | Private service with durable persistence. Review redistribution terms before selecting a build. | Streams, pending consumers, leases, replay protection, dead letters and restart recovery. An in-memory queue is insufficient. |
| Qdrant, Milvus, Neo4j | Preserve equivalent standalone services and required dependencies for the full profile. Pilot a smaller profile only with documented limits. | PostgreSQL owns mission_knowledge. Prove which vector collections are rebuildable. Export unique collections, graph edges and access scopes separately. |
| SeaweedFS object store | Retain supported storage for the first migration. Qualify a local desktop store independently. | Artifact hashes, retention, legal holds, large objects and tenant isolation. Preserve legacy locked MinIO data. Never bypass production checks by selecting development mode. |
| Jaeger | Supervised telemetry with configurable retention. | Trace IDs, redaction and opt-in destinations survive restarts. |
| Orchestrator, API gateway, protocol bus | Bundled Python services with private authenticated endpoints. | Mission state, single-specialist routing, audit, spending and EDCP contracts. |
| Dashboard, Mission Control | Preserve dashboard and embedded UI. Remove duplicate serving after route parity. | Session isolation, preview tickets, vault ownership and browser origin checks. |
| Four pod workers, four optional managers, audit worker | Supervised processes with per-role configuration. | Correct assignments, unique consumers, audit sequence and crash recovery. |
| Docker proxy, runner, provisioner | Retire the proxy. Separate restricted job broker and approved dependency retrieval. | No general host command channel or raw socket. Validate workspace boundaries and offline use. |
| Twelve sandbox definitions | Signed language and browser packs. | Prove coverage by capability. Image count does not equal language count. |

**Storage references** • [Knowledge ownership](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/knowledge_lake.py#L1-L20) · [Artifact policy](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/local_artifact_store.py#L26-L41) · [Queue recovery](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/runtime_intake_helpers.py#L228-L249) · [Migration session](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/settings.py#L212-L214)

---

## Appendix B — Release acceptance matrix

These are proposed criteria for theFactory. They are not observed results or Microsoft certification requirements. For each check, record build digest, environment, fixture, expected and actual results, reviewer and evidence link.

| ID and trial | Proposed acceptance condition | Evidence |
|---|---|---|
| Q01 · Install | Three clean installs per claimed configuration. No shell commands or third-party prerequisite installs. No silent machine policy changes. | Installation logs, user actions, downloads and reboots |
| Q02 · Resources | Five cold launches on fixed hardware. Compare median time and total idle memory with v3 after five minutes. Investigate any regression over 10% before advancing. | Raw samples, range, VM memory, disk and CPU |
| Q03 · Missions | Repeat build, repair, port, cancellation and blocked cases. No new false success. Compare accepted outputs, test IDs and state transitions. | Baseline diff and receipt IDs |
| Q04 · Isolation | Verify denied host writes, unavailable credentials, offline default, private service groups, timeout and disposal. No fallback to a host process. | Policy results and teardown logs |
| Q05 · Data | Every authoritative record and retained artifact reconciled. Zero cross-tenant reads. Restore from backup on a separate installation. | Counts, hashes, hold status and restore time |
| Q06 · Spending | Stress simultaneous reservations, timeout, restart and replay. No unapproved retry, duplicated charge submission or cap override. Pause uncertain settlements. | Provider fixtures and ledger reconciliation |
| Q07 · Language scope | At least 40 live cases for 20 targets. Each has a working and a broken fixture. Track skipped, unsupported and dry-run results separately. | Versioned per-target matrix |
| Q08 · Lifecycle | Interrupt upgrade and repair. Reboot during work. Uninstall silently with data retained. Reinstall and verify access. No unrelated resource changed. | Before and after inventory |
| Q09 · Independence | No required Docker components, invocations, image downloads, sockets or daemon connections across shipping, CI and generated defaults. | Static and runtime audit |
| Q10 · Release | Verify installer and pack signatures, inventory restoration, evidence generation, review, incident rollback and 72-hour soak. | Signed release record and exception log |

**Decision rule** • Mark each item pass, fail, blocked or untested. Block release for failed mandatory controls. Pilot limits must be visible to the customer. No skipped result counts as success.

---

## Appendix C — First pull requests and traceability

Keep each pull request independently reviewable. These names and directories are proposals. The numbered work orders in this plan can become issue descriptions without changing the current branch.

| Change | Scope | Evidence before merge |
|---|---|---|
| 1 · Repair #852 | Standalone imports, inventory completeness and artifact handoff only. | Fresh process and separate artifact consumer. No release permissions added. |
| 2 · Capture the reference | Add sanitized mission fixtures, service inventory, repeatable timings and clean-install checklist. | Reviewable baseline report, including failures. |
| 3 · Prove isolation | Internal prototype under experiments/windows-runtime. No customer defaults changed. | Edition matrix, resource results, denied access and guest teardown. |
| 4 · Define the boundary | Versioned private schema under contracts/runtime plus a TypeScript client and replay tests. | Recorded events yield equivalent state. External API stays stable. |
| 5 · Introduce Rust | runtime/Cargo.toml and proposed crates under runtime/crates. Start with a read-only Windows probe. | Reproducible build, lint and tests, signed binary and comparison log. |

### Where to look during implementation

**Windows** • [Configuration defaults](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/factory-stack.ts#L15-L79), [image lists](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/factory-stack.ts#L101-L127), [startup](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/backend-health.ts#L51-L83), [maintenance](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/maintenance.ts#L63-L118) and [desktop preview](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/apps/mission-control/electron/preview-auth.ts).

**Execution** • [Equivalence](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/equivalence_execution.py#L142-L149), [group command generation](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/rqca_sandbox_commands.py#L519-L589), [quality decision](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/rqca_checks.py#L49-L78), [browser workflow](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/workflow_playwright.py), [delivery generation](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/services/orchestrator/orchestrator/mission_flow_v2/delivery_docs_and_exports.py#L146-L187) and [runner fixtures](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/scripts/verify_sandbox_images.py).

**Change control** • [Repository decisions](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/AGENTS.md#L65-L79), [definition of done](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/AGENTS.md#L182-L190), [documentation workflow](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/docs/DOCUMENTATION_STANDARDS.md#L123-L144) and [document tooling](https://github.com/kherrera6219/theFactory/blob/768027d2b2de0883055dc312fcdb091626f20584/scripts/document_control.py). Keep the historical records intact. Update active instructions in the same change as each behavior change.

**Microsoft guidance** • [Windows editions and prerequisites](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/get-started/install-hyper-v), [Win32 distribution options](https://learn.microsoft.com/en-us/windows/apps/distribute-through-store/how-to-distribute-your-win32-app-through-microsoft-store) and [MSI/EXE submissions](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msi/app-package-requirements).

> **Scope of this handoff** • This swarm edition retains all 39 engineering work orders from plan 2.0. The original solo estimate does not apply to the swarm. GitHub links refer to the reviewed snapshot wherever possible. No code changes, branch updates, installations, migrations or live benchmarks were performed for this plan.
