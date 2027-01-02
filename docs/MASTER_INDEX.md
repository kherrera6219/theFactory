# TF-00-000 · Master documentation index

Document version: 2027.01.01.11
Last updated: 2027-01-01
Status: Generated
Audience: Readers and maintainers

Application **3.1.1** · Documentation **2027.01.01.11** · [Handbook](HANDBOOK.md) · [Glossary](GLOSSARY.md) · [Version policy](DOCUMENTATION_STANDARDS.md)

[Revision history](DOCUMENTATION_CHANGELOG.md) · [Machine-readable register](document-register.json)

Start with the handbook for a task. Search this page by title or permanent ID. A review status describes the document, not whether a software feature passed testing. Dated reports apply only to the run they describe.

**447 registered documents**. Archived (195) / Draft (100) / In Review (152)

## Sections

| Section | Subject | Documents |
|---|---|---:|
| 00 | [Master index and documentation governance](#section-00) | 5 |
| 01 | [Product overview and capabilities](#section-01) | 6 |
| 02 | [Installation and initial configuration](#section-02) | 8 |
| 03 | [User and operator manuals](#section-03) | 5 |
| 04 | [System architecture](#section-04) | 11 |
| 05 | [AI agent organization and responsibilities](#section-05) | 10 |
| 06 | [Mission lifecycle and orchestration](#section-06) | 8 |
| 07 | [Communication protocols and event bus](#section-07) | 6 |
| 08 | [Knowledge Lake and intelligence management](#section-08) | 16 |
| 09 | [Database and storage architecture](#section-09) | 5 |
| 10 | [AI providers, models and token economics](#section-10) | 8 |
| 11 | [Software engineering and development standards](#section-11) | 12 |
| 12 | [Quality assurance and automated testing](#section-12) | 7 |
| 13 | [Security architecture and cryptography](#section-13) | 13 |
| 14 | [Data privacy and information governance](#section-14) | 8 |
| 15 | [API and integration reference](#section-15) | 4 |
| 16 | [Deployment and infrastructure](#section-16) | 4 |
| 17 | [Operations, monitoring and maintenance](#section-17) | 8 |
| 18 | [Backup, recovery and business continuity](#section-18) | 3 |
| 19 | [Legacy software modernization and migration](#section-19) | 9 |
| 20 | [Desktop application and distribution](#section-20) | 4 |
| 21 | [Troubleshooting and error reference](#section-21) | 3 |
| 22 | [Performance, benchmarks and validation evidence](#section-22) | 55 |
| 23 | [Configuration and environment variables](#section-23) | 3 |
| 24 | [Architecture decision records](#section-24) | 11 |
| 25 | [Release management and change history](#section-25) | 4 |
| 26 | [Product roadmap and future development](#section-26) | 7 |
| 27 | [Glossary, acronyms and terminology](#section-27) | 1 |
| 28 | [Appendices and technical references](#section-28) | 8 |
| 99 | [Historical and archived documentation](#section-99) | 195 |

## Primary references by topic

These guides own the indicated topics. Check review status before relying on a claim.

- [TF-00-001 · Documentation policy](DOCUMENTATION_STANDARDS.md)
- [TF-01-001 · Product scope](00_PRODUCT_OVERVIEW.md)
- [TF-04-001 · System architecture](ARCHITECTURE.md)
- [TF-06-001 · Mission lifecycle](MISSION_FLOW_V2.md)
- [TF-07-001 · Protocol lanes](PROTOCOL_ENVELOPES.md)
- [TF-08-001 · Knowledge Lake runtime](KNOWLEDGE_LAKE_AND_EMBEDDINGS.md)
- [TF-09-001 · Storage](STORAGE_LAYER.md)
- [TF-12-001 · Quality gates](TESTING_QUALITY_GATES.md)
- [TF-14-001 · Sensitive source handling](SENSITIVE_CODE_HANDLING_POLICY.md)
- [TF-15-001 · API integration](API_INTEGRATION_GUIDE.md)
- [TF-17-001 · Operations](OPERATIONS_RUNBOOK.md)
- [TF-20-001 · Desktop installation](ELECTRON_INSTALLER.md)
- [TF-21-001 · Error codes](ERROR_CODES.md)
- [TF-27-001 · Glossary](GLOSSARY.md)

## Section 00

**Master index and documentation governance** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-00-001 | [Documentation Standards](DOCUMENTATION_STANDARDS.md) | 1.0.0 | In Review | Documentation |
| TF-00-002 | [theFactory engineering handbook](HANDBOOK.md) | 1.1.0 | In Review | Documentation |
| TF-00-003 | [theFactory Documentation Index](DOCUMENTATION_INDEX.md) | 1.0.0 | In Review | Documentation |
| TF-00-004 | [theFactory Docs](README.md) | 1.0.0 | In Review | Documentation |
| TF-00-005 | [theFactory engineering documentation plan](ENTERPRISE_DOCUMENTATION_PLAN.md) | 1.0.0 | Draft | Documentation |

## Section 01

**Product overview and capabilities** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-01-001 | [Product Overview](00_PRODUCT_OVERVIEW.md) | 1.0.0 | In Review | Product |
| TF-01-002 | [What theFactory Is and Is Not](WHAT_THEFACTORY_IS_AND_IS_NOT.md) | 1.0.0 | In Review | Product |
| TF-01-003 | [Implementation Status](IMPLEMENTATION_STATUS.md) | 1.0.5 | In Review | Product |
| TF-01-004 | [Accessibility Statement — Mission Control and theFactory](ACCESSIBILITY_STATEMENT.md) | 1.0.0 | Draft | Product |
| TF-01-005 | [theFactory](../README.md) | 1.4.0 | In Review | Product |
| TF-01-006 | [TF-M01 · Product capabilities](atlas/M01.md) | 1.0.0 | Draft | Engineering |

## Section 02

**Installation and initial configuration** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-02-001 | [theFactory Enterprise Setup Guide](setup/README.md) | 1.0.1 | In Review | Platform |
| TF-02-002 | [Installation paths and first launch](engineering-drafts/INSTALL.md) | 1.0.0 | Draft | Platform |
| TF-02-003 | [Step 01 — Prerequisites and Cloning from GitHub](setup/01-prerequisites-and-clone.md) | 1.0.1 | In Review | Platform |
| TF-02-004 | [Step 02 — Environment Configuration, Secrets and Model Fleet Setup](setup/02-environment-and-secrets.md) | 1.0.0 | In Review | Platform |
| TF-02-005 | [Step 03 — Server TLS Certificates and Offline Sandbox Images](setup/03-tls-certificates-and-sandbox-images.md) | 1.0.0 | In Review | Platform |
| TF-02-006 | [Step 04 — Launching the Stack, Health Checks and Topology Management](setup/04-launch-and-verify-stack.md) | 1.0.0 | In Review | Platform |
| TF-02-007 | [Step 05 — First Mission and Operator Workflows](setup/05-first-mission-and-operator-workflows.md) | 1.0.0 | In Review | Platform |
| TF-02-008 | [Step 07 — Verification Gates, CI Checks and Troubleshooting](setup/07-verification-gates-and-troubleshooting.md) | 1.0.0 | In Review | Platform |

## Section 03

**User and operator manuals** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-03-001 | [Mission Control Operator Guide](user/OPERATOR_GUIDE.md) | 1.0.0 | In Review | Product |
| TF-03-002 | [Getting Started](user/GETTING_STARTED.md) | 1.0.0 | In Review | Product |
| TF-03-003 | [Live Demo Mission — Setup Guide](DEMO_MISSION_SETUP.md) | 1.0.0 | In Review | Product |
| TF-03-004 | [Run a first mission and modify an existing project](engineering-drafts/OPERATE.md) | 1.0.0 | Draft | Product |
| TF-03-005 | [TF-D25 · New software creation](atlas/D25.md) | 1.0.0 | Draft | Engineering |

## Section 04

**System architecture** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-04-001 | [Architecture - theFactory](ARCHITECTURE.md) | 1.0.1 | In Review | Engineering |
| TF-04-002 | [Architecture Data Flows](ARCHITECTURE_DATA_FLOWS.md) | 1.1.0 | In Review | Engineering |
| TF-04-003 | [Architecture Diagrams](ARCHITECTURE_DIAGRAMS.md) | 1.1.0 | In Review | Engineering |
| TF-04-004 | [Application Intelligence Map](APPLICATION_INTELLIGENCE_MAP.md) | 1.0.0 | In Review | Engineering |
| TF-04-005 | [theFactory Architecture Blueprint & File Map](BLUEPRINT_MAP.md) | 1.0.0 | In Review | Engineering |
| TF-04-006 | [How a mission reaches delivery](engineering-drafts/SYSTEM.md) | 1.0.0 | Draft | Engineering |
| TF-04-007 | [theFactory — Architectural Diagrams Directory](diagrams/README.md) | 1.1.0 | In Review | Engineering |
| TF-04-008 | [Architecture atlas](atlas/README.md) | 1.0.0 | Draft | Engineering |
| TF-04-009 | [TF-D01 · System architecture](atlas/D01.md) | 1.0.0 | Draft | Engineering |
| TF-04-010 | [TF-D02 · Component relationships](atlas/D02.md) | 1.0.0 | Draft | Engineering |
| TF-04-011 | [TF-M06 · Enterprise architecture](atlas/M06.md) | 1.0.0 | Draft | Engineering |

## Section 05

**AI agent organization and responsibilities** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-05-001 | [Agent directory and declared responsibilities](engineering-drafts/ROLES.md) | 1.0.0 | Draft | Orchestration |
| TF-05-002 | [Agent Scaling and Heartbeat](AGENT_SCALING_AND_HEARTBEAT.md) | 1.0.0 | In Review | Orchestration |
| TF-05-003 | [Runtime Engine and Agent Base Class Reference](RUNTIME_AND_AGENT_BASE.md) | 1.0.0 | In Review | Orchestration |
| TF-05-004 | [Agent activation and failure handling](engineering-drafts/ACTIVATION.md) | 1.0.0 | Draft | Orchestration |
| TF-05-005 | [Agent Runtime Split Plan (Stage 3 — STUB)](AGENT_RUNTIME_SPLIT_PLAN.md) | 1.0.0 | Draft | Orchestration |
| TF-05-006 | [theFactory   Phased expansion from 43 to 70 agents](EXPANDED_AGENT_ROSTER_PLAN.md) | 1.0.0 | Draft | Orchestration |
| TF-05-007 | [TF-D03 · Agent organization](atlas/D03.md) | 1.0.0 | Draft | Engineering |
| TF-05-008 | [TF-D04 · Activation and delegation](atlas/D04.md) | 1.0.0 | Draft | Engineering |
| TF-05-009 | [TF-M02 · Agent intelligence](atlas/M02.md) | 1.0.0 | Draft | Engineering |
| TF-05-010 | [Findings: 12-item review of v3.1.0](reviews/findings-2026-12-30.md) | 1.0.0 | Draft | Engineering |

## Section 06

**Mission lifecycle and orchestration** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-06-001 | [Mission Flow v2 - Internals Reference](MISSION_FLOW_V2.md) | 1.1.0 | In Review | Orchestration |
| TF-06-002 | [Mission Taxonomy](MISSION_TAXONOMY.md) | 1.0.0 | In Review | Orchestration |
| TF-06-003 | [LogicNode & Refined-IR Reference](LOGICNODE_SCHEMA.md) | 1.0.0 | In Review | Orchestration |
| TF-06-004 | [Orchestrator Service — `main.py` Reference](ORCHESTRATOR_MAIN.md) | 1.0.0 | In Review | Orchestration |
| TF-06-005 | [TF-D05 · Mission lifecycle](atlas/D05.md) | 1.0.0 | Draft | Engineering |
| TF-06-006 | [TF-D06 · Parallel slice execution](atlas/D06.md) | 1.0.0 | Draft | Engineering |
| TF-06-007 | [TF-D23 · LogicNode decisions](atlas/D23.md) | 1.0.0 | Draft | Engineering |
| TF-06-008 | [TF-D30 · Build and delivery](atlas/D30.md) | 1.0.0 | Draft | Engineering |

## Section 07

**Communication protocols and event bus** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-07-001 | [Protocol Envelopes](PROTOCOL_ENVELOPES.md) | 1.0.1 | In Review | Orchestration |
| TF-07-002 | [Project Continuity Bus](PROJECT_CONTINUITY_BUS.md) | 1.0.0 | In Review | Orchestration |
| TF-07-003 | [theFactory — Event-Driven Control Plane (EDCP) Phase Plan](EDCP_PHASE_PLAN.md) | 1.0.0 | Draft | Orchestration |
| TF-07-004 | [Protocol Bus Program Roadmap](PROTOCOL_BUS_PROGRAM_ROADMAP.md) | 1.0.0 | In Review | Orchestration |
| TF-07-005 | [Semantic Bus Plan (Stage 4 — STUB)](SEMANTIC_BUS_PLAN.md) | 1.0.0 | Draft | Orchestration |
| TF-07-006 | [TF-D07 · Six protocol lanes](atlas/D07.md) | 1.0.0 | Draft | Engineering |

## Section 08

**Knowledge Lake and intelligence management** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-08-001 | [Knowledge Lake and embeddings](KNOWLEDGE_LAKE_AND_EMBEDDINGS.md) | 1.0.0 | In Review | Knowledge |
| TF-08-002 | [Knowledge Lake playbooks](knowledge/README.md) | 1.0.0 | Draft | Knowledge |
| TF-08-003 | [Knowledge Lake ingestion and publication design](../knowledge/INGESTION_DESIGN.md) | 1.0.0 | Draft | Knowledge |
| TF-08-004 | [Knowledge Lake playbook build plan](knowledge/PLAYBOOK_BUILD_PLAN.md) | 1.0.0 | Draft | Knowledge |
| TF-08-005 | [V2 playbook plan · Production engineering](knowledge/V2_BUILD_PLAN.md) | 1.0.0 | Draft | Knowledge |
| TF-08-006 | [V2 offline qualification · 250 playbooks](knowledge/V2_QUALIFICATION.md) | 1.0.0 | In Review | Knowledge |
| TF-08-007 | [V2 retrieval checks · Phase 8](knowledge/V2_RETRIEVAL_CHECKS.md) | 1.0.0 | In Review | Knowledge |
| TF-08-008 | [V3 Knowledge Lake plan · Enterprise engineering](knowledge/V3_BUILD_PLAN.md) | 1.0.0 | Draft | Knowledge |
| TF-08-009 | [Playbook corrections and fallback checks](knowledge/V3_QC_RETEST.md) | 1.0.0 | In Review | Knowledge |
| TF-08-010 | [Quality review of the 500-playbook collection](knowledge/V3_QC_REVIEW.md) | 1.0.0 | Draft | Knowledge |
| TF-08-011 | [V3 offline qualification · 500 playbooks](knowledge/V3_QUALIFICATION.md) | 1.0.0 | In Review | Knowledge |
| TF-08-012 | [V3 research register](knowledge/v3-sources/README.md) | 1.0.0 | In Review | Knowledge |
| TF-08-013 | [TF-D17 · Knowledge Lake structure](atlas/D17.md) | 1.0.0 | Draft | Engineering |
| TF-08-014 | [TF-D18 · Pack publication](atlas/D18.md) | 1.0.0 | Draft | Engineering |
| TF-08-015 | [TF-D19 · Retrieval and fallback](atlas/D19.md) | 1.0.0 | Draft | Engineering |
| TF-08-016 | [TF-M03 · Knowledge Lake](atlas/M03.md) | 1.0.0 | Draft | Engineering |

## Section 09

**Database and storage architecture** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-09-001 | [Storage Layer Reference](STORAGE_LAYER.md) | 1.0.0 | In Review | Platform |
| TF-09-002 | [Orchestrator Models Reference](MODELS_AND_DOMAIN_SCHEMA.md) | 1.0.0 | In Review | Platform |
| TF-09-003 | [Schema Registry and Versioning](SCHEMA_REGISTRY_AND_VERSIONING.md) | 1.0.0 | In Review | Platform |
| TF-09-004 | [Object store: MinIO → SeaweedFS](OBJECT_STORE_MIGRATION.md) | 1.0.0 | In Review | Platform |
| TF-09-005 | [TF-D08 · Six data services](atlas/D08.md) | 1.0.0 | Draft | Engineering |

## Section 10

**AI providers, models and token economics** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-10-001 | [LLM Delegation Layer](LLM_DELEGATION.md) | 1.0.0 | In Review | Engineering |
| TF-10-002 | [Model Promotion Governance](MODEL_PROMOTION_GOVERNANCE.md) | 1.0.0 | In Review | Engineering |
| TF-10-003 | [Prompt Registry and Prompt Assets](PROMPT_REGISTRY_AND_ASSETS.md) | 1.0.0 | In Review | Engineering |
| TF-10-004 | [Trace an agent assignment from request to evidence](engineering-drafts/ROUTING.md) | 1.0.0 | Draft | Engineering |
| TF-10-005 | [Agent LLM Provider Model Matrix](AGENT_LLM_PROVIDER_MODEL_MATRIX_2026-03-02.md) | 1.0.0 | In Review | Engineering |
| TF-10-006 | [TF-D20 · Model selection](atlas/D20.md) | 1.0.0 | Draft | Engineering |
| TF-10-007 | [TF-D21 · Spend controls](atlas/D21.md) | 1.0.0 | Draft | Engineering |
| TF-10-008 | [TF-D22 · Prompt caching](atlas/D22.md) | 1.0.0 | Draft | Engineering |

## Section 11

**Software engineering and development standards** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-11-001 | [Developer Guide](DEVELOPER_GUIDE.md) | 1.0.0 | In Review | Engineering |
| TF-11-002 | [Developer Onboarding Guide](DEVELOPER_ONBOARDING_GUIDE.md) | 1.0.0 | In Review | Engineering |
| TF-11-003 | [Production Standards References](PRODUCTION_STANDARDS_REFERENCES.md) | 1.0.0 | In Review | Engineering |
| TF-11-004 | [Diagram Standards](DIAGRAM_STANDARDS.md) | 1.0.0 | In Review | Engineering |
| TF-11-005 | [Developer onboarding and request trace](engineering-drafts/DEVELOP.md) | 1.0.0 | Draft | Engineering |
| TF-11-006 | [AGENTS.md — theFactory / Holy Grail Refinery (HGR)](../AGENTS.md) | 1.3.0 | In Review | Engineering |
| TF-11-007 | [Code of Conduct](../CODE_OF_CONDUCT.md) | 1.0.0 | In Review | Engineering |
| TF-11-008 | [Contributing to theFactory](../CONTRIBUTING.md) | 1.1.0 | In Review | Engineering |
| TF-11-009 | [Definition of Done — theFactory / Holy Grail Refinery](codex/DEFINITION_OF_DONE.md) | 1.0.0 | In Review | Engineering |
| TF-11-010 | [PR Review Checklist — theFactory / Holy Grail Refinery](codex/REVIEW_CHECKLIST.md) | 1.0.0 | In Review | Engineering |
| TF-11-011 | [TF-D31 · Git workspace](atlas/D31.md) | 1.0.0 | Draft | Engineering |
| TF-11-012 | [TF-D32 · Dependencies and SBOM](atlas/D32.md) | 1.0.0 | Draft | Engineering |

## Section 12

**Quality assurance and automated testing** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-12-001 | [Testing & Quality Gates](TESTING_QUALITY_GATES.md) | 1.1.1 | In Review | QA |
| TF-12-002 | [Runtime QC and Ephemeral Test Environments](RUNTIME_QC_AND_TEST_ENVIRONMENTS.md) | 1.0.0 | In Review | QA |
| TF-12-003 | [Canary regression: `MISSION_BUILD_ARTIFACT_FAILED`](CANARY_BUILD_ARTIFACT_REGRESSION.md) | 1.0.0 | In Review | QA |
| TF-12-004 | [First-install and release acceptance worksheet](engineering-drafts/QUALIFICATION.md) | 1.0.0 | Draft | QA |
| TF-12-005 | [Qualification Matrix Runbook](runbooks/qualification_matrix_runbook.md) | 1.0.0 | In Review | QA |
| TF-12-006 | [TF-D24 · QC and repair](atlas/D24.md) | 1.0.0 | Draft | Engineering |
| TF-12-007 | [Post-Build Gap Analysis, Live Error Sweep & Opt-In Preview Plan](POST_BUILD_PREVIEW_PLAN.md) | 1.0.0 | Draft | Engineering |

## Section 13

**Security architecture and cryptography** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-13-001 | [Security Compliance Module](SECURITY_COMPLIANCE_MODULE.md) | 1.0.0 | In Review | Security |
| TF-13-002 | [Agent Service Key Isolation](AGENT_SERVICE_KEY_ISOLATION.md) | 1.0.0 | In Review | Security |
| TF-13-003 | [LLM Safety Filter and Document Parser](LLM_SAFETY_AND_DOCUMENT_PARSER.md) | 1.0.0 | In Review | Security |
| TF-13-004 | [Security alert remediation (2026-08-21)](SECURITY_ALERT_REMEDIATION.md) | 1.0.0 | In Review | Security |
| TF-13-005 | [Security architecture and deployment review](engineering-drafts/SECURITY_ARCHITECTURE.md) | 1.0.0 | Draft | Security |
| TF-13-006 | [Security Policy](../SECURITY.md) | 1.0.0 | In Review | Security |
| TF-13-007 | [TF-D11 · Credential lifecycle](atlas/D11.md) | 1.0.0 | Draft | Engineering |
| TF-13-008 | [TF-D12 · Trust boundaries](atlas/D12.md) | 1.0.0 | Draft | Engineering |
| TF-13-009 | [TF-D13 · Authentication and access](atlas/D13.md) | 1.0.0 | Draft | Engineering |
| TF-13-010 | [TF-D14 · TLS and certificates](atlas/D14.md) | 1.0.0 | Draft | Engineering |
| TF-13-011 | [TF-D15 · Audit evidence chain](atlas/D15.md) | 1.0.0 | Draft | Engineering |
| TF-13-012 | [TF-D16 · Sandbox isolation](atlas/D16.md) | 1.0.0 | Draft | Engineering |
| TF-13-013 | [TF-M04 · Security controls](atlas/M04.md) | 1.0.0 | Draft | Engineering |

## Section 14

**Data privacy and information governance** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-14-001 | [Sensitive Code Handling Policy](SENSITIVE_CODE_HANDLING_POLICY.md) | 1.0.0 | In Review | Security |
| TF-14-002 | [Data Classification Policy](DATA_CLASSIFICATION_POLICY.md) | 1.0.0 | In Review | Security |
| TF-14-003 | [Privacy Policy — theFactory (HolyGrail Multi-Agent Software Refinery)](PRIVACY_POLICY.md) | 1.1.1 | Draft | Security |
| TF-14-004 | [Compliance Evidence Mapping](COMPLIANCE_EVIDENCE_MAPPING.md) | 1.2.1 | In Review | Security |
| TF-14-005 | [theFactory — Local-First Compliance Plan (Outstanding Items Only)](LOCAL_FIRST_COMPLIANCE_PLAN.md) | 1.0.0 | Draft | Security |
| TF-14-006 | [Trace source, credentials and artifacts through a mission](engineering-drafts/DATA_FLOWS.md) | 1.0.0 | Draft | Security |
| TF-14-007 | [TF-D09 · Customer source flow](atlas/D09.md) | 1.0.0 | Draft | Engineering |
| TF-14-008 | [TF-D10 · Provider communication](atlas/D10.md) | 1.0.0 | Draft | Engineering |

## Section 15

**API and integration reference** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-15-001 | [API Integration Guide](API_INTEGRATION_GUIDE.md) | 1.0.0 | In Review | Engineering |
| TF-15-002 | [API Reference](api/README.md) | 1.0.0 | In Review | Engineering |
| TF-15-003 | [Orchestrator Route Modules Reference](ROUTES_REFERENCE.md) | 1.0.0 | In Review | Engineering |
| TF-15-004 | [API Versioning, Pagination, Idempotency & Error Contract](API_VERSIONING.md) | 1.0.0 | Draft | Engineering |

## Section 16

**Deployment and infrastructure** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-16-001 | [Compose Environment Profiles](COMPOSE_ENVIRONMENT_PROFILES.md) | 1.0.0 | In Review | Platform |
| TF-16-002 | [TF-D35 · Container network](atlas/D35.md) | 1.0.0 | Draft | Engineering |
| TF-16-003 | [TF-D36 · Private deployment](atlas/D36.md) | 1.0.0 | Draft | Engineering |
| TF-16-004 | [TF-D37 · Air-gapped deployment](atlas/D37.md) | 1.0.0 | Draft | Engineering |

## Section 17

**Operations, monitoring and maintenance** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-17-001 | [Operations Runbook](OPERATIONS_RUNBOOK.md) | 1.0.0 | In Review | Operations |
| TF-17-002 | [Observability Stack](OBSERVABILITY_STACK.md) | 1.0.0 | In Review | Operations |
| TF-17-003 | [OpenTelemetry Tracing](TRACING.md) | 1.0.0 | In Review | Operations |
| TF-17-004 | [Metrics Source Modules Reference](METRICS_SOURCE_MODULES.md) | 1.0.0 | In Review | Operations |
| TF-17-005 | [Check service health and protect project data](engineering-drafts/OPERATIONS.md) | 1.0.0 | Draft | Operations |
| TF-17-006 | [Dedicated-Agent Canary Runbook](runbooks/dedicated_agent_canary_runbook.md) | 1.0.0 | In Review | Operations |
| TF-17-007 | [Incident Runbook — Optional Data-Plane (Neo4j / Object Storage)](runbooks/optional_data_plane_incident_runbook.md) | 1.0.0 | In Review | Operations |
| TF-17-008 | [Incident Runbook — Protocol Bus](runbooks/protocol_bus_incident_runbook.md) | 1.0.0 | In Review | Operations |

## Section 18

**Backup, recovery and business continuity** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-18-001 | [Deployment, Backup & Disaster Recovery Playbook](DEPLOYMENT_DR_PLAYBOOK.md) | 1.1.0 | In Review | Operations |
| TF-18-002 | [Disaster Recovery Validation Runbook](runbooks/dr_validation_runbook.md) | 1.0.0 | In Review | Operations |
| TF-18-003 | [TF-D38 · Backup and recovery](atlas/D38.md) | 1.0.0 | Draft | Engineering |

## Section 19

**Legacy software modernization and migration** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-19-001 | [Per-Language Maturity Matrix](LANGUAGE_MATURITY.md) | 1.0.1 | In Review | Engineering |
| TF-19-002 | [Repository ZIP Import Migration Plan](REPO_ZIP_IMPORT_MIGRATION_PLAN.md) | 1.0.0 | Draft | Engineering |
| TF-19-003 | [Dependency Absorption Doctrine](DEPENDENCY_ABSORPTION_DOCTRINE.md) | 1.0.0 | In Review | Engineering |
| TF-19-004 | [Migration Guide](../MIGRATION.md) | 1.0.0 | In Review | Engineering |
| TF-19-005 | [TF-D26 · ZIP repository intake](atlas/D26.md) | 1.0.0 | Draft | Engineering |
| TF-19-006 | [TF-D27 · Legacy modernization](atlas/D27.md) | 1.0.0 | Draft | Engineering |
| TF-19-007 | [TF-D28 · Cross-platform porting](atlas/D28.md) | 1.0.0 | Draft | Engineering |
| TF-19-008 | [TF-D29 · Behavioral equivalence](atlas/D29.md) | 1.0.0 | Draft | Engineering |
| TF-19-009 | [TF-M05 · Modernization](atlas/M05.md) | 1.0.0 | Draft | Engineering |

## Section 20

**Desktop application and distribution** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-20-001 | [Windows Installer and Desktop App](ELECTRON_INSTALLER.md) | 1.0.1 | In Review | Desktop |
| TF-20-002 | [Step 06 — Building, Installing and Upgrading the Windows Desktop Application](setup/06-windows-desktop-build-and-install.md) | 1.0.2 | In Review | Desktop |
| TF-20-003 | [TF-D33 · Windows desktop](atlas/D33.md) | 1.0.0 | Draft | Engineering |
| TF-20-004 | [TF-D34 · Startup sequence](atlas/D34.md) | 1.0.0 | Draft | Engineering |

## Section 21

**Troubleshooting and error reference** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-21-001 | [theFactory — Error Code Registry](ERROR_CODES.md) | 1.0.0 | In Review | Engineering |
| TF-21-002 | [Troubleshooting by symptom](engineering-drafts/TROUBLESHOOTING.md) | 1.0.0 | Draft | Engineering |
| TF-21-003 | [TF-D39 · Failure diagnosis](atlas/D39.md) | 1.0.0 | Draft | Engineering |

## Section 22

**Performance, benchmarks and validation evidence** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-22-001 | [How to evaluate a theFactory release](engineering-drafts/BENCHMARKS.md) | 1.0.0 | Draft | QA |
| TF-22-002 | [theFactory application sweep](BUG_SWEEP_2026-12-21.md) | 1.0.0 | In Review | QA |
| TF-22-003 | [Agent Persona Standards Evidence](AGENT_PERSONA_STANDARDS_EVIDENCE_2026-03-02.md) | 1.0.0 | In Review | QA |
| TF-22-004 | [First full chat → mission run: findings and plan](CHAT_TO_MISSION_FINDINGS_2026-08-12.md) | 1.0.0 | In Review | QA |
| TF-22-005 | [theFactory — Design vs. Build Audit](DESIGN_VS_BUILD_AUDIT_2026-08-01.md) | 1.0.0 | In Review | QA |
| TF-22-006 | [Full-Application Code Review — Findings (2026-07-05)](FULL_APP_CODE_REVIEW_FINDINGS_2026-07-05.md) | 1.0.0 | In Review | QA |
| TF-22-007 | [Language coverage run, 2026-08-27: findings](LANGUAGE_COVERAGE_FINDINGS_2026-08-27.md) | 1.0.0 | In Review | QA |
| TF-22-008 | [Live E2E Validation Report — 2026-12-16](LIVE_E2E_VALIDATION_2026-12-16.md) | 1.0.0 | In Review | QA |
| TF-22-009 | [Brownfield Benchmark Scorecard](evidence/brownfield_benchmark_latest.md) | 1.0.0 | In Review | QA |
| TF-22-010 | [Disaster Recovery Evidence — theFactory / HGR](evidence/dr_tls_verification_2026-05-22.md) | 1.0.0 | In Review | QA |
| TF-22-011 | [Frontend Style Guide Compliance — Implementation Evidence (2026-03-03)](evidence/frontend_style_guide_compliance_2026-03-03.md) | 1.0.0 | In Review | QA |
| TF-22-012 | [Mission Control UX Lock-In Evidence](evidence/mission_control_ux_lockin_2026-07-02.md) | 1.0.0 | In Review | QA |
| TF-22-013 | [Phase 12 Validation Evidence (2026-03-03)](evidence/phase12_builder_repo_validation_2026-03-03.md) | 1.0.0 | In Review | QA |
| TF-22-014 | [Phase 13 Validation Evidence (2026-03-03)](evidence/phase13_script_validation_2026-03-03.md) | 1.0.0 | In Review | QA |
| TF-22-015 | [Phase 14 Validation Evidence (2026-03-03)](evidence/phase14_legacy_reconciliation_2026-03-03.md) | 1.0.0 | In Review | QA |
| TF-22-016 | [Phase 15 Validation Evidence (2026-03-03)](evidence/phase15_live_integration_validation_2026-03-03.md) | 1.0.0 | In Review | QA |
| TF-22-017 | [Phase 16 Validation Evidence (2026-03-03)](evidence/phase16_data_system_activation_validation_2026-03-03.md) | 1.0.0 | In Review | QA |
| TF-22-018 | [Phase 17 Validation Evidence (2026-03-03)](evidence/phase17_neo4j_feature_flag_validation_2026-03-03.md) | 1.0.0 | In Review | QA |
| TF-22-019 | [Phase 18 Validation Evidence (2026-03-03)](evidence/phase18_object_storage_validation_2026-03-03.md) | 1.0.0 | In Review | QA |
| TF-22-020 | [Phase 23 Validation - LangGraph Baseline (2026-03-03)](evidence/phase23_langgraph_baseline_validation_2026-03-03.md) | 1.0.0 | In Review | QA |
| TF-22-021 | [Phase 24 Validation - LangGraph Postgres Checkpointer Baseline (2026-03-03)](evidence/phase24_langgraph_postgres_checkpointer_validation_2026-03-03.md) | 1.0.0 | In Review | QA |
| TF-22-022 | [Phase 25 Validation - Word-Doc Audit + LangGraph Runtime Visibility (2026-03-03)](evidence/phase25_word_doc_audit_and_langgraph_runtime_visibility_2026-03-03.md) | 1.0.0 | In Review | QA |
| TF-22-023 | [Phase 26 Validation - LangGraph Live Postgres Recovery Qualification (2026-03-04)](evidence/phase26_langgraph_live_recovery_validation_2026-03-03.md) | 1.0.0 | In Review | QA |
| TF-22-024 | [Phase 27 Final Release Qualification - theFactory HGR (2026-05-19)](evidence/phase27_final_release_qualification_2026-05-19.md) | 1.0.0 | In Review | QA |
| TF-22-025 | [Phase 27 Validation - Mission Control Live Transport Baseline (2026-03-04)](evidence/phase27_mission_control_live_transport_validation_2026-03-04.md) | 1.0.0 | In Review | QA |
| TF-22-026 | [Phase 28 Validation - Smelt-Cycle Runtime Reconciliation (2026-03-04)](evidence/phase28_smelt_cycle_runtime_reconciliation_validation_2026-03-04.md) | 1.0.0 | In Review | QA |
| TF-22-027 | [Phase 29 Validation - Topology and Security ADR Decision Package (2026-03-04)](evidence/phase29_topology_and_security_adr_validation_2026-03-04.md) | 1.0.0 | In Review | QA |
| TF-22-028 | [Phase 30 Validation - Auth Mode + Dedicated Profile Baseline (2026-03-04)](evidence/phase30_auth_mode_and_dedicated_profile_validation_2026-03-04.md) | 1.0.0 | In Review | QA |
| TF-22-029 | [Phase 31 Validation - Dedicated-Agent Scheduler Binding Enforcement (2026-03-04)](evidence/phase31_dedicated_agent_binding_scheduler_validation_2026-03-04.md) | 1.0.0 | In Review | QA |
| TF-22-030 | [Phase 32 Validation - Optional Data-Plane Observability and SLO Controls (2026-03-04)](evidence/phase32_optional_data_plane_observability_validation_2026-03-04.md) | 1.0.0 | In Review | QA |
| TF-22-031 | [Phase 33 Validation - Extended Data-Plane Live Qualification (2026-03-04)](evidence/phase33_extended_data_plane_live_qualification_validation_2026-03-04.md) | 1.0.0 | In Review | QA |
| TF-22-032 | [Phase 34 Validation - Mission Control Advanced Operator UX (2026-03-04)](evidence/phase34_mission_control_advanced_operator_ux_validation_2026-03-04.md) | 1.0.0 | In Review | QA |
| TF-22-033 | [Phase 35 Validation - Mission Artifact Runtime Integrity (2026-03-08)](evidence/phase35_mission_artifact_runtime_integrity_validation_2026-03-08.md) | 1.0.0 | In Review | QA |
| TF-22-034 | [Phase 36 Validation — Frontend Budget + Accessibility Enforcement (2026-03-08)](evidence/phase36_frontend_budget_a11y_enforcement_2026-03-08.md) | 1.0.0 | In Review | QA |
| TF-22-035 | [Phase 37 Validation — Strategy ADR + Operator OIDC + Dedicated Canary (2026-03-08)](evidence/phase37_strategy_auth_canary_2026-03-08.md) | 1.0.0 | In Review | QA |
| TF-22-036 | [Phase 38 Validation - Qualification Matrix Automation (2026-03-08)](evidence/phase38_qualification_matrix_automation_2026-03-08.md) | 1.0.0 | In Review | QA |
| TF-22-037 | [Phase 39 Validation - LangGraph LLM Node Wiring and Container Hardening (2026-03-08)](evidence/phase39_llm_node_wiring_hardening_2026-03-08.md) | 1.0.0 | In Review | QA |
| TF-22-038 | [Phase 40 Evidence: Supply Chain Integrity and Secret Hygiene](evidence/phase40_supply_chain_and_secret_hygiene.md) | 1.0.0 | In Review | QA |
| TF-22-039 | [Phase 41 Evidence: Real Build and Package Artifact Pipeline](evidence/phase41_build_and_package_artifact_pipeline.md) | 1.0.0 | In Review | QA |
| TF-22-040 | [Phase 42 Evidence: Shared State and API Contract Convergence](evidence/phase42_shared_state_and_api_convergence.md) | 1.0.0 | In Review | QA |
| TF-22-041 | [Phase 43 Evidence: AI Safety, Prompt Governance, and Eval Gates](evidence/phase43_ai_safety_prompt_governance_eval_gates.md) | 1.0.0 | In Review | QA |
| TF-22-042 | [Phase 44 Evidence: Infrastructure Backup, Restore, and Incident Readiness](evidence/phase44_infrastructure_backup_restore_incident_readiness.md) | 1.0.0 | In Review | QA |
| TF-22-043 | [Phase 45 Evidence: Mission Control Convergence and Final Release Qualification](evidence/phase45_mission_control_convergence_and_final_release_qualification.md) | 1.0.0 | In Review | QA |
| TF-22-044 | [Pod A/B/C/D Language Extraction — Implementation Evidence (2026-03-03)](evidence/pod_language_extraction_2026-03-03.md) | 1.0.0 | In Review | QA |
| TF-22-045 | [Repo ZIP Phases 5–7 — Source Verification (2026-08-21)](evidence/repo_zip_phases_5_7_verification_20260821.md) | 1.0.0 | In Review | QA |
| TF-22-046 | [Sprint 5 — Live-Stack Test Mission Findings & Handoff Report](evidence/s5_handoff_findings_2026-05-28.md) | 1.0.0 | In Review | QA |
| TF-22-047 | [Sovereigns of the Arcane — v2.1.0 Baseline Benchmark](evidence/sovereigns_benchmark_baseline.md) | 1.0.0 | In Review | QA |
| TF-22-048 | [theFactory — Deep Code Review (Pass 3)](reviews/theFactory_Deep_Code_Review_2026-08-18.md) | 1.0.0 | In Review | QA |
| TF-22-049 | [theFactory   Application audit and engineering review](theFactory_Audit_2026-12-12.md) | 1.0.0 | In Review | QA |
| TF-22-050 | [v3.1.1 Live Baseline & Phase 00 Exit Evidence (2027-01-01)](evidence/v311_baseline_2027-01-01.md) | 1.0.1 | Draft | Engineering |
| TF-22-051 | [Phase 01 Windows Isolation & WHPX Feasibility Evidence (2027-01-01)](evidence/phase01_windows_feasibility_2027-01-01.md) | 1.0.2 | Draft | Engineering |
| TF-22-052 | [Phase 02 Rust Runtime Control & Authenticated Local IPC Evidence (2027-01-01)](evidence/phase02_rust_runtime_2027-01-01.md) | 1.0.0 | Draft | Engineering |
| TF-22-053 | [Phase 03 Supervised Trusted Services Without Compose Evidence (2027-01-01)](evidence/phase03_supervised_services_2027-01-01.md) | 1.0.0 | Draft | Engineering |
| TF-22-054 | [Phase 04 Disposable Job VM & Dependency Intake Isolation Evidence (2027-01-01)](evidence/phase04_job_vm_isolation_2027-01-01.md) | 1.0.0 | Draft | Engineering |
| TF-22-055 | [Phase 05 Reversible State Migration & Recovery Evidence (2027-01-01)](evidence/phase05_state_migration_2027-01-01.md) | 1.0.0 | Draft | Engineering |

## Section 23

**Configuration and environment variables** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-23-001 | [Settings Reference](SETTINGS_REFERENCE.md) | 1.0.0 | In Review | Engineering |
| TF-23-002 | [Configuration guide for operators](engineering-drafts/CONFIGURATION.md) | 1.0.0 | Draft | Engineering |
| TF-23-003 | [Environment variable index](engineering-drafts/ENVIRONMENT.md) | 1.1.1 | Draft | Engineering |

## Section 24

**Architecture decision records** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-24-001 | [Design Traceability Matrix](DESIGN_TRACEABILITY.md) | 1.0.0 | In Review | Engineering |
| TF-24-002 | [ADR - 35-Agent Runtime Topology (2026-03-04)](ADR_35_AGENT_RUNTIME_TOPOLOGY_2026-03-04.md) | 1.0.0 | In Review | Engineering |
| TF-24-003 | [ADR: Design Reconciliation — Holy Grail Refinery Design Corpus vs. theFactory (2026-08-01)](ADR_DESIGN_RECONCILIATION_2026-08-01.md) | 1.0.1 | In Review | Engineering |
| TF-24-004 | [ADR: Mission Flow v2 Runtime Status (2026-03-08)](ADR_MISSION_FLOW_V2_STATUS_2026-03-08.md) | 1.0.0 | In Review | Engineering |
| TF-24-005 | [ADR - Security Model: API Keys vs JWT/OIDC (2026-03-04)](ADR_SECURITY_MODEL_API_KEY_VS_OIDC_2026-03-04.md) | 1.0.0 | In Review | Engineering |
| TF-24-006 | [ADR: Strategic Deferred-Scope Decisions (2026-03-08)](ADR_STRATEGIC_DEFERRED_SCOPE_DECISIONS_2026-03-08.md) | 1.0.0 | In Review | Engineering |
| TF-24-007 | [ADR: v2 Mission-Flow Adoption Design Package (2026-03-08)](ADR_V2_MISSION_FLOW_ADOPTION_DESIGN_2026-03-08.md) | 1.0.0 | In Review | Engineering |
| TF-24-008 | [ADR-0001: Windows 11 Virtualization Backend Selection](adr/ADR-0001-windows-virt-backend.md) | 1.0.1 | Draft | Engineering |
| TF-24-009 | [ADR-0002: Installer Privilege Boundary and Broker Model](adr/ADR-0002-installer-privilege-broker.md) | 1.0.1 | Draft | Engineering |
| TF-24-010 | [ADR-0003: Desktop Data Store Profile, 16 GB RAM Budget, and Ephemeral Stores](adr/ADR-0003-desktop-store-profile-ram.md) | 1.0.0 | Draft | Engineering |
| TF-24-011 | [ADR-0004: Docker Retirement Scope (`08A` Shipped Product vs `08B` CI/OCI/Helm)](adr/ADR-0004-docker-retirement-scope.md) | 1.0.0 | Draft | Engineering |

## Section 25

**Release management and change history** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-25-001 | [Release Trust and Promotion Gate](RELEASE_TRUST_PROMOTION_GATE.md) | 1.0.0 | In Review | Release |
| TF-25-002 | [Current Handoff](HANDOFF_CURRENT.md) | 1.4.13 | In Review | Release |
| TF-25-003 | [Changelog](../CHANGELOG.md) | 1.4.1 | In Review | Release |
| TF-25-004 | [TF-D40 · Upgrade and rollback](atlas/D40.md) | 1.0.0 | Draft | Engineering |

## Section 26

**Product roadmap and future development** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-26-001 | [Current TODO](CURRENT_TODO.md) | 1.1.5 | Draft | Product |
| TF-26-002 | [Combined Work Queue](WORK_QUEUE.md) | 1.0.1 | Draft | Product |
| TF-26-003 | [The 10/10 Enterprise Upgrade Plan: theFactory (HGR)](TEN_OUT_OF_TEN_ENTERPRISE_PLAN.md) | 1.0.0 | Draft | Product |
| TF-26-004 | [theFactory   Future features and product direction](FUTURE_FEATURES_2026-12-12.md) | 1.0.0 | Draft | Product |
| TF-26-005 | [theFactory   Phased implementation plan](IMPLEMENTATION_PLAN_2026-12-12.md) | 1.0.0 | Draft | Product |
| TF-26-006 | [theFactory — Upgrade & Reconciliation Plan (2026-08-01)](UPGRADE_RECONCILIATION_PLAN_2026-08-01.md) | 1.0.0 | Draft | Product |
| TF-26-007 | [theFactory v4.0 — Master Execution Plan (Docker Removal, Rust Control & Windows-First Delivery)](theFactory_v4_Master_Plan.md) | 1.0.8 | Draft | Engineering |

## Section 27

**Glossary, acronyms and terminology** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-27-001 | [theFactory glossary](GLOSSARY.md) | 1.0.0 | In Review | Documentation |

## Section 28

**Appendices and technical references** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-28-001 | [Supporting Modules Reference](SUPPORTING_MODULES.md) | 1.0.0 | In Review | Engineering |
| TF-28-002 | [License Strategy](LICENSE_STRATEGY.md) | 1.1.0 | In Review | Engineering |
| TF-28-003 | [Terms of Service — theFactory](TERMS_OF_SERVICE.md) | 1.1.0 | In Review | Engineering |
| TF-28-004 | [theFactory   Reader guide](engineering-drafts/README.md) | 1.0.0 | Draft | Engineering |
| TF-28-005 | [Review findings and verification queue](engineering-drafts/REVIEW.md) | 1.0.0 | Draft | Engineering |
| TF-28-006 | [Historical inventory of 363 Markdown files at `24ea79b0`](engineering-drafts/INVENTORY.md) | 1.0.0 | Draft | Engineering |
| TF-28-007 | [Contributor License Agreement (CLA)](../CLA.md) | 1.1.0 | In Review | Engineering |
| TF-28-008 | [Repository Build Map](REPOSITORY_BUILD_MAP_2026-06-13.md) | 1.0.0 | In Review | Engineering |

## Section 99

**Historical and archived documentation** · [Back to contents](#sections)

| ID | Document | Revision | Review status | Owner |
|---|---|---|---|---|
| TF-99-001 | [theFactory Completion TODO (2026-03-02)](archive/2026-03-29/historical/COMPLETION_TODO_2026-03-02.md) | 1.0.0 | Archived | Records |
| TF-99-002 | [theFactory — Updated Completion TODO](archive/2026-03-29/historical/COMPLETION_TODO_2026-03-13.md) | 1.0.0 | Archived | Records |
| TF-99-003 | [theFactory Comprehensive Application Audit (2026-03-02)](archive/2026-03-29/historical/COMPREHENSIVE_APPLICATION_AUDIT_2026-03-02.md) | 1.0.0 | Archived | Records |
| TF-99-004 | [Delivery Phase Log (2026-03-02)](archive/2026-03-29/historical/DELIVERY_PHASE_LOG_2026-03-02.md) | 1.0.0 | Archived | Records |
| TF-99-005 | [Gap Analysis](archive/2026-03-29/historical/GAP_ANALYSIS.md) | 1.0.0 | Archived | Records |
| TF-99-006 | [HGR Backend Checklist Audit](archive/2026-03-29/historical/HGR_BACKEND_CHECKLIST_AUDIT_2026-03-02.md) | 1.0.0 | Archived | Records |
| TF-99-007 | [Legacy Roadmap and Runtime Port Reconciliation (2026-03-03)](archive/2026-03-29/historical/LEGACY_ROADMAP_RECONCILIATION_2026-03-03.md) | 1.0.0 | Archived | Records |
| TF-99-008 | [Mission Flow v1.1 Canonical (2026-03-07)](archive/2026-03-29/historical/MISSION_FLOW_V1_1_CANONICAL_2026-03-07.md) | 1.0.0 | Archived | Records |
| TF-99-009 | [Mission Flow v2 Comparison Audit (2026-03-08)](archive/2026-03-29/historical/MISSION_FLOW_V2_COMPARISON_2026-03-08.md) | 1.0.0 | Archived | Records |
| TF-99-010 | [Production Phase Plan](archive/2026-03-29/historical/PRODUCTION_PHASE_PLAN.md) | 1.0.0 | Archived | Records |
| TF-99-011 | [Production Review Audit](archive/2026-03-29/historical/PRODUCTION_REVIEW_AUDIT.md) | 1.0.0 | Archived | Records |
| TF-99-012 | [UI/UX Phase Execution Log](archive/2026-03-29/historical/UI_UX_PHASE_EXECUTION_LOG_2026-03-01.md) | 1.0.0 | Archived | Records |
| TF-99-013 | [UI/UX Wireframe Gap Analysis and Frontend Master Plan](archive/2026-03-29/historical/UI_UX_WIREFRAME_FRONTEND_MASTER_PLAN.md) | 1.0.0 | Archived | Records |
| TF-99-014 | [Updated Phase Plan (2026-03-03)](archive/2026-03-29/historical/UPDATED_PHASE_PLAN_2026-03-03.md) | 1.0.0 | Archived | Records |
| TF-99-015 | [Updated TODO From Word-Doc Audit (2026-03-03)](archive/2026-03-29/historical/UPDATED_TODO_FROM_WORD_AUDIT_2026-03-03.md) | 1.0.0 | Archived | Records |
| TF-99-016 | [User Story, Journey, and Interaction Review (Production Standard)](archive/2026-03-29/historical/UX_USER_STORY_JOURNEY_INTERACTION_REVIEW_2026-03-01.md) | 1.0.0 | Archived | Records |
| TF-99-017 | [Word-Doc App Remaining Audit (Updated 2026-03-09 21:25)](archive/2026-03-29/historical/WORD_DOC_APP_REMAINING_AUDIT_2026-03-08.md) | 1.0.0 | Archived | Records |
| TF-99-018 | [Word-Doc Remaining TODO (Updated 2026-03-09)](archive/2026-03-29/historical/WORD_DOC_APP_REMAINING_TODO_2026-03-08.md) | 1.0.0 | Archived | Records |
| TF-99-019 | [Word Document Audit (2026-03-03)](archive/2026-03-29/historical/WORD_DOC_AUDIT_2026-03-03.md) | 1.0.0 | Archived | Records |
| TF-99-020 | [HOLY GRAIL REFINERY - DOCUMENTATION INDEX](archive/2026-03-29/legacy-workspace/root-legacy-documentation/00_Documentation_Index.md) | 1.0.0 | Archived | Records |
| TF-99-021 | [HOLY GRAIL REFINERY - DOCUMENTATION INDEX](archive/2026-03-29/legacy-workspace/root-legacy-documentation/00_Documentation_Index.txt.md) | 1.0.0 | Archived | Records |
| TF-99-022 | [PRODUCT REQUIREMENTS DOCUMENT (PRD)](archive/2026-03-29/legacy-workspace/root-legacy-documentation/01_Product_Requirements_Document.md) | 1.0.0 | Archived | Records |
| TF-99-023 | [TECHNICAL VISION DOCUMENT](archive/2026-03-29/legacy-workspace/root-legacy-documentation/02_Technical_Vision_Document.md) | 1.0.0 | Archived | Records |
| TF-99-024 | [MARKET & COMPETITIVE ANALYSIS](archive/2026-03-29/legacy-workspace/root-legacy-documentation/03_Market_Competitive_Analysis.md) | 1.0.0 | Archived | Records |
| TF-99-025 | [PRODUCT ROADMAP & PHASING STRATEGY](archive/2026-03-29/legacy-workspace/root-legacy-documentation/04_Product_Roadmap_Phasing_Strategy.md) | 1.0.0 | Archived | Records |
| TF-99-026 | [SYSTEM ARCHITECTURE DOCUMENT (SAD)](archive/2026-03-29/legacy-workspace/root-legacy-documentation/05_System_Architecture_Document.md) | 1.0.0 | Archived | Records |
| TF-99-027 | [AGENT ARCHITECTURE SPECIFICATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/06_Agent_Architecture_Specification.md) | 1.0.0 | Archived | Records |
| TF-99-028 | [COMMUNICATION PROTOCOL SPECIFICATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/07_Communication_Protocol_Specification.md) | 1.0.0 | Archived | Records |
| TF-99-029 | [DATA ARCHITECTURE DOCUMENT](archive/2026-03-29/legacy-workspace/root-legacy-documentation/08_Data_Architecture_Document.md) | 1.0.0 | Archived | Records |
| TF-99-030 | [REFINED-IR SPECIFICATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/09_Refined_IR_Specification.md) | 1.0.0 | Archived | Records |
| TF-99-031 | [POD A: DYNAMIC LANGUAGES SPECIFICATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/10_Pod_A_Dynamic_Languages_Specification.md) | 1.0.0 | Archived | Records |
| TF-99-032 | [POD B: SYSTEMS LANGUAGES SPECIFICATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/11_Pod_B_Systems_Specification.md) | 1.0.0 | Archived | Records |
| TF-99-033 | [POD C: ENTERPRISE LANGUAGES SPECIFICATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/12_Pod_C_Enterprise_Specification.md) | 1.0.0 | Archived | Records |
| TF-99-034 | [POD D: MATHEMATICAL LANGUAGES SPECIFICATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/13_Pod_D_Mathematical_Languages_Specification.md) | 1.0.0 | Archived | Records |
| TF-99-035 | [WORKFLOW & ORCHESTRATION DESIGN](archive/2026-03-29/legacy-workspace/root-legacy-documentation/14_Workflow_Orchestration_Design.md) | 1.0.0 | Archived | Records |
| TF-99-036 | [MISSION CONTROL UI SPECIFICATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/15_Mission_Control_UI_Specification.md) | 1.0.0 | Archived | Records |
| TF-99-037 | [DEVELOPMENT ENVIRONMENT SETUP](archive/2026-03-29/legacy-workspace/root-legacy-documentation/16_Development_Environment_Setup.md) | 1.0.0 | Archived | Records |
| TF-99-038 | [DOCKER CONTAINERIZATION GUIDE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/17_Docker_Containerization_Guide.md) | 1.0.0 | Archived | Records |
| TF-99-039 | [LOCAL INFRASTRUCTURE CONFIGURATION (AW1)](archive/2026-03-29/legacy-workspace/root-legacy-documentation/18_Local_Infrastructure_Configuration_AW1.md) | 1.0.0 | Archived | Records |
| TF-99-040 | [DOCUMENT 19: AGENT BASE CLASSES & TEMPLATES](archive/2026-03-29/legacy-workspace/root-legacy-documentation/19_Agent_Base_Classes_Templates.md) | 1.0.0 | Archived | Records |
| TF-99-041 | [DOCUMENT 20: SEMANTIC BUS IMPLEMENTATION GUIDE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/20_Semantic_Bus_Implementation_Guide.md) | 1.0.0 | Archived | Records |
| TF-99-042 | [DOCUMENT 21: DATABASE SETUP & SCHEMAS](archive/2026-03-29/legacy-workspace/root-legacy-documentation/21_Database_Setup_and_Schemas.md) | 1.0.0 | Archived | Records |
| TF-99-043 | [DOCUMENT 22: API LAYER DESIGN & IMPLEMENTATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/22_API_Layer_Design_Implementation.md) | 1.0.0 | Archived | Records |
| TF-99-044 | [DOCUMENT 23: TESTING FRAMEWORK & QUALITY ASSURANCE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/23_Testing_Framework_Quality_Assurance.md) | 1.0.0 | Archived | Records |
| TF-99-045 | [DOCUMENT 24: CI/CD PIPELINE CONFIGURATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/24_CICD_Pipeline_Configuration.md) | 1.0.0 | Archived | Records |
| TF-99-046 | [DOCUMENT 25: MONITORING & OBSERVABILITY IMPLEMENTATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/25_Monitoring_Observability_Implementation.md) | 1.0.0 | Archived | Records |
| TF-99-047 | [DOCUMENT 26: SECURITY IMPLEMENTATION & HARDENING](archive/2026-03-29/legacy-workspace/root-legacy-documentation/26_Security_Implementation_Hardening.md) | 1.0.0 | Archived | Records |
| TF-99-048 | [DOCUMENT 27: AGENT DEPLOYMENT & OPERATIONS GUIDE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/27_Agent_Deployment_Operations_Guide.md) | 1.0.0 | Archived | Records |
| TF-99-049 | [DOCUMENT 28: DEVELOPMENT WORKFLOW & BEST PRACTICES](archive/2026-03-29/legacy-workspace/root-legacy-documentation/28_Development_Workflow_Best_Practices.md) | 1.0.0 | Archived | Records |
| TF-99-050 | [DOCUMENT 29: KNOWLEDGE LAKE IMPLEMENTATION GUIDE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/29_Knowledge_Lake_Implementation_Guide.md) | 1.0.0 | Archived | Records |
| TF-99-051 | [DOCUMENT 30: LOGICNODE REGISTRY IMPLEMENTATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/30_LogicNode_Registry_Implementation.md) | 1.0.0 | Archived | Records |
| TF-99-052 | [DOCUMENT 31: AGENT COMMUNICATION PATTERNS](archive/2026-03-29/legacy-workspace/root-legacy-documentation/31_Agent_Communication_Patterns.md) | 1.0.0 | Archived | Records |
| TF-99-053 | [DOCUMENT 32: PRODUCTION DEPLOYMENT GUIDE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/32_Production_Deployment_Guide.md) | 1.0.0 | Archived | Records |
| TF-99-054 | [DOCUMENT 33: SYSTEM MAINTENANCE PROCEDURES](archive/2026-03-29/legacy-workspace/root-legacy-documentation/33_System_Maintenance_Procedures.md) | 1.0.0 | Archived | Records |
| TF-99-055 | [DOCUMENT 34: BACKUP & RECOVERY OPERATIONS](archive/2026-03-29/legacy-workspace/root-legacy-documentation/34_Backup_Recovery_Operations.md) | 1.0.0 | Archived | Records |
| TF-99-056 | [DOCUMENT 35: SCALING & PERFORMANCE TUNING](archive/2026-03-29/legacy-workspace/root-legacy-documentation/35_Scaling_Performance_Tuning.md) | 1.0.0 | Archived | Records |
| TF-99-057 | [DOCUMENT 36: INCIDENT RESPONSE PLAYBOOK](archive/2026-03-29/legacy-workspace/root-legacy-documentation/36_Incident_Response_Playbook.md) | 1.0.0 | Archived | Records |
| TF-99-058 | [DOCUMENT 37: SYSTEM MONITORING DASHBOARD CONFIGURATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/37_System_Monitoring_Dashboard_Configuration.md) | 1.0.0 | Archived | Records |
| TF-99-059 | [DOCUMENT 38: LOG AGGREGATION & ANALYSIS SETUP](archive/2026-03-29/legacy-workspace/root-legacy-documentation/38_Log_Aggregation_Analysis_Setup.md) | 1.0.0 | Archived | Records |
| TF-99-060 | [DOCUMENT 39: ALERTING & NOTIFICATION SYSTEM](archive/2026-03-29/legacy-workspace/root-legacy-documentation/39_Alerting_Notification_System.md) | 1.0.0 | Archived | Records |
| TF-99-061 | [DOCUMENT 40: DISASTER RECOVERY TESTING PROCEDURES](archive/2026-03-29/legacy-workspace/root-legacy-documentation/40_Disaster_Recovery_Testing_Procedures.md) | 1.0.0 | Archived | Records |
| TF-99-062 | [DOCUMENT 41: UNIT TESTING STANDARDS & IMPLEMENTATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/41_Unit_Testing_Standards_Implementation.md) | 1.0.0 | Archived | Records |
| TF-99-063 | [DOCUMENT 42: INTEGRATION TESTING FRAMEWORK](archive/2026-03-29/legacy-workspace/root-legacy-documentation/42_Integration_Testing_Framework.md) | 1.0.0 | Archived | Records |
| TF-99-064 | [DOCUMENT 43: END-TO-END TESTING SCENARIOS](archive/2026-03-29/legacy-workspace/root-legacy-documentation/43_End_to_End_Testing_Scenarios.md) | 1.0.0 | Archived | Records |
| TF-99-065 | [DOCUMENT 44: PERFORMANCE TESTING & BENCHMARKING](archive/2026-03-29/legacy-workspace/root-legacy-documentation/44_Performance_Testing_Benchmarking.md) | 1.0.0 | Archived | Records |
| TF-99-066 | [DOCUMENT 45: LOAD TESTING & STRESS TESTING](archive/2026-03-29/legacy-workspace/root-legacy-documentation/45_Load_Testing_Stress_Testing.md) | 1.0.0 | Archived | Records |
| TF-99-067 | [DOCUMENT 46: SECURITY TESTING & VULNERABILITY ASSESSMENT](archive/2026-03-29/legacy-workspace/root-legacy-documentation/46_Security_Testing_Vulnerability_Assessment.md) | 1.0.0 | Archived | Records |
| TF-99-068 | [DOCUMENT 47: AUDIT AGENT TESTING PROCEDURES](archive/2026-03-29/legacy-workspace/root-legacy-documentation/47_Audit_Agent_Testing_Procedures.md) | 1.0.0 | Archived | Records |
| TF-99-069 | [DOCUMENT 48: TEST DATA MANAGEMENT & SEEDING](archive/2026-03-29/legacy-workspace/root-legacy-documentation/48_Test_Data_Management_Seeding.md) | 1.0.0 | Archived | Records |
| TF-99-070 | [DOCUMENT 49: REGRESSION TESTING STRATEGY](archive/2026-03-29/legacy-workspace/root-legacy-documentation/49_Regression_Testing_Strategy.md) | 1.0.0 | Archived | Records |
| TF-99-071 | [DOCUMENT 50: CONTINUOUS TESTING STRATEGY](archive/2026-03-29/legacy-workspace/root-legacy-documentation/50_Continuous_Testing_Strategy.md) | 1.0.0 | Archived | Records |
| TF-99-072 | [DOCUMENT 51: DEVELOPER ONBOARDING GUIDE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/51_Developer_Onboarding_Guide.md) | 1.0.0 | Archived | Records |
| TF-99-073 | [DOCUMENT 52: API DOCUMENTATION & REFERENCE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/52_API_Documentation_Reference.md) | 1.0.0 | Archived | Records |
| TF-99-074 | [DOCUMENT 53: AGENT DEVELOPMENT GUIDE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/53_Agent_Development_Guide.md) | 1.0.0 | Archived | Records |
| TF-99-075 | [DOCUMENT 54: PROTOCOL EXTENSION GUIDE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/54_Protocol_Extension_Guide.md) | 1.0.0 | Archived | Records |
| TF-99-076 | [DOCUMENT 55: GLOSSARY & TERMINOLOGY REFERENCE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/55_Glossary_Terminology_Reference.md) | 1.0.0 | Archived | Records |
| TF-99-077 | [DOCUMENT 56: ARCHITECTURE DECISION RECORDS (ADRs)](archive/2026-03-29/legacy-workspace/root-legacy-documentation/56_Architecture_Decision_Records_ADRs.md) | 1.0.0 | Archived | Records |
| TF-99-078 | [DOCUMENT 57: FAQ DOCUMENT](archive/2026-03-29/legacy-workspace/root-legacy-documentation/57_FAQ_Document.md) | 1.0.0 | Archived | Records |
| TF-99-079 | [DOCUMENT 58: CHANGELOG & RELEASE NOTES](archive/2026-03-29/legacy-workspace/root-legacy-documentation/58_Changelog_Release_Notes.md) | 1.0.0 | Archived | Records |
| TF-99-080 | [DOCUMENT 59: USER GUIDE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/59_User_Guide.md) | 1.0.0 | Archived | Records |
| TF-99-081 | [DOCUMENT 60: SYSTEM ADMINISTRATOR GUIDE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/60_System_Administrator_Guide.md) | 1.0.0 | Archived | Records |
| TF-99-082 | [DOCUMENT 61: USER STORIES & USE CASES](archive/2026-03-29/legacy-workspace/root-legacy-documentation/61_User_Stories_Use_Cases.md) | 1.0.0 | Archived | Records |
| TF-99-083 | [DOCUMENT 62: USER INTERACTION GUIDE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/62_User_Interaction_Guide.md) | 1.0.0 | Archived | Records |
| TF-99-084 | [DOCUMENT 63: GRAPHICS, VISUAL DESIGN & STYLE GUIDE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/63_Graphics_Visual_Design_Style_Guide.md) | 1.0.0 | Archived | Records |
| TF-99-085 | [USER-FACING IDE INTERFACE SPECIFICATION](archive/2026-03-29/legacy-workspace/root-legacy-documentation/64_User_Facing_IDE_Interface_Specification.md) | 1.0.0 | Archived | Records |
| TF-99-086 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-C-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-087 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-CPP-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-088 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-CS-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-089 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-GO-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-090 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-JAVA-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-091 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-PHP-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-092 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-RUBY-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-093 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-RUST-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-094 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-SCALA-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-095 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-ZIG-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-096 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/AUDIT-CORRECTNESS-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-097 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/AUDIT-LEAD-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-098 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/AUDIT-PERF-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-099 | [Language Agent Profiles - Batch Creation](archive/2026-03-29/legacy-workspace/root-legacy-documentation/LANGUAGE_AGENTS_BATCH.md) | 1.0.0 | Archived | Records |
| TF-99-100 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/MANAGER-POD-B-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-101 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/MANAGER-POD-C-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-102 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/MANAGER-POD-D-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-103 | [Holy Grail Refinery - Agent Profile Completion Status](archive/2026-03-29/legacy-workspace/root-legacy-documentation/PROFILE_COMPLETION_STATUS.md) | 1.0.0 | Archived | Records |
| TF-99-104 | [PART 8: PROFESSIONAL GROUNDING & CREDENTIALS](archive/2026-03-29/legacy-workspace/root-legacy-documentation/Part_8_Professional_Grounding_Reference.md) | 1.0.0 | Archived | Records |
| TF-99-105 | [⚠️ Historical design corpus — superseded in part (Feb–Mar 2026)](archive/2026-03-29/legacy-workspace/root-legacy-documentation/README.md) | 1.0.0 | Archived | Records |
| TF-99-106 | [HOLY GRAIL REFINERY - COMPLETE AGENT PROFILE](archive/2026-03-29/legacy-workspace/root-legacy-documentation/SUPPORT-DEVOPS-001_Complete_Profile.md) | 1.0.0 | Archived | Records |
| TF-99-107 | [Pod D: Mathematical Pod - Complete Specification](archive/2026-03-29/legacy-workspace/root-legacy-documentation/pod_d_mathematical_spec.md) | 1.0.0 | Archived | Records |
| TF-99-108 | [Holy Grail Refinery - Agent Profile Creation Summary](archive/2026-03-29/legacy-workspace/root-legacy-documentation/profile_creation_summary.md) | 1.0.0 | Archived | Records |
| TF-99-109 | [Protocol Alpha: Directive Protocol](archive/2026-03-29/legacy-workspace/root-legacy-documentation/protocol_alpha_directive.md) | 1.0.0 | Archived | Records |
| TF-99-110 | [Protocol Beta: Production Protocol](archive/2026-03-29/legacy-workspace/root-legacy-documentation/protocol_beta_production.md) | 1.0.0 | Archived | Records |
| TF-99-111 | [Protocols Delta & Sigma](archive/2026-03-29/legacy-workspace/root-legacy-documentation/protocol_delta_sigma_audit_knowledge.md) | 1.0.0 | Archived | Records |
| TF-99-112 | [Protocols Omega & Rho](archive/2026-03-29/legacy-workspace/root-legacy-documentation/protocol_omega_rho_user_traffic.md) | 1.0.0 | Archived | Records |
| TF-99-113 | [Unified Logic Refinery (ULR) — Single Blueprint](archive/2026-03-29/legacy-workspace/root-legacy-documentation/unified-logic-refinery-blueprint-single/unified-logic-refinery-starter/BLUEPRINT.md) | 1.0.0 | Archived | Records |
| TF-99-114 | [Blueprint Spec (Deprecated)](archive/2026-03-29/legacy-workspace/root-legacy-documentation/unified-logic-refinery-blueprint-single/unified-logic-refinery-starter/BLUEPRINT_SPEC.md) | 1.0.0 | Archived | Records |
| TF-99-115 | [Unified Logic Refinery — Starter Repo](archive/2026-03-29/legacy-workspace/root-legacy-documentation/unified-logic-refinery-blueprint-single/unified-logic-refinery-starter/README.md) | 1.0.0 | Archived | Records |
| TF-99-116 | [BLUEPRINT_SPEC.md](archive/2026-03-29/legacy-workspace/root-legacy-documentation/unified-logic-refinery-starter/unified-logic-refinery-starter/BLUEPRINT_SPEC.md) | 1.0.0 | Archived | Records |
| TF-99-117 | [Unified Logic Refinery — Starter Repo](archive/2026-03-29/legacy-workspace/root-legacy-documentation/unified-logic-refinery-starter/unified-logic-refinery-starter/README.md) | 1.0.0 | Archived | Records |
| TF-99-118 | [Section](archive/2026-03-29/legacy-workspace/tmp_docs/HGR_Backend_Checklist_v3_Final.docx.md) | 1.0.0 | Archived | Records |
| TF-99-119 | [CORRECT exception pattern](archive/2026-03-29/legacy-workspace/tmp_docs/HolyGrail_Development_Standards.docx.md) | 1.0.0 | Archived | Records |
| TF-99-120 | [Agents Typical](archive/2026-03-29/legacy-workspace/tmp_docs/HolyGrail_Frontend_Design_3.docx.md) | 1.0.0 | Archived | Records |
| TF-99-121 | [HolyGrail_Production_Review_Checklist.docx](archive/2026-03-29/legacy-workspace/tmp_docs/HolyGrail_Production_Review_Checklist.docx.md) | 1.0.0 | Archived | Records |
| TF-99-122 | [HolyGrail_Style_Guide.docx](archive/2026-03-29/legacy-workspace/tmp_docs/HolyGrail_Style_Guide.docx.md) | 1.0.0 | Archived | Records |
| TF-99-123 | [Phase 25 — Prompt Versioning and AI Safety Governance](archive/2026-05-22/Phase_25_completion_summary.md) | 1.0.0 | Archived | Records |
| TF-99-124 | [Phase 26 — Production Hardening and Release Gate](archive/2026-05-22/Phase_26_completion_summary.md) | 1.0.0 | Archived | Records |
| TF-99-125 | [Phase 27 — Mission Control Convergence and Final Release Qualification](archive/2026-05-22/Phase_27_completion_summary.md) | 1.0.0 | Archived | Records |
| TF-99-126 | [Archive — 2026-05-22](archive/2026-05-22/README.md) | 1.0.0 | Archived | Records |
| TF-99-127 | [BLUEPRINT_SPEC.md](archive/2026-06-12/BLUEPRINT_SPEC.md) | 1.0.0 | Archived | Records |
| TF-99-128 | [theFactory / Holy Grail Refinery](archive/2026-06-12/Debugging_Error_Sweep_Plan.md) | 1.0.0 | Archived | Records |
| TF-99-129 | [Frontend Updates — Phases 15–27](archive/2026-06-12/Frontend_Phase_Updates.md) | 1.0.0 | Archived | Records |
| TF-99-130 | [theFactory / Holy Grail Refinery](archive/2026-06-12/HGR_Gap_Report_1.md) | 1.0.0 | Archived | Records |
| TF-99-131 | [theFactory / Holy Grail Refinery](archive/2026-06-12/HGR_Phased_Build_Plan.md) | 1.0.0 | Archived | Records |
| TF-99-132 | [theFactory / Holy Grail Refinery](archive/2026-06-12/HGR_Phased_Build_Plan_1.md) | 1.0.0 | Archived | Records |
| TF-99-133 | [Phase 1 - Model Governance and Live LLM Validation](archive/2026-06-12/Phase_01_Fix_Model_Layer.md) | 1.0.0 | Archived | Records |
| TF-99-134 | [Phase 2 - Durable Mission Contract](archive/2026-06-12/Phase_02_CEO_Contract.md) | 1.0.0 | Archived | Records |
| TF-99-135 | [Phase 3 - First Generated Output Artifact](archive/2026-06-12/Phase_03_Specialist_Codegen.md) | 1.0.0 | Archived | Records |
| TF-99-136 | [Phase 3 — PM Agent Cognition Hardening](archive/2026-06-12/Phase_03_to_07_Intelligence_Layer.md) | 1.0.0 | Archived | Records |
| TF-99-137 | [Phase 4 - PM Feature Contract and Mission Charter](archive/2026-06-12/Phase_04_PM_Cognition.md) | 1.0.0 | Archived | Records |
| TF-99-138 | [Phases 8–11 — Full Smelt-Cycle](archive/2026-06-12/Phase_08_to_11_Smelt_Cycle.md) | 1.0.0 | Archived | Records |
| TF-99-139 | [Phase 12 - Equivalence Verification Harness](archive/2026-06-12/Phase_12_Equivalence_Verification_Harness.md) | 1.0.0 | Archived | Records |
| TF-99-140 | [Phases 12–18 — Quality, Trust, and Production Operations](archive/2026-06-12/Phase_12_to_18_Quality_Production.md) | 1.0.0 | Archived | Records |
| TF-99-141 | [Phase 13 - Security and Compliance Agents](archive/2026-06-12/Phase_13_Security_Compliance_Agents.md) | 1.0.0 | Archived | Records |
| TF-99-142 | [Phase 14 - Dependency Absorption Engine](archive/2026-06-12/Phase_14_Dependency_Absorption_Engine.md) | 1.0.0 | Archived | Records |
| TF-99-143 | [Phase 15 — Token and Cost Ledger (UPDATED)](archive/2026-06-12/Phase_15_Token_Cost_Ledger.md) | 1.0.0 | Archived | Records |
| TF-99-144 | [Phase 16 - Knowledge Lake Embeddings and Auto-Refresh](archive/2026-06-12/Phase_16_Knowledge_Lake_Embeddings.md) | 1.0.0 | Archived | Records |
| TF-99-145 | [Phase 17 - DR Evidence and Release Hardening](archive/2026-06-12/Phase_17_DR_Release_Hardening.md) | 1.0.0 | Archived | Records |
| TF-99-146 | [Phase 18 - Reproducible Demo Missions and Launch Docs](archive/2026-06-12/Phase_18_Reproducible_Demo_Missions.md) | 1.0.0 | Archived | Records |
| TF-99-147 | [Phase 19 — Agent Prompt Intelligence and PM Interview Loop](archive/2026-06-12/Phase_19_Agent_Prompt_Intelligence.md) | 1.0.0 | Archived | Records |
| TF-99-148 | [Phase 20 — CEO and Support Agent Workflow Depth](archive/2026-06-12/Phase_20_CEO_and_Support_Agent_Workflows.md) | 1.0.0 | Archived | Records |
| TF-99-149 | [Phase 21 — Pod Agent Workflow Depth](archive/2026-06-12/Phase_21_Pod_Agent_Workflow_Depth.md) | 1.0.0 | Archived | Records |
| TF-99-150 | [Phase 22 — Runtime QC: TESTDATA and RQCA Agent Activation](archive/2026-06-12/Phase_22_Runtime_QC_TESTDATA_RQCA.md) | 1.0.0 | Archived | Records |
| TF-99-151 | [Phase 23 — DEPABS Execution: Absorption with Modified Artifacts](archive/2026-06-12/Phase_23_DEPABS_Execution.md) | 1.0.0 | Archived | Records |
| TF-99-152 | [Phase 24 — PORT Mission Cross-Pod Coordination](archive/2026-06-12/Phase_24_PORT_Cross_Pod.md) | 1.0.0 | Archived | Records |
| TF-99-153 | [Phase 25 — Prompt Versioning and AI Safety Governance](archive/2026-06-12/Phase_25_Prompt_Versioning_AI_Safety.md) | 1.0.0 | Archived | Records |
| TF-99-154 | [Phase 26 — Production Hardening and Release Gate](archive/2026-06-12/Phase_26_Production_Hardening.md) | 1.0.0 | Archived | Records |
| TF-99-155 | [Phase 27 — Mission Control Convergence and Final Release Qualification](archive/2026-06-12/Phase_27_Mission_Control_Convergence.md) | 1.0.0 | Archived | Records |
| TF-99-156 | [theFactory / Holy Grail Refinery](archive/2026-06-12/QC_Master_Checklist.md) | 1.0.0 | Archived | Records |
| TF-99-157 | [Python AST vs Regex Extractor Comparison](archive/2026-06-12/ast-vs-regex-comparison-2026-04-14.md) | 1.0.0 | Archived | Records |
| TF-99-158 | [Codex Baseline Findings — theFactory](archive/2026-06-12/codex-baseline-findings-2026-04-14.md) | 1.0.0 | Archived | Records |
| TF-99-159 | [End-to-End Review — theFactory](archive/2026-06-12/end-to-end-review-2026-04-15.md) | 1.0.0 | Archived | Records |
| TF-99-160 | [theFactory — Fix Plan](archive/2026-06-12/fix_plan_2026-05-22.md) | 1.0.0 | Archived | Records |
| TF-99-161 | [Mission Control — UI/UX Update Plan (Validated)](archive/2026-06-12/mission-control-ui-ux-update-plan-2026-05-22.md) | 1.0.0 | Archived | Records |
| TF-99-162 | [theFactory — Validated Phased Update Plan](archive/2026-06-12/phased-update-plan-validated-2026-04-14.md) | 1.0.0 | Archived | Records |
| TF-99-163 | [Production Remediation Plan — 2026-04-17](archive/2026-06-12/production-remediation-plan-2026-04-17.md) | 1.0.0 | Archived | Records |
| TF-99-164 | [theFactory — Production Code Review](archive/2026-06-12/production_code_review_2026-05-22.md) | 1.0.0 | Archived | Records |
| TF-99-165 | [Review TODO and Recommended Action Plan — 2026-04-15](archive/2026-06-12/review-todo-action-plan-2026-04-15.md) | 1.0.0 | Archived | Records |
| TF-99-166 | [Long-Duration Reliability Qualification](archive/2026-06-13/LONG_DURATION_RELIABILITY_QUALIFICATION.md) | 1.0.0 | Archived | Records |
| TF-99-167 | [theFactory — Phased Update Plan](archive/2026-06-13/PHASED_UPDATE_PLAN.md) | 1.0.0 | Archived | Records |
| TF-99-168 | [Release Completion Plan](archive/2026-06-13/RELEASE_COMPLETION_PLAN.md) | 1.0.0 | Archived | Records |
| TF-99-169 | [Repository Build Map](archive/2026-06-13/REPOSITORY_BUILD_MAP_2026-03-29.md) | 1.0.0 | Archived | Records |
| TF-99-170 | [Build Roadmap](archive/2026-06-13/ROADMAP.md) | 1.0.0 | Archived | Records |
| TF-99-171 | [Smelt-Cycle Runtime Mapping (2026-03-04)](archive/2026-06-13/SMELT_CYCLE_RUNTIME_MAPPING_2026-03-04.md) | 1.0.0 | Archived | Records |
| TF-99-172 | [theFactory — Sprint Backlog](archive/2026-06-13/SPRINT_BACKLOG.md) | 1.0.0 | Archived | Records |
| TF-99-173 | [Microsoft Enterprise Standard API Specification — theFactory / HGR](archive/2026-06-27/API_SPECIFICATION_GUIDE.md) | 1.0.0 | Archived | Records |
| TF-99-174 | [Legacy Profile ID Mapping Index](archive/2026-06-27/LEGACY_PROFILE_ID_MAPPING_INDEX.md) | 1.0.0 | Archived | Records |
| TF-99-175 | [Microsoft Enterprise Operations & Disaster Recovery Playbook — theFactory / HGR](archive/2026-06-27/OPERATIONS_DR_PLAYBOOK.md) | 1.0.0 | Archived | Records |
| TF-99-176 | [2026-06-27 Archive](archive/2026-06-27/README.md) | 1.0.0 | Archived | Records |
| TF-99-177 | [Agent Protocol Bus and Data Systems Plan](archive/2026-07-03/AGENT_PROTOCOL_BUS_DATA_SYSTEMS_PLAN.md) | 1.0.0 | Archived | Records |
| TF-99-178 | [theFactory â Production Audit Master Plan](archive/2026-07-03/AUDIT_PLAN.md) | 1.0.0 | Archived | Records |
| TF-99-179 | [CURRENT_TODO.md Older History (archived 2026-07-03)](archive/2026-07-03/CURRENT_TODO_OLDER_HISTORY.md) | 1.0.0 | Archived | Records |
| TF-99-180 | [First Full System Run — Findings and Recommendations (2026-06-30)](archive/2026-07-03/FIRST_FULL_SYSTEM_RUN_FINDINGS_2026-06-30.md) | 1.0.0 | Archived | Records |
| TF-99-181 | [HANDOFF_CURRENT.md Older History (archived 2026-07-03)](archive/2026-07-03/HANDOFF_CURRENT_OLDER_HISTORY.md) | 1.0.0 | Archived | Records |
| TF-99-182 | [Mission Tests Session Log — 2026-06-30 / 2026-07-01](archive/2026-07-03/MISSION_TESTS_SESSION_LOG_2026-06-30.md) | 1.0.0 | Archived | Records |
| TF-99-183 | [Protocol Bus Lane Activation Plan](archive/2026-07-03/PROTOCOL_BUS_LANE_ACTIVATION_PLAN.md) | 1.0.0 | Archived | Records |
| TF-99-184 | [Protocol Bus Mission Battery Plan](archive/2026-07-03/PROTOCOL_BUS_MISSION_BATTERY_PLAN.md) | 1.0.0 | Archived | Records |
| TF-99-185 | [2026-07-03 Archive](archive/2026-07-03/README.md) | 1.0.0 | Archived | Records |
| TF-99-186 | [Stack Remediation Plan — 2026-07-01](archive/2026-07-03/STACK_REMEDIATION_PLAN_2026-07-01.md) | 1.0.0 | Archived | Records |
| TF-99-187 | [Update Plan: Verification & Reporting Hardening](archive/2026-07-03/UPDATE_PLAN_VERIFICATION_HARDENING_2026-06-29.md) | 1.0.0 | Archived | Records |
| TF-99-188 | [Next-Phase Plan for Gemini: Make Brownfield Work Real — 2026-11-13](archive/2026-11-13/GEMINI_NEXT_PHASE_PLAN_2026-11-13.md) | 1.0.0 | Archived | Records |
| TF-99-189 | [Code Review Findings for Gemini — 2026-11-13](archive/2026-11-13/GEMINI_REVIEW_FINDINGS_2026-11-13.md) | 1.0.0 | Archived | Records |
| TF-99-190 | [Documentation Archive](archive/README.md) | 1.0.0 | Archived | Records |
| TF-99-191 | [100% Completion Execution Plan — `theFactory` (Code-Validated)](archive/plans/COMPLETION_PLAN_2026-10-26.md) | 1.0.0 | Archived | Records |
| TF-99-192 | [Full-Application Remediation Plan (2026-07-05)](archive/plans/FULL_APP_REMEDIATION_PLAN_2026-07-05.md) | 1.0.0 | Archived | Records |
| TF-99-193 | [PM-led SOW Factory Plan](archive/plans/PM_SOW_FACTORY_PLAN_2026-08-17.md) | 1.0.0 | Archived | Records |
| TF-99-194 | [Production Completion Plan — theFactory](archive/plans/PRODUCTION_COMPLETION_PLAN.md) | 1.0.0 | Archived | Records |
| TF-99-195 | [Stuck missions: what is actually wrong and what to do](archive/plans/STUCK_MISSIONS_PLAN_2026-08-27.md) | 1.0.0 | Archived | Records |
