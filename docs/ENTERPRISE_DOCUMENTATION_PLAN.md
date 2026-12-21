# theFactory engineering documentation plan

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Integrated locally — independent qualification and current benchmark evidence pending
Audience: Gemini, Codex, maintainers and technical reviewers
Owner: Codex

[Document ID TF-00-005](MASTER_INDEX.md#section-00)

## Controlled publications, 2026-12-21

The [master index](MASTER_INDEX.md) now groups the collection into 30 numbered sections. The [documentation standard](DOCUMENTATION_STANDARDS.md) defines the register, semantic revisions, approval evidence, Git checks and package generation. The original plan below records prior milestones. The baseline release does not grant technical approval or publish playbooks.

## Progress on 2026-12-20

**Integration.** The [engineering handbook](HANDBOOK.md) connects 16 subject areas with 18 supporting pages, including the [configuration guide](engineering-drafts/CONFIGURATION.md), [variable index](engineering-drafts/ENVIRONMENT.md) and [troubleshooting manual](engineering-drafts/TROUBLESHOOTING.md). The root README, catalog, setup sequence and operator navigation now point to this material. The baseline inventory remains tied to the original revision. No historical records were deleted or moved.

**Release disposition.** The [local observations](engineering-drafts/QUALIFICATION.md#local-observations-on-20-december-2026) document source review, test discovery and read-only probes. Phases 1–9 have documentation deliverables. The documentation work for phases 10–11 is integrated for this snapshot. Phase 12 remains open for independent review. No live evaluation or deployment work is authorized by this plan.

| Phase | Documentation result | Outstanding evidence |
|---|---|---|
| 10 · Benchmark evidence | [Six dated scorecards](engineering-drafts/BENCHMARKS.md) reviewed. All 42 recorded scoring decisions matched the scorer. | Record the tested revision and reconcile the three unscored runtime outcomes when the benchmark owner supplies evidence. |
| 11 · Repository integration | The handbook, root introduction, catalog, setup and operations guides are linked. All existing paths remain in place. | Recheck any concurrent edits against the final candidate before publication. No historical material was removed. |
| 12 · Qualification | The repository documentation validator passed. Local links, images, headings, configuration inventory and four rendered diagrams were checked. | Clean-machine installation, independent reader review, live acceptance, retention and recovery remain unverified. See the [worksheet](engineering-drafts/QUALIFICATION.md). |

**Benchmark handoff.** The [scorecard dated 21 December UTC](evidence/brownfield_benchmark_2026-12-21.json) was generated on 20 December at 10:46 PM Pacific. Four tasks recorded COMPLETE with passing runtime checks and preserved behavior. The Java, PHP and Python-to-Go records show VERIFIED without a runtime status or preservation verdict. Their causes cannot be established from this file. The report does not identify a tested commit. Do not label this a final release result. No new benchmark was initiated as part of documentation work.

**Evidence still needed.** Obtain sanitized captures of the Windows wizard, a blocked QC decision and a spend confirmation on a disposable test profile. Compare the final hosted diagrams and navigation with the local rendering. Review full-resolution imagery before distribution. The [verification queue](engineering-drafts/REVIEW.md) records deployment questions and the empty-input observation.

**Round 3.** The 15-file draft set now includes [security architecture](engineering-drafts/SECURITY_ARCHITECTURE.md), [data flows](engineering-drafts/DATA_FLOWS.md) and [activation and failure handling](engineering-drafts/ACTIVATION.md). The directory adds an operator check for each of the 70 roles. Offline helper exercises covered planner selection, dialect detection, deterministic briefs, empty output and stale validation evidence. The [review queue](engineering-drafts/REVIEW.md) records three additional follow-ups. No paid model, live mission or deployment change was involved.

**Round 2.** Twelve files now include [routing](engineering-drafts/ROUTING.md), [operations](engineering-drafts/OPERATIONS.md), [benchmark interpretation](engineering-drafts/BENCHMARKS.md) and an [acceptance worksheet](engineering-drafts/QUALIFICATION.md). All 43 original operation references and 20 default language routes were checked against source. Recomputing the recorded score flags matched 35 of 35 historical entries across five reports. The [review queue](engineering-drafts/REVIEW.md) distinguishes draft corrections from remaining live checks. Independent verification, stable benchmark evidence and publication remain pending.

### Round 1

The [reader guide](engineering-drafts/README.md) links the first drafts for phases 1–9. The [inventory](engineering-drafts/INVENTORY.md) covers all 363 tracked Markdown files at the baseline revision. The [review queue](engineering-drafts/REVIEW.md) has seven findings and a verification matrix. The [role directory](engineering-drafts/ROLES.md) covers 70 IDs, with explicit contract details for 27. Per-role call-site verification for the original 43, independent trials and benchmark evidence remain open. No publication or archival work has started.

## Coordination during benchmarks

**Gemini can continue the existing benchmark schedule.** Keep ownership of fixtures, measurements, logs, evidence, test fixes and release status. When results are ready, link the existing report from the [handoff](HANDOFF_CURRENT.md) with the tested revision and any unresolved limitations. No new run is needed for this plan.

**Codex owns documentation.** Initial drafting used separate Markdown files. The integration pass added documentation links and reconciled shared guides against the unchanged source baseline. Existing paths, benchmark data and generated contracts were retained. Recheck file ownership before any further edits.

Coordinate the documentation portion of [the existing enterprise plan](TEN_OUT_OF_TEN_ENTERPRISE_PLAN.md) Phase 5 here. Defer bulk cleanup. Do not infer that a running Gemini session has seen this note until it reads the handoff.

**Scope** covers engineering explanations, installation, operation, developer guidance and document assets. Exclude legal and company materials, source changes, scripts, CI configuration, dependencies, database changes, new services, installation on the benchmark machine, paid calls and publication. Record product defects separately for engineering.

## Baseline and navigation

Planning baseline is v2.4.0 at `24ea79b0`. The tracked Markdown inventory under `docs/` counted 345 files including 195 archived and 39 evidence files. These counts describe files, not verified coverage. Recount at execution and include root and component guides. Follow the [documentation standards](DOCUMENTATION_STANDARDS.md) and [diagram standards](DIAGRAM_STANDARDS.md).

Use [the docs landing page](README.md) for reader journeys and [the index](DOCUMENTATION_INDEX.md) for the complete catalog. Introduce these 16 sections as navigation first. Keep one authoritative page per subject and link to it from every relevant journey.

| Section | Starting point | Reader outcome |
|---|---|---|
| 01 Overview | [Product overview](00_PRODUCT_OVERVIEW.md) | Explain purpose, ownership, external dependencies and limits |
| 02 Getting started | [Setup sequence](setup/README.md) | Choose an installation path and verify first launch |
| 03 User guide | [Operator guide](user/OPERATOR_GUIDE.md) | Complete, recover and export a mission |
| 04 Architecture | [Architecture](ARCHITECTURE.md) | Trace one mission from intake through delivery |
| 05 Agent system | [Agent runtime](AGENT_SCALING_AND_HEARTBEAT.md) | Identify role, activation, authority and actual runtime |
| 06 Development | [Onboarding](DEVELOPER_ONBOARDING_GUIDE.md) | Set up a development environment and find relevant tests |
| 07 API reference | [Integration guide](API_INTEGRATION_GUIDE.md) | Follow a documented request, response and error path |
| 08 Data architecture | [Storage](STORAGE_LAYER.md) | Locate authoritative, replicated and temporary data |
| 09 Security | [Sensitive code handling](SENSITIVE_CODE_HANDLING_POLICY.md) | Identify trust boundaries and what leaves the machine |
| 10 Deployment | [Desktop installer](ELECTRON_INSTALLER.md) | Distinguish installed desktop, source and service prerequisites |
| 11 Operations | [Runbook](OPERATIONS_RUNBOOK.md) | Diagnose health, protect work and restore service |
| 12 Testing | [Quality gates](TESTING_QUALITY_GATES.md) | Interpret a pass, failure, block or skipped check |
| 13 Benchmarks | [Benchmark directory](benchmarks/) | Reproduce a published comparison and understand its limits |
| 14 Troubleshooting | [Error codes](ERROR_CODES.md) | Navigate from a symptom to a safe action and success check |
| 15 Reference | [Settings](SETTINGS_REFERENCE.md) | Find defaults, overrides and configuration precedence |
| 16 Decisions | [Governing decisions](ADR_DESIGN_RECONCILIATION_2026-08-01.md) | Distinguish active decisions from historical proposals |

## Execution checklist

### Documentation deliverables

- [x] **1. Inventory.** Record path, audience, document type, owner, reviewed revision, inbound links, overlap, discrepancy and proposed disposition. Include the existing setup sequence, root quick start, developer guides and component READMEs. Exit when each in-scope page is accounted for and conflicting instructions have an owner.
- [x] **2. Design navigation.** Draft routes for evaluator, first-time user, operator and contributor. Map each topic to its canonical page. Identify path references in scripts, tests, prompts and external bookmarks before proposing moves. Exit when each journey has a starting point and destination.
- [x] **3. Explain the product.** Draft a short introduction, a mission diagram and a capability table. Distinguish available features, experimental paths, prerequisites and proposals. Show AI provider costs and the distinction between local workspaces and remote inference. Exit when each material claim has a source or caveat.
- [x] **4. Reconcile installation paths.** Compare all seven setup steps with the desktop installer and source startup instructions. Cover resources, engine requirements, ports, certificates, images, provider setup, health checks, first mission, upgrade, data retention and uninstall. Flag untested steps. Reserve fresh-machine validation for phase 12.
- [x] **5. Draft the illustrated user manual.** Walk through a small new project, importing a copy of a ZIP, modifying it, checking migration equivalence, setting a cap, resolving a QC block and exporting. Use sanitized existing screenshots and alt text. List missing captures. Each workflow needs prerequisites, named controls, expected results and a safe recovery path.
- [x] **6. Trace architecture.** Prepare context, service, deployment and mission sequence diagrams. Trace an ordinary delivery and a blocked retry through routing, workers, budgets, persistence, QC and recovery. Match each transition to code and identify conditional services.
- [x] **7. Specify the agent system.** Reconcile the 70-role baseline with the current registry. Give every role a stable reference covering purpose, authority, trigger, inputs, outputs, tools, model selection, cost controls, dependencies, failure handling, source and tests. Distinguish configured roles, heartbeats and active workers. Record gaps explicitly.
- [x] **8. Prepare developer and API guides.** Trace a contributor setup, focused test, and extension examples for a role, language, provider and QC gate. Cross-check example routes, errors and events against checked-in contracts. Reference generated files without editing them.
- [x] **9. Map operations and data.** Cover PostgreSQL, Redis, Qdrant, Milvus, Neo4j and SeaweedFS. Identify writers, readers, data lifetime, outage behavior, recovery and evidence for each. Include credential handling, outbound calls, sandbox boundaries and the limits of offline operation. Record any unproven recovery procedure.

### Candidate evidence, integration and independent verification

A checked item below refers to documentation work for the reviewed snapshot. The separate release evidence requirements above remain open.

- [x] **10. Document tests and benchmarks.** Link Gemini's reviewed artifacts. Record revision, fixture, environment, model, concurrency, accepted output, cost, elapsed time, retries and exclusions. Include blocked and failed attempts. Separate targets from observations and partial checks from full execution. Build troubleshooting entries for missing dependencies, repeated QC blocks and stale progress.
- [x] **11. Integrate and preserve history.** Reconcile drafts against the final revision and any concurrent changes. Update reader navigation and the root overview in small documentation-only batches. Archive only confirmed duplicates or superseded guidance with dated provenance and successor links. Keep decisions, evidence and current handoff paths stable. If a move would require code changes, retain the original path.
- [ ] **12. Independently verify.** Have a fresh reader follow the supported installation paths in a separate clean environment, then complete a first mission and a ZIP import/export exercise using approved test resources. Have a second reviewer trace an API example and a recovery scenario. Record revision, environment, date, reviewer, result and unresolved gaps. Do not claim verification for unavailable environments.

## Publication criteria

1. Each current guide has the required metadata, a clear audience, a reviewed revision and a link back to navigation. Drafts and historical records are distinguishable from shipping behavior.
2. Every published installation path has recorded clean-environment results. Unverified paths remain clearly labeled. A new reader can find the correct guide without consulting development handoffs.
3. Review screenshots, examples and evidence for keys, private paths, customer data and inaccessible links. Provide text alternatives for diagrams and screenshots.
4. Run `python -B scripts/validate_documentation.py` in the project environment. Check local links, anchors, images and rendered diagrams separately. Review the scoped diff for accidental non-document changes.
5. Record independent review results and outstanding limitations in the handoff. Recheck affected pages when a release changes the UI, installation steps, routing, storage, API or QC behavior.

If a documentation batch causes broken references, restore only that batch's edits and keep the prior navigation available. Never reset the shared worktree.
