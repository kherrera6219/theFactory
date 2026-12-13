# theFactory | Future features and product direction

Document version: 2026.12.12
Last updated: 2026-12-12
Status: Proposed
Audience: Product owner, Gemini, maintainers and design partners

**Product direction for Kevin Herrera · Based on [9a3a5cb4](https://github.com/kherrera6219/theFactory/tree/9a3a5cb4a04996bb94d6febed31a0d5e7ebf7d30)**

> Give the PM a working example of what you need. Get a version you can try, evidence for every promise, and a safe way to change your mind.

See the [phased implementation plan](IMPLEMENTATION_PLAN_2026-12-12.md) for work items, release criteria and recovery steps.

## The product decision

Make theFactory exceptional at **changing software people already depend on**. Start with small teams that have a working business application, a backlog and limited time to supervise a coding agent. A project owner should be able to explain a change in business terms, check the result without reading source, and return a month later without explaining the whole system again.

Keep creation from scratch. Give new projects the same advantages starting with their first approved prototype. The most convincing product demonstration is the **second change** to a working application. It shows whether the PM remembers the owner's decisions, keeps prior behavior intact, controls cost and leaves the owner in charge.

### Three bets, in order

| Bet | What the owner gets | Why theFactory can deliver it |
|---|---|---|
| **1. A receipt for every promise** | Open an approved requirement and see its before/after result on the exact deliverable. | SOWs, Git workspaces, equivalence checks, runtime QC and artifacts already exist. |
| **2. Teach by demonstration** | Show the PM how work gets done. Replay the same workflow on the next version and inspect meaningful differences. | Combine multimodal intake and baseline capture with a new isolated workflow recorder and replay runner. |
| **3. A project that remembers** | Ask for the next change. See what stays fixed, what changes, what it costs and how to revert. | Extend project timelines, change orders, checkpoint commits, indexing and the cost ledger. |

**What I would ship first** — A local review screen for one failed and one corrected Java change. An owner should be able to tell which version works, why, and what remains untested in under a minute. Then offer the same review in a browser app where the user can perform the action themselves.

**Where this fits** — The [December audit](theFactory_Audit_2026-12-12.md) identifies correctness work. The [work queue](WORK_QUEUE.md) governs committed work. This proposal adds future product choices. No feature below is authorized, scheduled or marked complete by inclusion here.

## What deserves investment

**Protect the PM-led experience.** Keep the owner talking to one PM. Show developers source, tests and traces on demand. Keep the 20-language work and the existing one-specialist-per-mission routing. Retain the sandbox, opt-in external actions, approved SOW and cost policy.

**Raise the bar for delivery.** The 20-language integer-summing exercise is a useful common test. It cannot predict whether a specific Maven project, React application or Python-to-Go migration will work. The December audit found a completed Java change with no production implementation and a Flask change that was correctly blocked. Make those two outcomes permanent product tests.

**Make success visible.** If a delivery prevents a duplicate work order, show the owner one saved order after two submits. Test logs should explain the result when opened. The owner should not need to interpret six protocol streams to decide.

### Market reference points

The following public documentation informed these recommendations. It describes selected capabilities and does not establish their quality or an exclusive market position.

| Documented pattern | Product implication |
|---|---|
| [Kiro specs](https://kiro.dev/docs/specs/) cover requirements, acceptance criteria, planning and correctness checks. | Connect every required statement to evidence that survives export and later changes. |
| [Replit App Testing](https://docs.replit.com/features/agent/app-testing) includes browser testing and interactive replay. [Checkpoints](https://docs.replit.com/features/version-control/checkpoints-and-rollbacks) support recovery. | Make a recorded demonstration reusable across versions and distinguish restoring code from restoring data. |
| [GitHub agent sessions](https://docs.github.com/en/copilot/how-tos/copilot-on-github/use-copilot-agents/manage-and-track-agents) expose progress, usage and duration. | Translate activity into decisions, remaining budget and verified user outcomes. |
| [Codex worktrees](https://developers.openai.com/codex/app/worktrees/) support separate working copies. | Let users compare alternatives against the same frozen examples before choosing a revision. |

## How I would change Mission Control

| Surface | Default experience | Keep available in technical detail |
|---|---|---|
| Home | Resume my project, decisions waiting, last accepted version, budget available. Separate **Create**, **Change existing app** and **Compare versions**. | Health, agents, queues, provider status, protocol bus and databases. Show outages immediately if they affect the next action. |
| PM Chat | A brief that updates next to the conversation. Ask only about decisions that change scope, cost or acceptance. Let the owner attach examples and mark **must keep**. | Contract editor, assumptions, runtime targets, model and provider selection. |
| Repo Import | Show detected app, build command, baseline status and unsupported pieces before asking for build spend. | File coverage, dependency inventory, detected tooling, fallback analysis and environment details. |
| Mission detail | Show the last verified outcome, current work, next decision, spend and a realistic range for remaining work. A blocked item gets **Why**, **Options** and **Cost to retry**. | Slice commits, event chain, model calls, repair attempts and individual gate reports. |
| Output | Lead with **Try this version**, **Compare**, **Request change** and **Accept this revision**. Explain why any action is disabled. | File tree, patch, tests, package digest, SBOM, receipts and export. |
| Projects | Show accepted versions, active requests, decisions, operating assumptions and one-click return to the PM. | History, templates, audit trail, related missions and storage health. |

Use the same words everywhere. **Building** means work is underway. **Needs a decision** identifies a user action. **Blocked** identifies a failed mandatory check. **Unverified** means a necessary check could not run. **Ready for review** means required automated checks passed for this revision. **Accepted** requires a matching receipt. These are proposed user-facing summaries derived from underlying events, not a second mission state machine. Always show the blocking reason ahead of a phase name such as Verified.

## Ranked feature list

Rank reflects recommended sequencing for a small team. **Now** is the first product slice after its audit prerequisites. **Next** extends it to real projects. **Later** depends on repeatable evidence. **Explore** is an experiment, with no production commitment. **S** means one bounded surface, **M** spans a few components, **L** adds a runtime or cross-service workflow, **XL** needs multiple milestones. Sizes are relative, not calendar estimates.

| Rank | Feature | Stage | Size | Starting point | User outcome |
|---|---|---|---|---|---|
| 01 | [Requirement receipts](#f01) | Now | L | Extend SOW and QC | Know exactly what passed. |
| 02 | [Try the reviewed revision](#f02) | Now | M | Extend Output | Run an example before accepting. |
| 03 | [Project readiness check](#f03) | Now | M | Extend Repo Import | Find missing tools and broken baselines before spending. |
| 04 | [Recovery choices](#f04) | Now | M | Extend blocked missions | Salvage good work without starting over. |
| 05 | [Project memory with sources](#f05) | Next | M | Extend Projects | Stop repeating decisions across missions. |
| 06 | [Change order comparison](#f06) | Next | M | Extend PM continuation | See what the next request affects and costs. |
| 07 | [Interactive prototype approval](#f07) | Next | L | New design workflow | Approve the experience before the full build. |
| 08 | [Demonstration to regression test](#f08) | Next | L | New capture and replay | Teach the PM a workflow once. |
| 09 | [Behavior comparison for ports](#f09) | Next | L | Extend equivalence | Change languages while keeping business rules. |
| 10 | [Version history and reversible changes](#f10) | Next | M | Extend Git checkpoints | Restore a working version safely. |
| 11 | [Budget choices and calibrated quotes](#f11) | Next | M | Extend estimator and ledger | Decide where a stronger model is worthwhile. |
| 12 | [Language and workload scorecard](#f12) | Now | M | Extend test evidence | Know whether this exact job is supported. |
| 13 | [Decision inbox and simple mode](#f13) | Now | S | Extend Home | Make progress without interpreting infrastructure. |
| 14 | [Local execution and data settings](#f14) | Next | L | Extend provider controls | Choose what may leave the PC. |
| 15 | [Cross-component change planner](#f15) | Later | XL | Extend project orchestration | Change a UI, service and database together. |
| 16 | [Release rehearsal](#f16) | Later | L | Extend exports | Verify a clean install and upgrade before shipping. |
| 17 | [Supervised maintenance](#f17) | Later | L | New recurring workflow | Turn a reported issue into a reproducible repair. |
| 18 | [Reusable project kits](#f18) | Later | M | Extend templates | Start similar projects with proven rules. |
| 19 | [Measured model selection](#f19) | Explore | L | Extend provider routing | Choose by verified results per dollar. |
| 20 | [Compare two proposed solutions](#f20) | Explore | M | New comparison workflow | Choose between materially different approaches. |

## Feature specifications and acceptance tests

<a id="f01"></a>
### 01 · Requirement receipts

Give every approved requirement a stable ID, example input, expected result, evaluation method and owner. Label it **new behavior**, **must preserve**, **intentional change** or **human judgment**. Freeze the examples before coding. A trusted evaluator holds back additional cases. A specialist can suggest tests but cannot silently rewrite the acceptance set.

**First cut** — Render one row per requirement in Output, with before/after results and links to the exact test, patch and evidence. Separate a skipped test from a failed one. A subjective request like "looks professional" needs human sign-off.

**Acceptance** — The original LedgerCalc patch fails a repeated-reference example. A valid implementation passes that example and preserves legacy entries. Replacing the bundle invalidates the receipt. A test-only edit is allowed for a test-only SOW. File counts never substitute for behavior. Depends on audit 01, 03, 07 and 12.

<a id="f02"></a>
### 02 · Try the reviewed revision

Offer an isolated input/output comparison for a CLI, request/response examples for an API and a disposable preview for a web app. Use the same input on the original and candidate, with a reset button. Highlight only fields that differ. Start with small fixtures and read-only results. A preview remains a candidate until accepted.

**Acceptance** — An owner can repeat a case and open the evidence for the identical artifact digest. A blocked candidate can be inspected in isolation but cannot appear in final downloads. A missing runner produces Unverified. Keep execution inside the existing sandbox path. Depends on 01 and audit 02–03.

<a id="f03"></a>
### 03 · Project readiness check

Before a paid change, show detected framework, locked dependencies, build and test commands, unsupported components, baseline failures, required external services and environment compatibility. Offer **Proceed**, **Repair setup first**, **Narrow scope** or **Cancel**. State exactly what a limited review cannot verify. Run deterministic discovery locally first.

**Acceptance** — A missing Maven dependency, a workspace path containing spaces and a pre-existing failing Flask test produce three different explanations. No model call is billed for local discovery. Offer a separate approved setup mission where needed. Depends on audit 04, 05, 09 and 15.

<a id="f04"></a>
### 04 · Recovery choices

For each blocker, explain what failed, what remains usable and the lowest-cost valid next action. Offer targeted retry from a known good checkpoint, revise scope, request human input or stop. Keep the original gate and failure record visible. A platform outage should not spend the code repair budget.

**Acceptance** — Recreate the Flask regression. The PM identifies the broken baseline, retains the failed comparison, proposes a bounded correction and repeats every affected check. Restarting the desktop or double-clicking retry cannot launch two paid attempts. Depends on audit 02, 10 and 13.

<a id="f05"></a>
### 05 · Project memory with sources

Give Projects an editable list of decisions, constraints and rejected choices. Each entry carries its source, owner, effective version, project scope and status. Distinguish an owner's decision from a model suggestion. Let the owner pin, supersede, export or remove a decision. Retrieve relevant items at SOW time.

**Acceptance** — A second mission remembers "Java 8 required" and explains where it came from. A request to upgrade Java triggers a decision. A different project inherits nothing unless the owner imports a template. Deleted memory stops appearing in proposals.

<a id="f06"></a>
### 06 · Change order comparison

Build on Continue with PM. Show the previous SOW beside a proposed delta covering added, removed and unchanged requirements, affected files and screens, estimated cost change, tests to rerun and possible data changes. Separate a defect in an accepted requirement from a new feature.

**Acceptance** — "Add a status filter" carries pagination and export rules forward. "Remove export" asks for approval to retire that requirement. If the accepted project revision moves during review, recompute the comparison. Depends on 01 and 05.

<a id="f07"></a>
### 07 · Interactive prototype approval

Let owners choose **Prototype first** for new visual projects. The PM proposes a lightweight style sheet with brand colors, typography, layout, accessibility expectations and reusable components. Show a navigable critical path using sample data, including empty, loading and error states. Support comments attached to one element. Keep the prototype budget separate from the full build.

**Acceptance** — The owner can approve a mobile layout, reject the desktop layout and request one revision without launching a backend build. The production candidate shows a comparison against the approved prototype. A mocked integration is labeled throughout. Visual approval cannot claim functional success.

<a id="f08"></a>
### 08 · Demonstration to regression test

Let the owner demonstrate a task inside an isolated test copy. Capture approved actions and expected outcomes, with a review step before saving. Convert clicks into semantic steps such as "save this order twice and verify one order exists." Prefer stable labels and data checks to screen coordinates. Omit passwords, personal content and unrelated screens. Keep recordings local by default.

**Acceptance** — A renamed button can be remapped with confirmation. A duplicate order fails even when the page looks correct. A missing control stops replay with a clear explanation. The owner can inspect and delete the recording. Start with browser forms only. Depends on 01–02 and 14's data rules.

<a id="f09"></a>
### 09 · Behavior comparison for ports

For a language migration, run original and candidate against the same independent examples. Compare return values, error behavior, side effects, ordering, rounding and response shape. Show the smallest input that exposes a mismatch. Permit narrowly approved differences and keep a record of why.

**Acceptance** — A Python-to-Go port with a wrong total or exit code fails. The evaluator never exposes the reference implementation to the generator. Approved timestamp normalization cannot hide missing fields. Include the original and target binary identities. Depends on 01, 03 and audit 06–08.

<a id="f10"></a>
### 10 · Version history and reversible changes

Turn internal checkpoints into named owner-visible versions. Show what changed, who accepted it and which migrations ran. Restore into a new workspace for review. Preserve the latest copy. Separate code restoration from database or external effects and flag irreversible operations before approval.

**Acceptance** — Return from version three to version one in a fresh workspace, rerun the old examples and preserve versions two and three. A database change with no validated recovery plan prevents a claim that the rollback is complete.

<a id="f11"></a>
### 11 · Budget choices and calibrated quotes

Show an economical plan, a recommended plan and an extended validation plan. State which optional work differs. Keep required checks identical. Use prior outcomes by task type and stack to adjust estimates, with a sample count and fallback when evidence is thin. Reserve spend before a paid call. Ask before exceeding the approved limit or changing data destination.

**Acceptance** — A hard cap stops the next call before it starts, including concurrent retries. Separate model spend from infrastructure and human review. Show estimate versus actual, wasted retries and cost of the next proposed action. Depends on audit 10.

<a id="f12"></a>
### 12 · Language and workload scorecard

Replace a single support claim with a matrix by language, framework, runtime version and job type. Distinguish route, compile, start, run project tests, execute independent examples, preserve behavior and install exported bundle. Show the date, build, denominator, retries, cost and skipped checks. Measure UI-driven missions alongside scripted ones.

**Acceptance** — All 20 languages show the existing common-task results with their actual scope. A CLI success cannot turn a multi-file web framework green. Start with Java/Maven, Python/Flask, TypeScript/browser and Python-to-Go. Retain all failed attempts. Depends on audit 06–08.

<a id="f13"></a>
### 13 · Decision inbox and simple mode

Group open requests by project and show only items needing a human decision. Each card has the PM's recommendation, alternatives, cost, consequences and link to evidence. Keep failures visible until addressed or acknowledged. Put historical failures in history. Provide an accessible keyboard path and technical detail on demand.

**Acceptance** — In a mix of 25 old failures and one actionable blocker, an owner can identify and open the blocker in two interactions. Acknowledging an alert cannot mark a mission successful. A returning user sees the same decision state after restart.

<a id="f14"></a>
### 14 · Local execution and data settings

Offer a per-project summary of what stays local, what a selected provider receives and which actions require approval. Preview the categories of outbound material and let owners exclude folders. Offer a strict local-only mode for supported jobs, with a capability check for available hardware and local models. If it cannot run, say so before accepting the job.

**Acceptance** — Test local-only with external connectivity unavailable and a configured remote fallback. The mission completes locally or pauses with an explanation. The operator can export a sanitized record of providers used. Preserve existing vault and sandbox boundaries. Local desktop installation alone must never imply offline inference.

<a id="f15"></a>
### 15 · Cross-component change planner

Represent a full application as a project with linked missions for UI, API and storage. Start from a shared interface contract and versioned test data. Keep one specialist per mission. Sequence dependencies and run the assembled application against the approved user journey before project acceptance.

**Acceptance** — A TypeScript form and Python API both pass unit tests but disagree on a field name. The integration check must catch the mismatch. A data migration must be rehearsed on disposable data. Resume only affected work and rerun the integrated journey. Depends on 01, 03, 06 and 10.

<a id="f16"></a>
### 16 · Release rehearsal

Extend the existing export path with a clean-room installation on one declared target. Produce a versioned package, configuration checklist, dependency inventory, run instructions, recovery plan and results tied to the artifact. Make repository publication and deployment separate opt-in actions.

**Acceptance** — Install on a fresh target without developer caches. Start, exercise a core task, upgrade and rehearse rollback. A missing environment variable fails with an actionable message. The owner can verify the download against the accepted digest. Depends on 02, 03, 10 and audit 12.

<a id="f17"></a>
### 17 · Supervised maintenance

Let an owner attach a support report, sanitized logs or an issue to a released version. The PM reproduces it in isolation, proposes a failing case, estimates the fix and links the result to a change order. Later, offer scheduled compatibility checks on opted-in projects with explicit budgets.

**Acceptance** — A reproducible issue fails on the released version and passes on the candidate. An unreproduced issue remains marked as such. No background job can publish, spend beyond policy or edit the owner's live installation. Depends on 05, 06, 11 and 16.

<a id="f18"></a>
### 18 · Reusable project kits

Turn templates into versioned sets of sample workflows, design tokens, example data, acceptance checks and packaging defaults. Start with a field-service work order app and a reporting CLI. A kit should save planning work without inheriting another client's code, settings or records.

**Acceptance** — Two clean projects use the same kit while keeping decisions and data separate. Owners can inspect a kit update and accept selected changes. Each supported kit must pass a clean-build example before publication.

<a id="f19"></a>
### 19 · Measured model selection

Compare permitted models by task type using the same project snapshot, budget and hidden checks. Report verified deliveries per dollar, time to first correct result and repair rate. Start in recommendation-only mode. Respect owner provider preferences and never route restricted content to a new provider to improve cost.

**Acceptance** — Include failures in the cost denominator, display sample sizes and ties, and withhold recommendations on insufficient data. A cheap model that repeatedly needs repair can lose to a higher-priced model. Freeze a holdout set before comparing. Depends on 11, 12 and 14.

<a id="f20"></a>
### 20 · Compare two proposed solutions

Offer an explicit experiment for consequential choices, such as a minimal patch versus a module replacement. Start two isolated candidate missions from the same immutable base and cap their combined cost. Compare acceptance, preservation, maintenance burden and measured performance. Show the tradeoff in PM language.

**Acceptance** — Both candidates face the same checks. Neither writes to the accepted project. An owner can select one or neither and inspect the cost difference. Stop the experiment if the improved result does not justify added spend. Depends on 01, 10 and 11.

## First implementation sequence

This is an order for review, not a delivery date. A small team should aim to complete one end-to-end example before generalizing.

| Step | Bounded change | Existing place to start | Exit test |
|---|---|---|---|
| 0. Establish trust | Correct the Java path collision, protect acceptance fixtures and isolate candidates from final outputs. | `shared_runtime/pii_guard.py`, `mission_flow_v2/phases_build.py`, `workspace.py`, `scripts/run_brownfield_benchmark.py` | Old Java patch fails for missing behavior. Flask remains blocked. A test-only SOW can still pass. |
| 1. Record proof | Give one Java requirement an ID and store a baseline and candidate result against the applied tree. No new service. | `sow_store.py`, `baseline_verification.py`, `equivalence_verifier.py`, `storage_artifacts.py` | Replay on a clean project. Missing evidence stays Unverified. A changed test definition invalidates the result. |
| 2. Make proof visible | Add a read-only Review section to Output. Use one summary for list, detail and approval. | `ChatSowSection.tsx`, `missions/output/page.tsx`, `OutputHeader.tsx`, `DeliveryPanel.tsx` | A user can distinguish the failing and corrected candidates without opening logs. Old missions display limited historical evidence. |
| 3. Connect approval | Bind acceptance, promotion and download to the same immutable revision and digest. Keep final packaging deterministic. | `review_policy.py`, `routes/missions.py`, `deploy_exporter.py`, `review-approvals.ts` | A stale tab cannot approve a replaced bundle. A blocked candidate stays out of the final directory. |
| 4. Make it repeatable | Add readiness, recovery and a four-workload scorecard. Add the decision inbox after there is a reliable status to display. | `workspace_indexer.py`, `dependency_provisioner.py`, `sliced_execution.py`, `mission_attention.py`, `docs/evidence/` | Fresh install exercises all four workloads. A platform failure is distinguished from a code defect. |
| 5. Make it a project | Demonstrate a prototype, approved change, replayed journey and return to an older version. | Projects, PM change orders, workspace commits and a new isolated browser test harness | Close and reopen the desktop between changes. The accepted criteria, decisions and versions survive. |

Orchestrator filenames above are under `services/orchestrator/orchestrator/`. UI filenames refer to Mission Control. These are starting points to inspect at implementation time. Keep external API changes versioned and reviewed. Do not introduce an independent delivery verdict in the UI.

### Minimum evidence record

Store one immutable result per **requirement × revision × check**. Reuse the existing artifact store and link larger logs by reference. This is a proposed internal data shape.

| Fields | Why they matter |
|---|---|
| Project ID, mission ID, parent revision, candidate tree digest, exported bundle digest | Identify the code executed and the package reviewed. A packaging check links the two. |
| Contract revision, requirement ID, risk class, expected result, test fixture digest, evaluator identity | Establish what was promised, how it was checked and who controlled the check. |
| Execution scope, runtime image digest, baseline and candidate outcomes, observed result, timestamps, evidence location | Separate a real behavior check from compilation, startup, simulation or missing evidence. |
| Required or advisory, decision, exception reason, reviewer and receipt | Make explicit exceptions visible. An exception must never be counted as a passing test. |

A new behavior should distinguish the original from the candidate. If the original already passes, tell the PM it may already be implemented or the example may be too weak. A preservation check should pass on both. A pre-existing failure remains separately visible. Human judgments stay open until reviewed. When code, contract or evaluation inputs change, mark affected results stale and re-evaluate before approval.

## How to demonstrate the difference

**Five-minute scenario — a field-service dispatch app**

1. **Show the problem.** A technician loses signal after submitting a work order. A retry creates a duplicate. The owner demonstrates two submits and asks for one job. A separate new job at the same address must still be allowed.
2. **Agree on examples.** The PM proposes the repeated submission, a distinct job, and the existing export as three checks. The owner confirms that a submission reference identifies a retry. The PM shows estimated spend and asks for approval.
3. **Demonstrate a convincing failure.** A candidate displays a success message twice and stores two jobs. The review shows the persisted count. Acceptance is unavailable.
4. **Compare the correction.** The corrected version produces one job, permits the distinct job and preserves export. The owner tries it, reviews the evidence and accepts that revision.
5. **Come back later.** Ask for a priority badge. The PM carries forward the duplicate rule, shows the design delta and repeats the original examples. Demonstrate how to restore the prior version without touching live customer data.

Use synthetic data. Label a mock or recorded result explicitly. Only promote this demonstration as live once the actual sandbox, review and delivery path have reproduced it.

## Measures for deciding what to build next

All targets below are proposed evaluation criteria. The original 20-language evidence is separate. Do not spend money on new evaluations without an approved limit.

| Metric | Measurement | Suggested decision rule |
|---|---|---|
| False completion | Accepted-as-ready candidates that fail an independent required check, divided by all independently rechecked ready candidates | Any known false completion blocks promotion for the affected workflow. Report denominator and untested candidates. |
| First-pass and eventual success | Eligible requests passing the first candidate versus passing within the repair budget | Report both per workload. Keep blocked, skipped and failed outcomes visible, including reasons. |
| Cost per verified outcome | All model spend including retries and failed attempts divided by independently verified deliveries | If none pass, show spend and zero verified deliveries. Use the same workload mix when comparing. |
| Review clarity | Give five unfamiliar users a failed and corrected release with the order varied | At least four identify the safe candidate and the failed requirement in under one minute. Record confusion before changing navigation. |
| Continuity | Run a second change on the accepted project after restart | All must-preserve examples still pass. No repeated questions about pinned decisions unless they conflict. |
| Quote calibration | Compare actual cost to the displayed range and approved ceiling by task family | Publish range coverage with sample size. Investigate every unapproved ceiling overrun. |

**Initial evaluation set** — Four workloads (Java ledger, Flask orders, browser work orders, Python-to-Go CLI), each with a feature addition, a seeded regression, an environment failure, a no-op candidate and a follow-up change. That is 20 scenarios, separate from the 20-language suite. Run deterministic fixtures in ordinary CI where possible. Run live model trials separately under a spend limit. Keep a rotating holdout set unseen by the generator. Twenty scenarios are a starting point for diagnosis, not statistical proof of general reliability.

## What I would defer

- Additional languages until the workload matrix makes existing strengths and gaps visible.
- More always-on agents or a second orchestration engine. Preserve the settled single-specialist design and add coordination at the project level only when justified.
- Fully automatic deployment, automatic data rollback or unsupervised model switching before the owner can review the exact change, evidence, cost and permissions.
- A marketplace, enterprise dashboards and broad integrations before a returning user can confidently request the second change.

**Next decision for the owner** — Use the Java case as the internal regression milestone and the dispatch example as the customer-facing demonstration. If owners cannot reliably identify which version is safe, improve the review experience before expanding the feature list.
