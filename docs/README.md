# theFactory Docs

Document version: 2026.12.20
Last updated: 2026-12-20
Status: Canonical  
Audience: Operators, developers, maintainers, and auditors

This directory contains the active documentation for theFactory. Historical
roadmaps, superseded plans, extracted source material, and old phase notes live
under `docs/archive/` and should not be used as current implementation truth.

## Start Here

| Need | Read |
|---|---|
| **Start with your task** | [Engineering handbook](HANDBOOK.md) — installation, operator workflows, configuration, development, security and evaluation |
| **Step-by-Step GitHub Setup Suite (Start Here for New Installs)** | [setup/README.md](setup/README.md) — 7 numbered guides (`01` clone → `02` secrets/models → `03` TLS/sandbox → `04` launch/verify → `05` first mission → `06` Windows desktop → `07` CI gates & troubleshooting) |
| **Engineering reconciliation record** | [UPGRADE_RECONCILIATION_PLAN_2026-08-01.md](UPGRADE_RECONCILIATION_PLAN_2026-08-01.md) — Phases 1–7, begin at its §0 "Cold start"; backed by [DESIGN_VS_BUILD_AUDIT_2026-08-01.md](DESIGN_VS_BUILD_AUDIT_2026-08-01.md) |
| Current state and open work | [CURRENT_TODO.md](CURRENT_TODO.md), [HANDOFF_CURRENT.md](HANDOFF_CURRENT.md), [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md), [WORK_QUEUE.md](WORK_QUEUE.md) |
| Archived initiative | [PM_SOW_FACTORY_PLAN_2026-08-17.md](archive/plans/PM_SOW_FACTORY_PLAN_2026-08-17.md) — PM-led SOW factory; live PORT + fail-QC recorded 2026-08-17 |
| Product scope | [00_PRODUCT_OVERVIEW.md](00_PRODUCT_OVERVIEW.md), [WHAT_THEFACTORY_IS_AND_IS_NOT.md](WHAT_THEFACTORY_IS_AND_IS_NOT.md) |
| Architecture | [ARCHITECTURE.md](ARCHITECTURE.md), [ARCHITECTURE_DATA_FLOWS.md](ARCHITECTURE_DATA_FLOWS.md), [ARCHITECTURE_DIAGRAMS.md](ARCHITECTURE_DIAGRAMS.md) |
| API integration | [api/README.md](api/README.md), [API_INTEGRATION_GUIDE.md](API_INTEGRATION_GUIDE.md) |
| Local operation | [user/GETTING_STARTED.md](user/GETTING_STARTED.md), [user/OPERATOR_GUIDE.md](user/OPERATOR_GUIDE.md), [OPERATIONS_RUNBOOK.md](OPERATIONS_RUNBOOK.md) |
| Development workflow | [DEVELOPER_ONBOARDING_GUIDE.md](DEVELOPER_ONBOARDING_GUIDE.md), [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md), [TESTING_QUALITY_GATES.md](TESTING_QUALITY_GATES.md) |
| Complete map | [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md) |

## Product and evidence

The Windows desktop shell and web console use a service stack. [System architecture](engineering-drafts/SYSTEM.md) traces one mission. [Security architecture](engineering-drafts/SECURITY_ARCHITECTURE.md) explains the Docker socket proxy, sandbox runner and operator settings.

| Question | Evidence |
|---|---|
| Which roles run? | [Role directory](engineering-drafts/ROLES.md) and [routing guide](engineering-drafts/ROUTING.md) |
| Which languages have recorded tests? | [Language maturity](LANGUAGE_MATURITY.md), [December Tier 1](evidence/tier1_specialist_rerun6_20261209.json) and [December Tier 2/3](evidence/tier23_specialist_rerun3_20261210.json) |
| How are blocked attempts counted? | [Benchmark guide](engineering-drafts/BENCHMARKS.md) and [historical blocked delivery](evidence/end_state_live_proof_20260817.json) |
| What still needs verification? | [Release review](engineering-drafts/REVIEW.md) and [independent acceptance worksheet](engineering-drafts/QUALIFICATION.md) |

Treat historical runs as evidence for their tested versions. Clean installation, restoration, network isolation and commercial release readiness require candidate-specific results.

## Maintenance Rules

- Keep current operational truth in this directory.
- Move superseded plans and historical audits to `docs/archive/`.
- Keep generated or run-specific evidence under `docs/evidence/`.
- Do not duplicate current-state summaries across many files; prefer this page,
  [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md), and
  [CURRENT_TODO.md](CURRENT_TODO.md).
