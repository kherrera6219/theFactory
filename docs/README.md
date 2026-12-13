# theFactory Docs

Document version: 2026.12.12  
Last updated: 2026-12-12  
Status: Canonical  
Audience: Operators, developers, maintainers, and auditors

This directory contains the active documentation for theFactory. Historical
roadmaps, superseded plans, extracted source material, and old phase notes live
under `docs/archive/` and should not be used as current implementation truth.

## Start Here

| Need | Read |
|---|---|
| **Step-by-Step GitHub Setup Suite (Start Here for New Installs)** | [setup/README.md](setup/README.md) — 8 sequential setup guides (`01` clone → `02` secrets/models → `03` TLS/sandbox → `04` launch/verify → `05` first mission → `06` Windows desktop → `07` CI gates & troubleshooting) |
| **Active initiative (start here if new)** | [UPGRADE_RECONCILIATION_PLAN_2026-08-01.md](UPGRADE_RECONCILIATION_PLAN_2026-08-01.md) — Phases 1–7, begin at its §0 "Cold start"; backed by [DESIGN_VS_BUILD_AUDIT_2026-08-01.md](DESIGN_VS_BUILD_AUDIT_2026-08-01.md) |
| Current state and open work | [CURRENT_TODO.md](CURRENT_TODO.md), [HANDOFF_CURRENT.md](HANDOFF_CURRENT.md), [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md), [WORK_QUEUE.md](WORK_QUEUE.md) |
| Current initiative | [PM_SOW_FACTORY_PLAN_2026-08-17.md](archive/plans/PM_SOW_FACTORY_PLAN_2026-08-17.md) — PM-led SOW factory; live PORT + fail-QC recorded 2026-08-17 |
| Product scope | [00_PRODUCT_OVERVIEW.md](00_PRODUCT_OVERVIEW.md), [WHAT_THEFACTORY_IS_AND_IS_NOT.md](WHAT_THEFACTORY_IS_AND_IS_NOT.md) |
| Architecture | [ARCHITECTURE.md](ARCHITECTURE.md), [ARCHITECTURE_DATA_FLOWS.md](ARCHITECTURE_DATA_FLOWS.md), [ARCHITECTURE_DIAGRAMS.md](ARCHITECTURE_DIAGRAMS.md) |
| API integration | [api/README.md](api/README.md), [API_INTEGRATION_GUIDE.md](API_INTEGRATION_GUIDE.md) |
| Local operation | [user/GETTING_STARTED.md](user/GETTING_STARTED.md), [user/OPERATOR_GUIDE.md](user/OPERATOR_GUIDE.md), [OPERATIONS_RUNBOOK.md](OPERATIONS_RUNBOOK.md) |
| Development workflow | [DEVELOPER_ONBOARDING_GUIDE.md](DEVELOPER_ONBOARDING_GUIDE.md), [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md), [TESTING_QUALITY_GATES.md](TESTING_QUALITY_GATES.md) |
| Complete map | [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md) |

## Current Application Snapshot

theFactory is an active local-first AI software factory application, not a
production-ready release. The current runtime includes Mission Control,
api-gateway, orchestrator, protocol-bus MCP, pod workers, audit worker,
dedicated agent runtime containers, `sandbox-runner`, PostgreSQL, Redis, Qdrant, Milvus, Neo4j,
SeaweedFS (`object-store`), and an observability stack.

Current validated proof points:

- PM-led SOW factory (P0–P4) is on `main`. Chat is the front door for new
  work and import; Accept SOW is the bid; CostPanel shows quoted vs actual
  vs cap; `sandbox-runner` owns `docker.sock`.
- Live PORT-through-SOW: `mission-dc0c8c4e` `COMPLETE`, official type
  `PORT`, files `go.mod` + `main.go`.
- Live failing-QC-blocks-COMPLETE: `mission-8db1af71` stayed `VERIFIED`
  with `MISSION_RUNTIME_QC_BLOCKED`. Evidence:
  [end_state_live_proof_20260817.json](evidence/end_state_live_proof_20260817.json).
- Live BUILD_NEW: Go S1-01 `mission-f8a5accf`, chat-driven PyQt6
  `mission-e42fd7e2`, stdlib Snake `mission-911a6b3f`.
- Every routed language (including C# via .NET 10) executes in the hardened sandbox with vendored offline test-runner images (`deploy/sandbox-images`), and BUILD_NEW missions run implementation-blind contract-oracle behavioural equivalence (`contract_oracle.py`).
- Windows NSIS desktop installer (`theFactory-MissionControl-Setup-0.1.0.exe`) is built, installed, and validated end to end ([ELECTRON_INSTALLER.md](ELECTRON_INSTALLER.md) and [setup/06-windows-desktop-build-and-install.md](setup/06-windows-desktop-build-and-install.md)), with per-launch `MISSION_CONTROL_DESKTOP_TOKEN` (`X-Desktop-Auth`), `ShellFooter`, live intra-phase mission progress indicators, and NSIS `route-cache` uninstall cleanup (`#756`).
- Autonomous QC research, multi-turn surgical repair & PM Chat escalation (`mission-8b072857` Lunar Tactics repaired to `COMPLETE`, preservation-blocked `mission-46132fb2` routed to `/chat?resolveBlockedMissionId=<id>`) plus Gemini 4 role-tiered agent routing (`gemini-4-tiered`: `4 Carbon` / `26 Neon` / `11 Hydrogen`) shipped `2026-12-12`.
- All 7 brownfield modernization phases are shipped (Git-backed `MissionWorkspace`, role-scoped `AgentHarness`, offline `dependency-provisioner`, AST `workspace_indexer.py` + `LANGUAGE_MATURITY.md`, baseline `PRESERVED`/`REGRESSED` gates + PORT dual-run equivalence, and topological `sliced_execution.py` + `MIGRATION_NOTES.md` + opt-in vaulted GitHub PR exporter).
- All 14 Mission Control npm Dependabot alerts are remediated (`0` open alerts across `main`, `#757`–`#758`), and **20/20 supported specialist languages** passed end-to-end live validation (`COMPLETE` + `contract_oracle` behavioural equivalence `passed`): `11/11` Tier 1 (`python`, `javascript`, `typescript`, `ruby`, `php`, `rust`, `go`, `java`, `csharp`, `kotlin`, `scala`; [tier1_specialist_rerun6_20261209.json](evidence/tier1_specialist_rerun6_20261209.json)) plus `9/9` Tier 2/3 (`r`, `julia`, `matlab`, `cpp`, `zig`, `mathematica`, `ocaml`, `c`, `haskell`; [tier23_specialist_validation_20261210.json](evidence/tier23_specialist_validation_20261210.json) through [tier23_specialist_rerun3_20261210.json](evidence/tier23_specialist_rerun3_20261210.json)).
- Remaining validation queue: ≥20-mission behavioural equivalence measurement (WQ13) and first `v*` public release.
- Coverage gates: line ≥80%, branch ≥70%, mixed ≥80%. Every critical
  file is floored at **at least 80%** (`rqca_agent`, `sow_estimator`,
  `file_tree`, `port_coordinator`, `contract_oracle`, `equivalence_execution`, `storage_projects`, sandbox/SOW). Latest CI sweep (2026-10-26): line
  86.68%, branch 74.50%, mixed 83.77% across 2,225 tests. A mixed score above 80% cannot
  hide a line score below 80%.
- Production audit (`production_review_audit.py`, 23/23) and documentation validation (`validate_documentation.py`, 0 errors) run in CI.

Tracked remaining gaps:

- Behavioural equivalence measurement across ≥20 missions before raising `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED` (WQ13).
- First public `v*` release tag + public GHCR container images + optional Windows code signing.
- Public hosting, customer isolation, and a multi-tenant production auth story.

## Maintenance Rules

- Keep current operational truth in this directory.
- Move superseded plans and historical audits to `docs/archive/`.
- Keep generated or run-specific evidence under `docs/evidence/`.
- Do not duplicate current-state summaries across many files; prefer this page,
  [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md), and
  [CURRENT_TODO.md](CURRENT_TODO.md).
