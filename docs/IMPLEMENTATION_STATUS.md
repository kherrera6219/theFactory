# Implementation Status

Document version: 2026.12.30
Last updated: 2026-12-30
Status: Canonical
Audience: Operators, developers, maintainers, and auditors

[Document ID TF-01-003](MASTER_INDEX.md#section-01)

[Master index](MASTER_INDEX.md) | [Handbook](HANDBOOK.md) | [Release history](../CHANGELOG.md)

## Product Status

This snapshot covers theFactory **v3.1.1** (`cafc320e`) in the [backend](../pyproject.toml) and [Mission Control](../apps/mission-control/package.json), layering a five-phase security, data, reliability, UX, and observability hardening pass (`c5e91d53`–`81cea1d3`, migration `V021`) on top of the 7 additive `v3.1.0` Local-First Internal Coding Company pillars (migrations `V018`–`V020`) and the `v3.0.0` security/enterprise baseline (`321e6db5`). It describes what this checkout implements. Confirm the running image tag, installer build and effective configuration separately. A source version alone establishes neither a public release nor production qualification.

| Area | Implemented capability | Boundary to verify |
|---|---|---|
| Intake | PM Chat turns a request into a statement of work with acceptance criteria, a build tier and a cost estimate. Repository intake adds scope selection and review. | Planning may call a provider before code generation. Check provider settings, outbound data and spending limits before attaching customer material. |
| Execution | [Mission Flow v2](MISSION_FLOW_V2.md) drives the normal path from queued through verified and complete. The orchestrator can schedule independent slices in parallel under one specialist. | Use the [transition table](../services/orchestrator/orchestrator/mission_flow_v2/transitions.py) for the normal path. Consult the latest event and gate evidence for blocked, paused and recovery cases. |
| Role selection | The [registry](../services/orchestrator/orchestrator/agent_registry.py) defines 70 roles. Pods A through D cover 20 targets with 19 language specialists. JavaScript and TypeScript share one specialist. [Pod E](../services/orchestrator/orchestrator/expanded_roles.py) supports legacy discovery. | Pod E analyzes legacy code in read-only mode. Discovery does not establish a target compiler, runner or working port. The system selects a single target specialist for a build. |
| Existing software | [Workspaces](../services/orchestrator/orchestrator/workspace.py) isolate changes in Git. [Baseline verification](../services/orchestrator/orchestrator/baseline_verification.py) tracks checks that passed before changes. | An empty baseline, unexecuted check or unavailable dependency limits what preservation evidence can establish. Review the patch before applying it. |
| Validation | [Runtime QC](../services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py) runs tests, diagnoses failures and attempts bounded rollback-safe RQCA/polish repairs using real vendored `entrypoint_sweep.py` images, runtime `RoleContract` enforcement, and blocking `AGENT-60-VALIDATOR` checks. [Sandbox execution](../services/orchestrator/orchestrator/sandbox_exec.py) restricts generated code with default-deny seccomp. | Check verdict, execution environment, test scope and artifact revision. A passing oracle checks the supplied inputs. Paired source and target execution is a separate measurement. |
| Delivery | Review source files, evidence, available bundle and patch exports and the software bill of materials (SBOM). [Audit records](../services/orchestrator/orchestrator/migrations/V009_immutable_audit.sql) enforce immutability through `V009`/`V016`/`V017` triggers and `CHAIN_PRUNE_ANCHOR` checkpoints, and [`export_compliance_bundle.py`](../scripts/export_compliance_bundle.py) produces ECDSA-signed compliance bundles. | The [exporter](../services/orchestrator/orchestrator/deploy_exporter.py) can emit an unsigned SBOM if signing fails. Inspect and verify the signature when required. Release CI signs its own artifacts separately. |
| Knowledge | The [source catalog](knowledge/README.md) holds 500 playbooks across 33 draft packs. The [V015 migration](../services/orchestrator/orchestrator/migrations/V015_knowledge_packs.sql), [pack API](../services/orchestrator/orchestrator/routes/knowledge_packs.py) and [planning context](../services/orchestrator/orchestrator/knowledge_pack_planning.py) support governed publication and retrieval; `v3.1.0` adds Neo4j `CodeModule` DeepWiki ([`deepwiki_atlas.py`](../services/orchestrator/orchestrator/deepwiki_atlas.py)), Pod E business-rule extraction ([`pod_e_business_atlas.py`](../services/orchestrator/orchestrator/pod_e_business_atlas.py)), approval-gated `AGENTS.md` rule staging ([`repo_rules_ingestor.py`](../services/orchestrator/orchestrator/repo_rules_ingestor.py)), and postmortem House Playbooks ([`knowledge_postmortem.py`](../services/orchestrator/orchestrator/knowledge_postmortem.py)). | Verify active revisions, access scope, mirror jobs and mission snapshots. A source inventory does not indicate how many playbooks are approved, published or included in prompts. |
| Coding company (`v3.1.0`) | Direct local Git bare-hub binding & gated host branch push (`V018`), CEO Sprint Board with parallel `git worktree` squads & serialized merge queue (`V018`), contract-locked full-stack Epics & hardened `sandbox_runner_compose.py` (`V019`), CTO inline PR diff review/repair & sandbox-safe Live Preview picker/Playwright recorder (`V019`), `workspace.edit_hunks` + 20-language `tree-sitter` + `sandbox.diagnostics`, and opt-in CFO-capped Night Shift, Executive Decision Inbox, `company-lite` Compose overlay & Electron `RuntimeProvider` (`V020`). | Multi-mission squads, merge queues, epics, and Night Shift are opt-in via typed feature flags (`services/orchestrator/orchestrator/feature_flags.py`); out-of-box `v3.0.0` single-mission behavior is unchanged when disabled. |

### Deployment modes

The [base Compose file](../deploy/docker-compose.yaml) defines shared workers for Pods A through D. The [desktop launcher](../apps/mission-control/electron/factory-stack.ts) combines this file with the installer overlay. For a source checkout, `make up-condensed` uses the shared-worker configuration. The [Makefile](../Makefile) maps `make up` and `make up-full-dedicated` to an explicit list of services in the [dedicated overlay](../deploy/docker-compose.full-dedicated-agents.yaml).

Distinguish registered roles, running processes, activated roles and billable calls. The [heartbeat service](../services/orchestrator/orchestrator/heartbeat_service.py) can supply non-pod heartbeats. To establish who worked on a mission, correlate mission events, per-role actions and model usage. A heartbeat count cannot establish that 70 containers were running or that 70 model calls occurred.

## Current Proof Points

### Existing repositories

The [2026-12-21 live scorecard](evidence/brownfield_benchmark_2026-12-21.json) records **7/7 evaluator passes** across seven MIT fixtures. Six records have status `COMPLETE`. The PHP modernization record has status `VERIFIED`, runtime QC `PASS`, preservation `PRESERVED` and `honest_pass=true`. A release decision requiring seven delivered missions needs additional evidence. Offline corpus checks validate fixture integrity only.

### Language coverage

The December specialist experiment used a small integer-sum CLI. Across 49 mission records, including reruns, all 20 languages had at least one LLM-generated `COMPLETE` record with a passing contract oracle. The same records show two distinct kinds of runtime evidence.

| Runtime evidence on a successful oracle run | Languages |
|---|---|
| `PASS`, scope `tests` (11) | C#, Java, JavaScript, Julia, Kotlin, PHP, Python, R, Ruby, Scala, TypeScript |
| `DRY_RUN`, scope `started_only` (9) | C, C++, Go, Haskell, MATLAB, Mathematica, OCaml, Rust, Zig |

To reproduce the distinction, combine the [Tier 1 batch](evidence/tier1_specialist_validation_20261209.json), [Tier 2/3 batch](evidence/tier23_specialist_validation_20261210.json) and their matching `tier*_specialist_rerun*.json` files in [evidence](evidence/). Filter the same mission row by `generation_source=llm`, `state=COMPLETE`, `behavioural_basis=contract_oracle` and `behavioural_status=passed`. Group by language, `qc_verdict` and `qc_scope` and count distinct languages. The [TypeScript rerun](evidence/tier1_specialist_rerun6_20261209.json) and [Haskell rerun](evidence/tier23_specialist_rerun3_20261210.json) illustrate the difference. These results measure eventual success on one task. They do not measure first-attempt reliability or general language maturity. Use the [maturity matrix](LANGUAGE_MATURITY.md) for capability coverage.

### Local regression checks

The [December 21 sweep](BUG_SWEEP_2026-12-21.md) reported 313 frontend unit tests, 25 isolated Chrome journeys and 132 targeted Python tests passing after initial fixes. The **`v3.1.1`** baseline (`81cea1d3` / `cafc320e`) records:

- **Backend pytest & coverage:** **3,939 passed, 9 skipped, 0 failed** at **93.13% line / 81.76% branch / 90.48% mixed** (**8/8** package floors `>= 80%`, **115/115** CI module floors passing), with **14** AST mutation targets (`scripts/run_mutation_check.py`).
- **Mission Control & E2E:** **783** Vitest tests (**129** files, **91.49%** stmts / **80.57%** branch / **92.92%** funcs / **92.93%** lines), **53/53** Playwright E2E tests (including `e2e/v310-coding-company.spec.ts` WCAG 2.1 AA checks + keyboard/RTL/reduced-motion matrix), and Lighthouse CI `>= 95` desktop accessibility/best-practices.
- **Static analysis, security & alerts:** CI `mypy` clean across **341** source files (`0` errors), `ruff` clean (`C901 <= 10` on prod), Mission Control ESLint/TSC (`0` errors/warnings), `production_review_audit.py` **23/23**, and **0** open Dependabot alerts on `main` (commit `e571073b` patched `js-yaml@4.3.3`, `glob@15.0.20`, `minimatch@11.0.31`, and `tar@8.2.3`). A temporary narrow `--ignore-vuln CVE-2026-137940` remains in `.github/workflows/security.yml` for unused `pillow 13.0.0` `ImageMath` until `13.1.0` releases.
- **Live Knowledge Lake acceptance (`$0.00`):** `33/33` active packs (`500` playbooks) published and live; `12/12` `knowledge/ingestion-acceptance.json` queries passed (`10` at rank #1, `2` at rank #2), along with `KL-01` offline preview, `KL-02` draft isolation, `KL-11` >200-row legacy keyword fallback (`294` rows, rank #1 hit), and `KL-12` language-neutral Go query.

## Remaining Release Gaps

| Decision | Evidence still required |
|---|---|
| Can this build ship? | Resolve any remaining CI failures reported on `321e6db5` (`Sandbox Test-Runner Images`, `Verify OpenAPI contract and live fuzz invariants`, `Run Bandit SAST`, and `Release Trust`) under the [quality gates](TESTING_QUALITY_GATES.md), remove the temporary `pillow` CVE ignore once `13.1.0` publishes, and review [release promotion requirements](RELEASE_TRUST_PROMOTION_GATE.md). |
| Does the packaged desktop work for standard users? | Rebuild and install `theFactory-MissionControl-Setup-3.1.1.exe` per-user into `%LOCALAPPDATA%\Programs\theFactory Mission Control` (no UAC required), then verify `%APPDATA%` vault/TLS mounts, `FACTORY_IMAGE_TAG=v3.1.1`, startup, restart and readiness using the [desktop guide](ELECTRON_INSTALLER.md). |
| Is local knowledge available? | Live verification is complete (`33/33` active packs, `12/12` acceptance queries, `KL-01`/`KL-02`/`KL-11`/`KL-12`). Remaining follow-ups: confirm DISA release versions for `P24-10`/`P24-11` and optionally compare matched V2 vs V3 missions in an authorized test environment. |
| Can a specific project move safely? | Run baseline, preservation and paired comparisons appropriate to the source and target. Record uncovered paths, human approvals, recovery evidence and residual risks. |

## Shipped Defaults

These values come from the [base Compose configuration](../deploy/docker-compose.yaml). Explicit environment values, overlays and saved provider choices can change effective settings.

| Setting | Default | Interpretation |
|---|---|---|
| `MISSION_FLOW_V2_ENABLED` / `LANGGRAPH_ENABLED` | `true` / `false` | Mission Flow v2 is the normal path. |
| `RQCA_AGENT_ENABLED` / `RQCA_ENFORCEMENT_ENABLED` | `true` / `true` | Review the gate decision and what actually ran. |
| `MISSION_EQUIVALENCE_ENFORCEMENT_ENABLED` / `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED` | `false` / `false` | Do not assume every difference prevents delivery. |
| `PORT_TWO_PHASE_ENABLED` / `DEPABS_EXECUTION_ENABLED` | `true` / `false` | Port planning and dependency absorption have separate switches. |
| `MAX_PARALLEL_SLICE_WORKERS` | `3` | A ceiling for independent slices. Dependencies can serialize work. |
| `LLM_PROVIDER` / `GEMINI_MODEL` | `gemini` / `gemini-4-tiered` | Confirm the route on each provider call. |
| `AUTH_MODE` / `OPERATOR_SESSION_BYPASS` | `api_key` / `true` | Gateway authentication and the local console session are distinct. Disable the console bypass before configuring shared access. |
| `QDRANT_ENABLED`, `MILVUS_ENABLED`, `NEO4J_ENABLED`, `OBJECT_STORAGE_ENABLED` | `true` each | The base stack enables these alongside PostgreSQL and Redis. Check service readiness and actual data paths separately. |

## Recent Phase Summary

The [changelog](../CHANGELOG.md) tracks changes by release. The [current handoff](HANDOFF_CURRENT.md) and [work list](CURRENT_TODO.md) record ongoing engineering tasks. To inspect an earlier status snapshot, use `git log --follow -- docs/IMPLEMENTATION_STATUS.md` from the repository root.

## Source Of Truth

Use the [master index](MASTER_INDEX.md) to identify the controlled document for a subject. The [architecture decisions](ADR_DESIGN_RECONCILIATION_2026-08-01.md) govern design scope. Implementation details come from the referenced code and effective deployment settings. Measurements belong to their dated evidence and tested revision. If these disagree, document the discrepancy and verify the affected path before making a release claim.
