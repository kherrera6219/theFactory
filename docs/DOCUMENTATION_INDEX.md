# theFactory Documentation Index

Document version: 2026.12.20
Last updated: 2026-12-20
Status: Canonical
Audience: All contributors

**Version:** 2026.12.20
**Maintained by:** Documentation Guild
**Last reviewed:** 2026-12-20

This index maps the active theFactory documentation set. Historical source
material, superseded phase plans, run-specific evidence, and archived review
artifacts are intentionally kept under `docs/archive/` or `docs/evidence/` and
are not listed as current implementation truth unless called out explicitly.

---

## How to Use This Index

Start in the [engineering handbook](HANDBOOK.md) for the 16 subject areas. Use the [variable index](engineering-drafts/ENVIRONMENT.md) for configuration names or [troubleshooting](engineering-drafts/TROUBLESHOOTING.md) for a blocked workflow.

- **New Setup / Fresh GitHub Clone** start with [Step-by-Step Setup Suite](setup/README.md) (`docs/setup/01` through `07`)
- **Operators** start with [Product Overview](#product--system-overview) and [Deployment & DR](#deployment--operations)
- **Developers** start with [Developer Onboarding](#developer-documentation) then branch to the subsystem they are working on
- **Architects** start with [Architecture](#architecture) and the ADR log
- **Security / Compliance** start with [Security & Compliance](#security--compliance)

---

## Step-by-Step Setup Suite (`docs/setup/`)

| File | Description | Audience |
|---|---|---|
| [setup/README.md](setup/README.md) | Deployment track selector (`Condensed`, `Windows Desktop`, `Full-Dedicated`, `Local inference`) and ordered checklist | All |
| [setup/01-prerequisites-and-clone.md](setup/01-prerequisites-and-clone.md) | Hardware/tooling prerequisites, cloning from GitHub, `.venv` & `npm ci` setup | Operators, Developers |
| [setup/02-environment-and-secrets.md](setup/02-environment-and-secrets.md) | `.env` creation, 64-hex cryptographic secret families, Gemini 4 Tiered / OpenAI / Anthropic / Ollama configuration | Operators, DevOps |
| [setup/03-tls-certificates-and-sandbox-images.md](setup/03-tls-certificates-and-sandbox-images.md) | Mutual-TLS certificates (`deploy/.local/`) and building the 12 sandbox images | DevOps, Security |
| [setup/04-launch-and-verify-stack.md](setup/04-launch-and-verify-stack.md) | Launching Condensed vs Full-Dedicated stacks, `/readyz` & role distribution checks, safe teardown | Operators, DevOps |
| [setup/05-first-mission-and-operator-workflows.md](setup/05-first-mission-and-operator-workflows.md) | Mission Control Vault/Settings, greenfield SOW, `/repo` brownfield import, QC blocker & spend-cap workflows | Operators, QA |
| [setup/06-windows-desktop-build-and-install.md](setup/06-windows-desktop-build-and-install.md) | Building & installing `theFactory-MissionControl-Setup-2.4.0.exe`, `%APPDATA%` layout, clean upgrades | Windows Operators |
| [setup/07-verification-gates-and-troubleshooting.md](setup/07-verification-gates-and-troubleshooting.md) | Full CI quality gates (`ruff`, `pytest`, `validate_documentation.py`, Vitest, Playwright) and troubleshooting matrix | Developers, QA |

---

## Product & System Overview

| File | Description | Audience |
|---|---|---|
| [README.md](README.md) | Docs landing page and current navigation guide for the GitHub `docs/` folder | All |
| [00_PRODUCT_OVERVIEW.md](00_PRODUCT_OVERVIEW.md) | Top-level product description, value proposition, and v1.2.0 feature set | All |
| [WHAT_THEFACTORY_IS_AND_IS_NOT.md](WHAT_THEFACTORY_IS_AND_IS_NOT.md) | Canonical positioning statement for current scope, non-goals, and evaluation boundaries | All |
| [BLUEPRINT_MAP.md](BLUEPRINT_MAP.md) | Full system blueprint — the single authoritative map of all services, agents, and data flows | All |
| [UPGRADE_RECONCILIATION_PLAN_2026-08-01.md](UPGRADE_RECONCILIATION_PLAN_2026-08-01.md) | **Active initiative.** Ordered execution plan, Phases 1–7: design reconciliation, LogicNode v2, real Refined-IR, behavioural equivalence, EDCP, consolidation. Start at its §0 "Cold start" | Maintainers, AI coding agents |
| [DESIGN_VS_BUILD_AUDIT_2026-08-01.md](DESIGN_VS_BUILD_AUDIT_2026-08-01.md) | Read-only audit behind that plan — 143 design documents vs live source, with file/line evidence for every divergence | Maintainers, Architects, AI coding agents |
| [ADR_DESIGN_RECONCILIATION_2026-08-01.md](ADR_DESIGN_RECONCILIATION_2026-08-01.md) | **Governing verdict document.** Implemented / Superseded / Deferred for every design area. Outranks the numbered design corpus | All |
| [DESIGN_TRACEABILITY.md](DESIGN_TRACEABILITY.md) | Per-design-document (01–64) status → implementing module → evidence | Maintainers, Architects, Auditors |
| [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) | Current implementation status, test coverage, and known gaps (refreshed 2026-12-10) | All |
| [CURRENT_TODO.md](CURRENT_TODO.md) | Active TODO list (refreshed 2026-12-10) | Maintainers, Operators |
| [HANDOFF_CURRENT.md](HANDOFF_CURRENT.md) | Current handoff (refreshed 2026-12-10) | Maintainers, AI coding agents |
| [reviews/theFactory_Deep_Code_Review_2026-08-18.md](reviews/theFactory_Deep_Code_Review_2026-08-18.md) | Pass-2 deep review at `c1b044f`. N1–N4 actioned in `af88a79`. Electron deferred. | Maintainers, AI coding agents |
| [WORK_QUEUE.md](WORK_QUEUE.md) | Single ordered execution queue — what is actually next | Maintainers, AI coding agents |
| [LANGUAGE_MATURITY.md](LANGUAGE_MATURITY.md) | **Generated** per-language maturity matrix (extraction, test runner, dependency cache, equivalence). Regenerate with `scripts/generate_language_maturity.py`, which also writes the Mission Control badge source `apps/mission-control/app/lib/language-maturity.generated.json` | All |
| [MISSION_TAXONOMY.md](MISSION_TAXONOMY.md) | Canonical mission types and how to extend the mission surface | Operators, Maintainers, AI coding agents |
| [TEN_OUT_OF_TEN_ENTERPRISE_PLAN.md](TEN_OUT_OF_TEN_ENTERPRISE_PLAN.md) | 2026-10-27 prompt-by-prompt enterprise upgrade plan; some referenced paths were proposals and do not exist | Maintainers, AI coding agents |
| [REPO_ZIP_IMPORT_MIGRATION_PLAN.md](REPO_ZIP_IMPORT_MIGRATION_PLAN.md) | ZIP-first `/repo` import and review migration (complete for the current route) | Operators, Developers |
| [PM_SOW_FACTORY_PLAN_2026-08-17.md](archive/plans/PM_SOW_FACTORY_PLAN_2026-08-17.md) | **Archived initiative** (moved to `archive/plans/`). PM-led SOW factory. P0–P4 on `main`. Live PORT-through-SOW and failing-QC-blocks-COMPLETE recorded 2026-08-17 | Maintainers, AI coding agents |
| [PROTOCOL_BUS_PROGRAM_ROADMAP.md](PROTOCOL_BUS_PROGRAM_ROADMAP.md) | Umbrella roadmap for the 4-stage bus program (PBLA → EDCP → Agent Runtime Split → Semantic Bus). Stage 1 (PBLA) is code-complete and live-validated; its implementation plan is archived at `archive/2026-07-03/PROTOCOL_BUS_LANE_ACTIVATION_PLAN.md` | Maintainers, AI coding agents |
| [PROTOCOL_ENVELOPES.md](PROTOCOL_ENVELOPES.md) | Canonical protocol envelope shapes for bus producers and consumers | Maintainers, AI coding agents |
| [EDCP_PHASE_PLAN.md](EDCP_PHASE_PLAN.md) | Stage 2 (EDCP) — event-driven control plane: consumers + control-flow inversion seam by seam | Maintainers, AI coding agents |
| [AGENT_RUNTIME_SPLIT_PLAN.md](AGENT_RUNTIME_SPLIT_PLAN.md) | Stage 3 (stub) — split agents into independent bus-participant processes | Maintainers, AI coding agents |
| [SEMANTIC_BUS_PLAN.md](SEMANTIC_BUS_PLAN.md) | Stage 4 (stub) — semantic/embedding-based routing on the bus | Maintainers, AI coding agents |

---

## Architecture

| File | Description | Audience |
|---|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Full system architecture — services, data stores, agent topology, and deployment model | Architects, Developers |
| [ARCHITECTURE_DIAGRAMS.md](ARCHITECTURE_DIAGRAMS.md) | Mermaid/PlantUML architecture diagrams for all major subsystems | Architects |
| [ARCHITECTURE_DATA_FLOWS.md](ARCHITECTURE_DATA_FLOWS.md) | Detailed data flow diagrams for mission intake, processing, and completion | Architects, Developers |
| [diagrams/README.md](diagrams/README.md) | Diagram directory guide and maintenance expectations | Architects, Developers |
| [DIAGRAM_STANDARDS.md](DIAGRAM_STANDARDS.md) | Standards for creating and maintaining architecture diagrams | Developers |
| [APPLICATION_INTELLIGENCE_MAP.md](APPLICATION_INTELLIGENCE_MAP.md) | AIM generator — how the system produces a structured map of application intelligence from a mission | Architects, Developers |
| [MISSION_FLOW_V2.md](MISSION_FLOW_V2.md) | `mission_flow_v2/` package — the 11-phase state machine engine: all phase modules, MissionFlowContext, transition guards, recovery, and LangGraph vs v2 selection | Developers, Architects |

---

## Architecture Decision Records (ADRs)

| File | Decision | Date |
|---|---|---|
| [ADR_DESIGN_RECONCILIATION_2026-08-01.md](ADR_DESIGN_RECONCILIATION_2026-08-01.md) | Design corpus reconciled against the build; binary synthesis retired (D2), pragmatic-middle semantic engine (D1), EDCP committed (D3) | 2026-08-01 |
| [ADR_35_AGENT_RUNTIME_TOPOLOGY_2026-03-04.md](ADR_35_AGENT_RUNTIME_TOPOLOGY_2026-03-04.md) | Agent runtime topology — 41-agent, 4-pod, 4-tier structure | 2026-03-04 |
| [ADR_MISSION_FLOW_V2_STATUS_2026-03-08.md](ADR_MISSION_FLOW_V2_STATUS_2026-03-08.md) | Mission Flow v2 promoted to default; v1 retained as fallback | 2026-03-08 |
| [ADR_V2_MISSION_FLOW_ADOPTION_DESIGN_2026-03-08.md](ADR_V2_MISSION_FLOW_ADOPTION_DESIGN_2026-03-08.md) | Mission Flow v2 design and adoption plan | 2026-03-08 |
| [ADR_SECURITY_MODEL_API_KEY_VS_OIDC_2026-03-04.md](ADR_SECURITY_MODEL_API_KEY_VS_OIDC_2026-03-04.md) | API key auth chosen over OIDC for v1.2.0; OIDC deferred | 2026-03-04 |
| [ADR_STRATEGIC_DEFERRED_SCOPE_DECISIONS_2026-03-08.md](ADR_STRATEGIC_DEFERRED_SCOPE_DECISIONS_2026-03-08.md) | Catalogue of intentionally deferred scope items and rationale | 2026-03-08 |

---

## Developer Documentation

| File | Description | Audience |
|---|---|---|
| [DEVELOPER_ONBOARDING_GUIDE.md](DEVELOPER_ONBOARDING_GUIDE.md) | Complete new-developer onboarding — environment setup, first run, test suite, contribution workflow | Developers |
| [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) | Day-to-day developer reference — common commands, service ports, env vars | Developers |
| [REPOSITORY_BUILD_MAP_2026-06-13.md](REPOSITORY_BUILD_MAP_2026-06-13.md) | Generated repository file and folder map required by documentation validation | Developers, Maintainers |
| [codex/DEFINITION_OF_DONE.md](codex/DEFINITION_OF_DONE.md) | Codex-oriented definition of done for repository work | Developers, Maintainers |
| [codex/REVIEW_CHECKLIST.md](codex/REVIEW_CHECKLIST.md) | Codex-oriented review checklist for implementation changes | Developers, Maintainers |
| [TESTING_QUALITY_GATES.md](TESTING_QUALITY_GATES.md) | Current test commands, quality gates, coverage policy, and release-check expectations | Developers, Maintainers |
| [API_INTEGRATION_GUIDE.md](API_INTEGRATION_GUIDE.md) | Full API reference for all Gateway and Orchestrator endpoints | Developers, Integrators |
| [api/README.md](api/README.md) | OpenAPI artifact index and generation notes | Developers, Integrators |
| [ERROR_CODES.md](ERROR_CODES.md) | Complete error code catalogue with causes and remediation steps | Developers, Operators |
| [ORCHESTRATOR_MAIN.md](ORCHESTRATOR_MAIN.md) | `main.py` reference — app.state keys, lifespan startup/shutdown sequence, all 6 background tasks, auth deps, direct endpoints, middleware, error handling, agent heuristics, and route module inventory | Developers |
| [RUNTIME_AND_AGENT_BASE.md](RUNTIME_AND_AGENT_BASE.md) | `runtime.py` execution engine (intake loop, lifecycle tasks, state events, self-heal) and `agent_base.py` class hierarchy (BaseAgent, 6 categories, 19 specialist classes, make_agent() factory) | Developers |
| [DEMO_MISSION_SETUP.md](DEMO_MISSION_SETUP.md) | Step-by-step guide to setting up and running a demo mission | Developers, Operators |

---

## Configuration and Observability

| File | Description | Audience |
|---|---|---|
| [SETTINGS_REFERENCE.md](SETTINGS_REFERENCE.md) | `settings.py` — complete reference for every `Settings` field, env var, default, and computed property; includes production hardening checklist | Developers, Operators |
| [TRACING.md](TRACING.md) | `tracing.py` — OpenTelemetry distributed tracing: `configure_tracing()`, `@trace_operation` decorator, sampling strategy, Jaeger setup, and log correlation | Developers, Operators |
| [OBSERVABILITY_STACK.md](OBSERVABILITY_STACK.md) | Full observability stack — Prometheus metrics, Grafana dashboards, alert rules, and log aggregation | Operators, Developers |
| [METRICS_SOURCE_MODULES.md](METRICS_SOURCE_MODULES.md) | `data_plane_metrics.py` and `orchestrator_metrics.py` — all Prometheus counter/histogram/gauge definitions, label cardinality rules, Grafana dashboard mapping, and the metrics-to-alerting contract | Developers, Operators |

---

## Domain Models and Schema

| File | Description | Audience |
|---|---|---|
| [MODELS_AND_DOMAIN_SCHEMA.md](MODELS_AND_DOMAIN_SCHEMA.md) | `models.py` — all enums (MissionType, DepthMode, OutputMode, DataClassification), MissionState machine, VALID_TRANSITIONS map, EventType literals, and all Pydantic models (MissionRecord, MissionEvent, MissionCreate, MissionClarifyRequest, etc.) | Developers, Architects |
| [LOGICNODE_SCHEMA.md](LOGICNODE_SCHEMA.md) | `logicnode_schema.py` — LogicNode dataclass, field glossary, confidence scoring bands, tag taxonomy (10 categories), language keys (20), pattern ID format, pod routing rules, storage contract, and evolution policy | Developers, Architects |

---

## Storage Layer

| File | Description | Audience |
|---|---|---|
| [STORAGE_LAYER.md](STORAGE_LAYER.md) | Complete storage layer reference — `storage_core.py` (connection pool, migration entry, helpers), `storage.py` façade, and all 6 domain modules: missions, pods, logicnodes, artifacts, agents, projects | Developers |
| [PROJECT_CONTINUITY_BUS.md](PROJECT_CONTINUITY_BUS.md) | Project continuity bus (`V010` migration, `storage_projects.py`, `project_bus.py`) — durable project handoff and work ledger across missions | Developers, Architects |
| [OBJECT_STORE_MIGRATION.md](OBJECT_STORE_MIGRATION.md) | Migration from archived MinIO to SeaweedFS (`object-store`) with S3 Object Lock legal-hold parity | Operators, Developers |
| [SCHEMA_REGISTRY_AND_VERSIONING.md](SCHEMA_REGISTRY_AND_VERSIONING.md) | Schema registry and DB versioning strategy — charter field embedding, migration governance, and backward-compatibility rules | Developers, Architects |

---

## API Routes

| File | Description | Audience |
|---|---|---|
| [ROUTES_REFERENCE.md](ROUTES_REFERENCE.md) | All three route modules — `missions.py` (mission CRUD and lifecycle), `operations.py` (dashboard and ops endpoints), `internal.py` (worker callback endpoints for LogicNodes, heartbeats, artifacts, audit) | Developers, Integrators |
| [API_INTEGRATION_GUIDE.md](API_INTEGRATION_GUIDE.md) | Full request/response examples for all public API endpoints | Developers, Integrators |

---

## LLM Integration and Prompt Engineering

| File | Description | Audience |
|---|---|---|
| [LLM_DELEGATION.md](LLM_DELEGATION.md) | `llm_delegation/` package — provider routing, retry/fallback, cost guard, offline mode, and adding new providers | Developers, Architects |
| [MODEL_PROMOTION_GOVERNANCE.md](MODEL_PROMOTION_GOVERNANCE.md) | Release-promotion rules for approved default and selectable model routes | Maintainers, AI operators |
| [PROMPT_REGISTRY_AND_ASSETS.md](PROMPT_REGISTRY_AND_ASSETS.md) | `prompt_registry.py` and `prompt_assets/` — versioned prompt vault, asset naming, SHA-256 fingerprinting, and audit traceability | Developers |
| [LLM_SAFETY_AND_DOCUMENT_PARSER.md](LLM_SAFETY_AND_DOCUMENT_PARSER.md) | LLM safety filters and document parser — input/output sanitization and safe parsing for mission payloads | Developers, Security |
| [AGENT_LLM_PROVIDER_MODEL_MATRIX_2026-03-02.md](AGENT_LLM_PROVIDER_MODEL_MATRIX_2026-03-02.md) | Current per-agent role-tiered Gemini 4 defaults (`4 Carbon / 26 Neon / 11 Hydrogen`) and the 6-route Mission Control catalog | Architects, Developers |
| [theFactory_Audit_2026-12-12.md](theFactory_Audit_2026-12-12.md) | Application audit & code review (`16` triage findings) | Maintainers, Auditors |
| [IMPLEMENTATION_PLAN_2026-12-12.md](IMPLEMENTATION_PLAN_2026-12-12.md) | Proposed Phases 0–8 remediation implementation plan | Maintainers, Developers |
| [FUTURE_FEATURES_2026-12-12.md](FUTURE_FEATURES_2026-12-12.md) | Proposed future roadmap (`F01`–`F20`) | Product, Architects |
| [AGENT_PERSONA_STANDARDS_EVIDENCE_2026-03-02.md](AGENT_PERSONA_STANDARDS_EVIDENCE_2026-03-02.md) | Evidence that all 41 agent personas meet the persona standards defined in `agent_personas.py` | Architects |

---

## Agent System

| File | Description | Audience |
|---|---|---|
| [AGENT_SCALING_AND_HEARTBEAT.md](AGENT_SCALING_AND_HEARTBEAT.md) | Agent scaling strategy and heartbeat service — how agents are scaled and health-monitored | Operators, Developers |
| [AGENT_SERVICE_KEY_ISOLATION.md](AGENT_SERVICE_KEY_ISOLATION.md) | Service key isolation — per-agent credential isolation model and enforcement | Security, Developers |
| [KNOWLEDGE_LAKE_AND_EMBEDDINGS.md](KNOWLEDGE_LAKE_AND_EMBEDDINGS.md) | Knowledge Lake — PostgreSQL-first documentation store with optional Qdrant semantic mirror; three embedding providers (Gemini/OpenAI/deterministic), semantic search gate, and `task_type` contract | Developers, Architects |
| [DEPENDENCY_ABSORPTION_DOCTRINE.md](DEPENDENCY_ABSORPTION_DOCTRINE.md) | Dependency Absorption — the doctrine of eliminating unnecessary dependencies and the DEPABS agent implementation | Developers, Architects |

---

## Security & Compliance

| File | Description | Audience |
|---|---|---|
| [SECURITY_COMPLIANCE_MODULE.md](SECURITY_COMPLIANCE_MODULE.md) | `security_compliance.py` — runtime enforcement of data classification tiers, sensitive pattern detection, and `local_only` agent enforcement for Tier 3 missions | Security, Developers |
| [DATA_CLASSIFICATION_POLICY.md](DATA_CLASSIFICATION_POLICY.md) | Data classification tiers and handling requirements for all data types in theFactory | Security, Compliance |
| [COMPLIANCE_EVIDENCE_MAPPING.md](COMPLIANCE_EVIDENCE_MAPPING.md) | Maps compliance controls (SOC2, ISO 27001) to evidence artifacts in the system | Compliance, Security |
| [SENSITIVE_CODE_HANDLING_POLICY.md](SENSITIVE_CODE_HANDLING_POLICY.md) | Sensitive code handling policy — detection rules, escalation thresholds, and operator override procedures | Security, Developers |
| [LICENSE_STRATEGY.md](LICENSE_STRATEGY.md) | Source-available PolyForm Noncommercial licensing, commercial paths, earlier license grants, and dependency license compliance | Legal, Developers |
| [ACCESSIBILITY_STATEMENT.md](ACCESSIBILITY_STATEMENT.md) | Accessibility statement for the Mission Control UI | Product, Legal |
| [../SECURITY.md](../SECURITY.md) | Security policy and controls, including the Mission Control DNS-rebinding / CSRF guard (`apps/mission-control/proxy.ts`, 2026-11-23) | All |
| [SECURITY_ALERT_REMEDIATION.md](SECURITY_ALERT_REMEDIATION.md) | CodeQL, Trivy, `pip-audit`, and `npm audit` remediation record (through 2026-10-26) | Security, Maintainers |

---

## Supporting Modules

| File | Description | Audience |
|---|---|---|
| [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) | Reference for all smaller orchestrator modules: `migrations.py`, `auth.py`, `review_policy.py`, `protocol.py`, `project_identity.py`, `hw_agent.py`, `testdata_agent.py`, `system_maintenance.py`, `agent_integrations.py`, `port_coordinator.py`, `equivalence_verifier.py`, `is_agent.py` | Developers |

---

## Deployment & Operations

| File | Description | Audience |
|---|---|---|
| [DEPLOYMENT_DR_PLAYBOOK.md](DEPLOYMENT_DR_PLAYBOOK.md) | Deployment and Disaster Recovery playbook — full runbooks for deploy, rollback, and DR scenarios | Operators |
| [COMPOSE_ENVIRONMENT_PROFILES.md](COMPOSE_ENVIRONMENT_PROFILES.md) | Docker Compose environment profiles — which profile to use for local dev, staging, and production | Developers, Operators |
| [OPERATIONS_RUNBOOK.md](OPERATIONS_RUNBOOK.md) | Day-to-day operations runbook — incident response, alert triage, and escalation procedures | Operators |
| [RELEASE_TRUST_PROMOTION_GATE.md](RELEASE_TRUST_PROMOTION_GATE.md) | Release trust gate, attestation expectations, and promotion evidence requirements | Maintainers, Operators |
| [RUNTIME_QC_AND_TEST_ENVIRONMENTS.md](RUNTIME_QC_AND_TEST_ENVIRONMENTS.md) | Runtime QC system and test environment management | Developers, Operators |
| [ELECTRON_INSTALLER.md](ELECTRON_INSTALLER.md) | Windows desktop app and NSIS installer (`theFactory-MissionControl-Setup-2.4.0.exe`) architecture, build, and release guide | Operators, Maintainers |
| [runbooks/dr_validation_runbook.md](runbooks/dr_validation_runbook.md) | Disaster-recovery validation procedure | Operators |
| [runbooks/protocol_bus_incident_runbook.md](runbooks/protocol_bus_incident_runbook.md) | Protocol Bus incident triage and recovery procedure | Operators |
| [runbooks/dedicated_agent_canary_runbook.md](runbooks/dedicated_agent_canary_runbook.md) | Dedicated-agent canary validation procedure | Operators |
| [runbooks/optional_data_plane_incident_runbook.md](runbooks/optional_data_plane_incident_runbook.md) | Optional data-plane incident triage procedure | Operators |
| [runbooks/qualification_matrix_runbook.md](runbooks/qualification_matrix_runbook.md) | Qualification matrix execution and evidence procedure | Operators, Maintainers |

---

## User and Legal Documentation

| File | Description | Audience |
|---|---|---|
| [user/GETTING_STARTED.md](user/GETTING_STARTED.md) | First-run operator guide for local Mission Control usage | Operators |
| [user/OPERATOR_GUIDE.md](user/OPERATOR_GUIDE.md) | Mission Control operator workflows and runtime operations | Operators |
| [PRIVACY_POLICY.md](PRIVACY_POLICY.md) | Product privacy policy | Legal, Operators |
| [TERMS_OF_SERVICE.md](TERMS_OF_SERVICE.md) | Product terms of service | Legal, Operators |

---

## Standards & Supporting References

| File | Description | Audience |
|---|---|---|
| [DOCUMENTATION_STANDARDS.md](DOCUMENTATION_STANDARDS.md) | Standards for writing and maintaining theFactory documentation | All contributors |
| [DIAGRAM_STANDARDS.md](DIAGRAM_STANDARDS.md) | Standards for creating and maintaining architecture diagrams | Developers |
| [PRODUCTION_STANDARDS_REFERENCES.md](PRODUCTION_STANDARDS_REFERENCES.md) | Production standards and external reference standards cited in theFactory design | Architects, Developers |
| [LOCAL_FIRST_COMPLIANCE_PLAN.md](LOCAL_FIRST_COMPLIANCE_PLAN.md) | Local-first compliance **plan** for air-gapped deployments (encryption at rest and Windows-identity auth are not yet implemented) | Security, Compliance |

---

## Findings & Audit Records

Point-in-time findings. Each states its own status; none is a current specification.

| File | Description | Status |
|---|---|---|
| [FULL_APP_CODE_REVIEW_FINDINGS_2026-07-05.md](FULL_APP_CODE_REVIEW_FINDINGS_2026-07-05.md) | Whole-application review (UI, Electron, agent-runtime, deploy, scripts) | Remediated |
| [CHAT_TO_MISSION_FINDINGS_2026-08-12.md](CHAT_TO_MISSION_FINDINGS_2026-08-12.md) | First full chat → mission run | Historical (P1–P3 shipped) |
| [LANGUAGE_COVERAGE_FINDINGS_2026-08-27.md](LANGUAGE_COVERAGE_FINDINGS_2026-08-27.md) | Per-language coverage run | Historical (remediated by WQ7/WQ12) |
| [CANARY_BUILD_ARTIFACT_REGRESSION.md](CANARY_BUILD_ARTIFACT_REGRESSION.md) | `MISSION_BUILD_ARTIFACT_FAILED` canary regression | Root cause found; scoped fix implemented |

---

## Documentation Coverage Status

This historical tracker records previously reviewed modules. Compare against the current source tree before claiming complete coverage.

| Code File | Priority | Status | Doc |
|---|---|---|---|
| `models.py` | 🔴 High | ✅ Documented | [MODELS_AND_DOMAIN_SCHEMA.md](MODELS_AND_DOMAIN_SCHEMA.md) |
| `mission_flow_v2/__init__.py` | 🔴 High | ✅ Documented | [MISSION_FLOW_V2.md](MISSION_FLOW_V2.md) |
| `mission_flow_v2/lifecycle.py` | 🔴 High | ✅ Documented | [MISSION_FLOW_V2.md](MISSION_FLOW_V2.md) |
| `mission_flow_v2/base.py` | 🔴 High | ✅ Documented | [MISSION_FLOW_V2.md](MISSION_FLOW_V2.md) |
| `mission_flow_v2/transitions.py` | 🔴 High | ✅ Documented | [MISSION_FLOW_V2.md](MISSION_FLOW_V2.md) |
| `mission_flow_v2/phases_intake.py` | 🔴 High | ✅ Documented | [MISSION_FLOW_V2.md](MISSION_FLOW_V2.md) |
| `mission_flow_v2/phases_build.py` | 🔴 High | ✅ Documented | [MISSION_FLOW_V2.md](MISSION_FLOW_V2.md) |
| `mission_flow_v2/phases_runtime.py` | 🔴 High | ✅ Documented | [MISSION_FLOW_V2.md](MISSION_FLOW_V2.md) |
| `mission_flow_v2/phases_delivery.py` | 🔴 High | ✅ Documented | [MISSION_FLOW_V2.md](MISSION_FLOW_V2.md) |
| `storage_missions.py` | 🟠 Medium | ✅ Documented | [STORAGE_LAYER.md](STORAGE_LAYER.md) |
| `storage_agents.py` | 🟠 Medium | ✅ Documented | [STORAGE_LAYER.md](STORAGE_LAYER.md) |
| `storage_artifacts.py` | 🟠 Medium | ✅ Documented | [STORAGE_LAYER.md](STORAGE_LAYER.md) |
| `storage_core.py` + `storage.py` | 🟠 Medium | ✅ Documented | [STORAGE_LAYER.md](STORAGE_LAYER.md) |
| `storage_pods.py` | 🟠 Medium | ✅ Documented | [STORAGE_LAYER.md](STORAGE_LAYER.md) |
| `security_compliance.py` | 🟠 Medium | ✅ Documented | [SECURITY_COMPLIANCE_MODULE.md](SECURITY_COMPLIANCE_MODULE.md) |
| `routes/internal.py` | 🟠 Medium | ✅ Documented | [ROUTES_REFERENCE.md](ROUTES_REFERENCE.md) |
| `routes/operations.py` | 🟠 Medium | ✅ Documented | [ROUTES_REFERENCE.md](ROUTES_REFERENCE.md) |
| `routes/missions.py` | 🟠 Medium | ✅ Documented | [ROUTES_REFERENCE.md](ROUTES_REFERENCE.md) |
| `llm_delegation/` (package) | 🟠 Medium | ✅ Documented | [LLM_DELEGATION.md](LLM_DELEGATION.md) |
| `prompt_registry.py` + `prompt_assets/` | 🟠 Medium | ✅ Documented | [PROMPT_REGISTRY_AND_ASSETS.md](PROMPT_REGISTRY_AND_ASSETS.md) |
| `llm_safety.py` | 🟠 Medium | ✅ Documented | [LLM_SAFETY_AND_DOCUMENT_PARSER.md](LLM_SAFETY_AND_DOCUMENT_PARSER.md) |
| `logicnode_schema.py` | 🟠 Medium | ✅ Documented | [LOGICNODE_SCHEMA.md](LOGICNODE_SCHEMA.md) |
| `data_plane_metrics.py` | 🟠 Medium | ✅ Documented | [METRICS_SOURCE_MODULES.md](METRICS_SOURCE_MODULES.md) |
| `orchestrator_metrics.py` | 🟠 Medium | ✅ Documented | [METRICS_SOURCE_MODULES.md](METRICS_SOURCE_MODULES.md) |
| `aim_generator.py` | 🟠 Medium | ✅ Documented | [APPLICATION_INTELLIGENCE_MAP.md](APPLICATION_INTELLIGENCE_MAP.md) |
| `agent_scaling.py` | 🟠 Medium | ✅ Documented | [AGENT_SCALING_AND_HEARTBEAT.md](AGENT_SCALING_AND_HEARTBEAT.md) |
| `heartbeat_service.py` | 🟠 Medium | ✅ Documented | [AGENT_SCALING_AND_HEARTBEAT.md](AGENT_SCALING_AND_HEARTBEAT.md) |
| `settings.py` | 🔴 High | ✅ Documented | [SETTINGS_REFERENCE.md](SETTINGS_REFERENCE.md) |
| `tracing.py` | 🟠 Medium | ✅ Documented | [TRACING.md](TRACING.md) |
| `port_coordinator.py` | 🟠 Medium | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |
| `equivalence_verifier.py` | 🟠 Medium | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |
| `is_agent.py` | 🟡 Low | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |
| `agent_integrations.py` | 🟡 Low | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |
| `migrations.py` + `migrations/` | 🟡 Low | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |
| `auth.py` | 🟡 Low | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |
| `review_policy.py` | 🟡 Low | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |
| `hw_agent.py` | 🟡 Low | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |
| `testdata_agent.py` | 🟡 Low | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |
| `system_maintenance.py` | 🟡 Low | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |
| `protocol.py` | 🟡 Low | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |
| `project_identity.py` | 🟡 Low | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |
| `storage_projects.py` + `project_bus.py` | 🟠 Medium | ✅ Documented | [STORAGE_LAYER.md](STORAGE_LAYER.md), [PROJECT_CONTINUITY_BUS.md](PROJECT_CONTINUITY_BUS.md) |
| `contract_oracle.py` + `equivalence_execution.py` | 🟠 Medium | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |
| `sandbox_exec.py` + `sandbox_runner.py` | 🔴 High | ✅ Documented | [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md) |

> Consult the [verification queue](engineering-drafts/REVIEW.md) for remaining evidence and review needs.
