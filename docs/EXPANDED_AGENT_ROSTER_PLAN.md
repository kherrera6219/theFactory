# theFactory | Phased expansion from 43 to 70 agents

Document version: 2026.12.20
Last updated: 2026-12-20
Status: Implemented (v2.4.0)
Audience: Maintainers, operators, and AI coding agents

**Implemented (`v2.4.0`) · December 20, 2026 · Phases 0–6 shipped across 70 registered agents**

The first release target is **48 registered roles**. Give theFactory a technical plan before expensive work, independent proof at acceptance, and enough expertise to modernize a small application across operating systems. Expand further only when benchmarks show a benefit. The IDs below are reserved in this proposal only.

## Release sequence

| Phase | Capability | Added | Roster | Demonstration |
|---|---|---:|---:|---|
| 0 | Routing, cost and evidence baseline | 0 | 43 | Replay simple and complex missions |
| 1 | Architecture and independent acceptance | 2 | 45 | Detect a missing feature in an otherwise working app |
| 2 | Application modernization and portability | 3 | 48 | Port a small repository and report results per OS |
| 3 | Data migration, reliability and maintainability | 5 | 53 | Reconcile a database copy and rehearse rollback |
| 4 | Legacy source analysis, Pod E | 10 | 63 | Preserve behavior across multiple legacy dialects |
| 5 | Product and industry specialties | 7 | 70 | Exercise isolated specialist workflows |
| 6 | Release qualification | 0 | 70 | Compare cost, quality and time with the original roster |

Phase 4 precedes the broader product specialties because whole-repository modernization is the primary use case. Stop at any passing milestone. Keep all six existing data services available.

## Phase 0 — Establish the baseline

1. Freeze a reproducible 43-role benchmark. Record the commit, input ZIP digest, model versions, tier, caps, sandbox images, acceptance checks and enabled services. Separate first attempts from retries.
2. Extend the registry with a machine-readable contract for each new role. Define triggers, exclusions, required inputs, allowed tools, output schema, decision authority, evidence, budget, timeout and fallback. Keep role IDs stable even when activation order differs from numerical order.
3. Have PM extract requirements and CEO approve a bounded activation plan. Use deterministic routing first. Store activation reasons and skipped roles. Feed workers only relevant context. An idle definition receives no prompt, tokens or dedicated worker.
4. Keep one target pod manager and one target language specialist per mission. Temporary slice workers inherit the lead's contract and shared budget. Reject undeclared output paths before merge. Serialize overlapping changes. Preserve sandbox isolation and existing source-only delivery rules.
5. Recheck previously observed QC risks against the current build. A cached runtime pass must never bypass required security, visual or acceptance failures. A timeout, missing check or dry run cannot certify a repair. Refresh all affected evidence after a code change.

**Exit test.** Run a single-file calculator, an imported bug fix, a multi-slice app and a port with the expansion disabled. Preserve existing routes and outputs. Simulate a stale pass, failed security review, missing evidence, conflicting file edits and a budget pause. Require the correct outcome after retry and restart.

## Phase 1 — Plan the work and prove delivery

| Role | Activate when | Deliverable and authority |
|---|---|---|
| AGENT-44-ARCHITECT | Before planning a multi-component build, port, new platform or significant interface change | Architecture decision record, component map, shared schemas, dependency order and file ownership. Return incompatible constraints to PM. |
| AGENT-60-VALIDATOR | At contract approval to define evidence, then before acceptance for changed or required criteria | Requirement-to-evidence matrix tied to the final artifact digest. Block unsupported mandatory claims. Leave user acceptance to the operator. |

PM owns scope. CEO owns resource allocation. The Architect defines interfaces. The pod manager validates the slice plan and assigns work. Tester writes checks, RQCA executes them, and the Validator matches independent evidence to the approved requirements. Reuse existing evidence deterministically when possible.

**Exit test.** Give a working app three approved requirements and deliberately omit one. A passing smoke test must leave that requirement unverified. Make a repair, invalidate superseded evidence and demonstrate that the wrong revision cannot pass. A one-file calculator uses no new model calls.

## Phase 2 — Reach the 48-role milestone

| Role | Activate when | Deliverable and handoff |
|---|---|---|
| AGENT-45-DATABASE | Persistent storage, schema changes or transactional behavior | Schema, keys, constraints, transaction boundaries and index rationale. Tester receives integrity checks. |
| AGENT-46-MIGRATION | Existing software changes language, runtime or architecture | Read-only source inventory, business rules, dependency replacements, preservation cases, exclusions and rollback checkpoints. Architect receives the mapping. |
| AGENT-48-PLATFORM | OS change, multiple OS targets or native integration | Target matrix covering paths, permissions, native libraries, packaging and test environments. HW owns resource limits and Deploy owns packaging. |

**Pilot.** Import the existing Python CLI fixture and port it to Go. Repeat with a small SQLite-backed application using a copied database. Add Windows, macOS and Linux checks for paths containing spaces, Unicode, line endings and case sensitivity. Use the same behavior fixtures on each OS.

**Exit test.** Verify the input digest is unchanged, all ten existing CLI vectors pass, database constraints survive, and every requested OS has a separate result. Mark unavailable platforms unverified. Require a real run on each target before claiming full portability.

## Phase 3 — Data and operational readiness

| Role | Trigger | Required output |
|---|---|---|
| AGENT-47-DATA-MIGRATION | Historical data must move | Field mapping, restartable import, reconciliation, rejected-record log and rollback rehearsal. Database owns schema design. |
| AGENT-49-PERFORMANCE | Explicit latency, throughput, memory or frame budget | Reproducible workload and measured baseline versus candidate, with hardware and thresholds. |
| AGENT-50-REVIEWER | High-risk or cross-component diff | Independent findings with file locations, severity and regression checks. Deduplicate pod audit findings. |
| AGENT-51-DOCUMENTATION | Operator handoff, complex API or requested documentation | Extend the existing documentation pack with verified workflows, examples and runbooks. Skip routine template generation. |
| AGENT-55-SRE | Long-running service or explicit availability objective | Health probes, failure scenarios, recovery objectives, monitoring and rollback evidence for Deploy. |

**Exit test.** Import a synthetic backup with nulls, duplicates, Unicode, decimal values and broken references. Interrupt and resume twice. Reconcile keys, totals and rejected rows. Demonstrate rollback without production credentials. Run the documented recovery steps and reproduce the performance report. No automatic production cutover.

## Phase 4 — Pod E for legacy source analysis

Pod E operates during discovery. Analysts extract rules and fixtures from read-only snapshots. The existing target pod remains the sole implementation owner. Keep analyst capability separate from target-language support, compiler availability and verified execution.

| Role | Trigger | Output or first test |
|---|---|---|
| AGENT-61-PODE-MGR | Recognized legacy sources | Inventory dialects and dependencies, select relevant analysts and resolve mixed-source boundaries. |
| AGENT-62-PODE-AUDIT | Legacy mapping ready | Trace source rules to target tests and flag any unsupported assumptions. |
| AGENT-63-COBOL | COBOL and copybooks | Decimal formats, records and control flow. Start with leap years, then packed decimals. |
| AGENT-64-FORTRAN | Fixed or free form Fortran | Numeric precision, array bounds and implicit types. Start with triangle area. |
| AGENT-65-VB | VB6 or VBA | Forms, events, conversions and external controls. Start with the subnet calculator. |
| AGENT-66-PASCAL | Pascal or Delphi | Unit map, component events and numeric behavior. Start with calculator precedence. |
| AGENT-67-RPG | IBM RPG or RPGLE | Record layouts, indicators and date rules. Start with date conversions. |
| AGENT-68-ASSEMBLY | Supported processor dialect | Register widths, flags, overflow and memory assumptions. Start with 6502 Fibonacci. |
| AGENT-69-ADA | Ada source | Range constraints, exceptions and tasking assumptions. Start with a bounded counter. |
| AGENT-70-MAINFRAME | JCL, CICS or related environment artifacts | Job sequence, datasets, transaction boundaries and external dependencies. Start with a two-step batch job. |

**Rollout.** Start with manager, auditor and COBOL. Add one analyst at a time behind a capability flag. Reuse the C-to-Rust GCD exercise as a control that must bypass Pod E. Progress from exercises to small complete repositories, then mixed repositories.

**Exit test.** Each enabled dialect must detect an unsupported construct, pass known-answer cases and catch a deliberately altered result. Distinguish paired original-versus-target execution from fixture-only verification. Declare missing runtimes and external systems. Never mark an unexecuted original as verified.

## Phase 5 — Activate product specialties independently

| Role | Trigger and ownership | Acceptance example |
|---|---|---|
| AGENT-52-ACCESSIBILITY | UI accessibility scope, alongside Designer | Detect a keyboard trap and reproduce the corrected navigation sequence. |
| AGENT-53-LOCALIZATION | Multiple locales, currencies or writing directions | Verify date, number, plural and right-to-left display fixtures. |
| AGENT-54-NETWORK | Distributed services, private networks or disconnected operation | Produce allowed communication paths and verify operation under denied outbound access. |
| AGENT-56-PRIVACY | Personal or sensitive data | Map data flows, retention and redaction. Demonstrate synthetic sensitive fields stay out of logs and shared memory. |
| AGENT-57-GAME | Interactive simulation or game rules | Supply state transitions, deterministic replay cases and simulation budgets. Designer and Audio retain presentation ownership. |
| AGENT-58-MOBILE | Mobile target | Test lifecycle, touch, permissions and interrupted sessions on the selected targets. |
| AGENT-59-INTEGRATION | Third-party APIs, queues or external systems | Provide interface contracts and verify retries, duplicate events and outages with mocks. Broker retains model-provider routing. |

**Exit test.** Run one positive and one negative routing case per role. Combine Mobile, Game and Accessibility on a small original game. Confirm that ordinary CLI missions activate none of them. Keep production data out of the pilot. Apply privacy controls from Phase 0 even before the dedicated role exists.

## Phase 6 — Qualify each release

Rehearse these checks after every phase. Compare the expanded build with both its immediate predecessor and the original 43-role baseline. Proposed thresholds are initial engineering targets, pending baseline measurements.

| Measure | Proposed release rule |
|---|---|
| Idle roles | Zero inference calls from unselected roles. No extra model calls on the simple control. |
| Quality | No new failures on previously verified cases. Every seeded mandatory failure blocks acceptance. |
| Cost | Compare total API spend including retries and failed attempts divided by verified successes. Report zero successes as a failed benchmark. Investigate any increase over 10% on equivalent scope. |
| Speed | Compare median elapsed time and slowest stage across at least five paired runs per fixture. Separate queue time, generation, repairs and verification. |
| Evidence | Every mandatory receipt points to a check, outcome and current artifact digest. No silent passes on unavailable tools. |
| Recovery | Replay duplicate and out-of-order messages, conflicting verdicts, worker cancellation and restart. No lost failures, duplicate charges from replay or duplicate commits. |

Use mocked providers for routing tests. Run paid comparisons only within an approved benchmark budget. Report actual model costs separately from estimates or missing prices. Never treat missing pricing as zero.

## Implementation checklist for each role

- **Register.** Update `agent_registry.py`, `agent_personas.py`, model routing, service identity checks, heartbeat labels and generated roster counts. Distinguish registered, selected, running and completed in Mission Control.
- **Connect.** Wire the role into the appropriate `mission_flow_v2` phase. Record selection, tool use, evidence, elapsed time and cost through the existing audit and accountant paths. Reuse current services before adding infrastructure.
- **Protect.** Scope stored lessons by customer and project. Share only approved, sanitized knowledge. Attach provenance and expiry. Disable external lookups for disconnected missions.
- **Gate.** Track independent verdicts by mission, revision, role and check. Reuse a logical event ID for retries and assign a new ID for changed evidence. Preserve the pod audit when other Delta messages arrive.
- **Release.** Run targeted tests, full regression, schema checks, UI tests and a packaged desktop smoke test. Update the roster diagram, handoff and operator guide. Enable by mission class behind a reversible flag.
- **Roll back.** Stop new activations, drain or cancel temporary workers, retain audit history and pin in-flight missions to their original plan. If a mandatory check becomes unavailable, pause for review.

**First engineering work order:** Capture the four baseline fixtures, implement the role contract and regression tests, then pilot AGENT-44 and AGENT-60 on the same imported application. Review evidence and cost before enabling Phase 2.

---

## Implementation Summary (`v2.4.0`, 2026-12-20)

All Phases 0–6 are implemented and shipped in **`v2.4.0`**:

- **70 registered roles with 4-tier routing (`13 T1 / 38 T2 / 7 T3 / 12 T4`):** `AGENT-44-ARCHITECT` through `AGENT-60-VALIDATOR` plus read-only Pod E (`AGENT-61-PODE-MGR`, `AGENT-62-PODE-AUDIT`, and 8 legacy dialect analysts `AGENT-63-COBOL` .. `AGENT-70-MAINFRAME`) registered in `services/orchestrator/orchestrator/agent_registry.py` with frozen `RoleContract` dataclasses, full 8-part `agent_personas.py` profiles (including bespoke `master_instruction` strings and `"legacy_analyst"` category coverage), `LegacyAnalystAgent` in `agent_base.py`, heartbeats (`heartbeat_service.py`), role-specific protocols/topics/Knowledge Lake store bindings & 4-tier model routing (`gemini-4-{carbon,neon,helium,hydrogen}`, `gpt-6.{3-astra,2-sol,1-terra}`/`gpt-6-luna`, `claude-{fable-5-2,opus-5-5,sonnet-5-5,haiku-5-5}`) in `agent_integrations.py`, and Mission Control `STATIC_AGENT_SLOTS` (`apps/mission-control/app/(shell)/settings/model-options.ts`).
- **Live protocol bus isolation & emissions:** Generalized `support_delta_verdicts` isolation in `main.py` so `AGENT-60-VALIDATOR`, `AGENT-50-REVIEWER`, `AGENT-62-PODE-AUDIT`, and all Support Ring verdicts never clobber the EDCP-02a pod-audit gate; wired non-blocking `record_support_agent_action`, `send_alpha_directive`, `send_sigma_knowledge`, `send_delta_audit`, and `knowledge_lake.index_mission_lesson` calls in `phases_build.py` and `phases_runtime.py` (zero emissions when unselected).
- **Deterministic zero-idle activation (`services/orchestrator/orchestrator/expanded_roles.py`):** `plan_expanded_role_activations()` routes purely deterministically (zero LLM tokens for unselected roles; simple single-file CLI/calculator controls activate 0 expanded roles). Gated by `EXPANDED_ROSTER_ENABLED` and `POD_E_LEGACY_ANALYSIS_ENABLED` in `settings.py`.
- **Pipeline wiring:** Integrated into `mission_flow_v2/phases_build.py` (pre-build planning, read-only Pod E legacy discovery, compact specialty briefs, context propagation), `llm_delegation/prompts.py` (injected into the **stable prompt prefix** for prefix caching), and `mission_flow_v2/phases_runtime.py` (post-build verification roles, `AGENT-50-REVIEWER` deduplication against pod audits, and `AGENT-60-VALIDATOR` digest-bound requirement-to-evidence matrix with stale-digest invalidation).
- **UI & dark-theme polish:** Updated Settings (`70 agents`, `12 / 46 / 12` tier presets, 72 vault slots) and fixed dark-theme KPI contrast in `CostPanel.tsx` (`var(--text-primary)` → `var(--color-text-primary, #f8fafc)`).
- **Verification:** Covered by `services/orchestrator/tests/test_v240_expanded_70_agent_roster.py` and updated 70-agent assertions across backend and Playwright E2E suites.
