# Architecture - theFactory

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Canonical
Audience: Operators, developers, maintainers and auditors

[Document ID TF-04-001](MASTER_INDEX.md#section-04)

Use this guide to trace a mission across services, locate its evidence and distinguish configured capabilities from observed activity. The [mission reference](MISSION_FLOW_V2.md) owns state transitions. The [protocol reference](PROTOCOL_ENVELOPES.md) owns envelope definitions and lane semantics. See also the [companion diagrams](ARCHITECTURE_DIAGRAMS.md).

## Table of Contents

- [System Overview](#system-overview)
- [Runtime Topology](#runtime-topology)
- [Service Responsibilities](#service-responsibilities)
- [Mission Lifecycle](#mission-lifecycle)
- [70-Agent Model](#70-agent-model)
- [Language Extraction Engine](#language-extraction-engine)
- [Data Plane](#data-plane)
- [Event Bus Architecture](#event-bus-architecture)
- [LangGraph State Machine](#langgraph-state-machine)
- [Security Architecture](#security-architecture)
- [Observability Architecture](#observability-architecture)
- [Contract Artifacts](#contract-artifacts)
- [Design Decisions (ADRs)](#design-decisions-adrs)
- [Brownfield Modernization Architecture](#brownfield-modernization-architecture)

## System Overview

theFactory turns an approved software request or a reviewed repository into a mission. Mission Control collects the requested scope and acceptance criteria. The gateway accepts the request, the orchestrator selects a target-language specialist and the application records the resulting source files, test results and delivery reports. A build can stop for clarification, insufficient budget or failed checks.

| Plane | Responsibility | Main components |
|---|---|---|
| Control | Accept, route, supervise and review work | Mission Control, API gateway, orchestrator, pod workers, audit worker, Protocol Bus MCP |
| Execution | Provision allowed dependencies and run generated code within configured limits | Dependency provisioner, sandbox runner and language-specific images |
| Data | Store mission records, events, knowledge, graphs and artifacts | PostgreSQL, Redis, Qdrant, Milvus, Neo4j and SeaweedFS |
| Observability | Inspect operations, traces, alerts and logs | Dashboard, service probes, Jaeger and optional monitoring stack |

## Runtime Topology

The [base Compose file](../deploy/docker-compose.yaml) defines the default services. The [desktop overlay](../deploy/docker-compose.installer.yaml) adjusts deployment for the packaged application. Check the effective configuration when diagnosing an installation. A host port in this reference is a base Compose default and may differ on the installed desktop.

1. An operator starts in Mission Control. For repository work, the review flow precedes PM handoff. The operator reviews the scope and statement of work before launch.
2. The API gateway handles authorization and request validation. The orchestrator consumes intake, persists mission state and prepares the work.
3. The selected manager and specialist plan the build. The orchestrator can partition work and execute independent slices in bounded waves. Shared pod workers observe state events and handle eligible extraction work.
4. The orchestration service requests sandbox execution and gathers evidence. The audit worker consumes state events. The six Protocol Bus lanes carry additional typed messages.
5. Operators follow progress and inspect reports through Mission Control. Verify the selected revision and its evidence before accepting a delivery.

The default condensed setup has four shared pod workers, A through D. The [dedicated overlay](../deploy/docker-compose.full-dedicated-agents.yaml) provides additional bindings. Count the enabled services in that deployment to determine process isolation. A role appearing in the console or sending a heartbeat does not prove that a dedicated container exists or that a provider call was made.

## Service Responsibilities

| Component | Source and default host port | Responsibilities |
|---|---|---|
| Mission Control | [Next.js app](../apps/mission-control/app/), 3100 | Operator session, intake, review approvals, mission status, artifact review, agent configuration, vault and progress via server-sent events or polling. |
| Desktop | [Electron](../apps/mission-control/electron/) | Starts packaged services, configures user-local state, prepares TLS mounts and hosts the desktop interface. |
| API gateway | [Gateway](../services/api-gateway/api_gateway/), 8100 | Validates `POST /v1/missions`, handles authentication, rate limits and idempotency, proxies operations and serves `GET /v1/stream/state`. |
| Orchestrator | [Orchestrator](../services/orchestrator/orchestrator/), 8101 | Owns mission state, role selection, specialist work, review approvals, evidence, costs, project relationships and delivery. |
| Protocol Bus MCP | [Server](../services/protocol-bus-mcp/protocol_bus/mcp_server.py), 8102 | Validates typed lane messages, checks sender identity, handles replay and deduplication, and monitors stream pressure. |
| Pod workers | [Worker](../services/pod-worker/pod_worker/main.py) | Read mission state events, apply role bindings, extract concepts and report work. |
| Audit worker | [Audit service](../services/audit-worker/) | Observes mission state and submits audit reports. Final lifecycle transitions belong to the orchestrator. |
| Dedicated agent runtime | [Agent runtime](../services/agent-runtime/) | Handles bound role activity and telemetry when deployed. |
| Sandbox execution | [Execution client](../services/orchestrator/orchestrator/sandbox_exec.py) and [sandbox images](../deploy/sandbox-images/) | Send bounded test and equivalence work to the runner. Results depend on language, image, available dependencies and checks requested. |
| Dashboard | [Dashboard](../services/dashboard/), 8180 | Provides operational views and service checks. |

## Mission Lifecycle

The **Smelt Cycle** groups the product workflow into seven stages. [Mission Flow v2](MISSION_FLOW_V2.md#phase-summary) records 11 ordinary states from queue to completion. Use the following mapping to read the product description alongside mission history. Activities may span more than one state.

| Product stage | Relevant checkpoints | What to inspect |
|---|---|---|
| INTAKE | Pre-launch review, `QUEUED`, `PM_INTAKE`, optional `CLARIFYING` | Source baseline, feature contract, approved scope and budget |
| FETCH | `FETCH` | Retrieved knowledge, snapshot, provenance and missing context |
| SMELT | `CEO_DELEGATED`, `POD_ASSIGNED`, `SPECIALIST_ASSIGNED`, `RUNNING` | Target role, generated files, slice checkpoints, partitions and usage |
| GATING | `GATING` | Available pod group standard and diagnostics |
| FUSION | `FUSION` | Master logic stream and source revision |
| SQUEEZE | Primarily `VERIFIED` before the completion transition | Equivalence, security, dependency and runtime reports, repair records and pending decisions |
| DELIVERY | Preparation at `VERIFIED`, then `COMPLETE` when allowed | Manifest, artifact digest, requirement receipts, deployment assessment and delivery summary |

A mission can remain at `VERIFIED` while a check blocks delivery. A `COMPLETE` mission can still carry advisory or unexecuted checks. Read the [completion checks and limits](MISSION_FLOW_V2.md#fusion-and-completion-checks) before treating a result as release evidence.

## 70-Agent Model

### Tier Structure

The registry describes **70 roles**. Pods A through D have 19 target-language specialists representing 20 routed language keys. JavaScript and TypeScript share one specialist. Pod E provides read-only legacy discovery.

| Group | Roles | Count |
|---|---|---|
| Interface and executive | PM and CEO | 2 |
| Support ring | 03â€“11 and 39â€“60, including standards, quality, security, deployment, design and specialist advisory work | 31 |
| Pod A | Manager, auditor, Python, JavaScript/TypeScript, Ruby and PHP | 6 |
| Pod B | Manager, auditor, C, C++, Rust, Zig and Go | 7 |
| Pod C | Manager, auditor, Java, C#, Scala and Kotlin | 6 |
| Pod D | Manager, auditor, MATLAB, R, Julia, Mathematica, Haskell and OCaml | 8 |
| Pod E | Manager, auditor and eight legacy analysts for COBOL, Fortran, VB6/VBA, Pascal/Delphi, RPG, assembly, Ada and mainframe workflows | 10 |
| **Total** | | **70** |

### Agent Runtime State Model

- [Personas](../services/orchestrator/orchestrator/agent_personas.py) define role instructions, skills, methods, tools, protocols and configuration. Persona credentials describe guidance for model behavior.
- [Role activation](../services/orchestrator/orchestrator/expanded_roles.py) selects relevant expanded roles. A single target specialist can coordinate several slices without activating every pod.
- [Heartbeat handling](../services/orchestrator/orchestrator/heartbeat_service.py) can synthesize non-pod heartbeats. Check `AGENT_AUTOFILL_NON_POD_HEARTBEATS` for the deployment. Inspect action and usage events to determine which roles worked on a mission.
- [Build tiers](../services/orchestrator/orchestrator/build_tiers.py) distinguish `prototype_mvp`, `full_v1` and `enterprise_grade`. The tier influences checks and documentation. Provider and model selection are separate configuration choices.
- [Sliced execution](../services/orchestrator/orchestrator/sliced_execution.py) groups eligible work into waves. File ownership, dependencies, the worker cap, broker throttling and available budget govern actual concurrency.

## Language Extraction Engine

[Pod worker extraction](../services/pod-worker/pod_worker/) combines pattern matching with optional syntax-tree analysis. The base Compose file enables `PYTHON_AST_EXTRACTOR_ENABLED`, `JS_AST_EXTRACTOR_ENABLED` and `JAVA_AST_EXTRACTOR_ENABLED` by default. The JavaScript path also handles TypeScript. Parser fallback and language-specific limits affect which structures are recognized. Extracted concepts and LogicNodes describe the source. Running a program against specified examples provides separate behavioral evidence.

## Data Plane

All six stores are defined in the base deployment. The four adapter flags below default to true in base Compose. Service presence, adapter configuration, successful writes and verified retrieval are different observations.

| Store | Host port | Role and verification |
|---|---|---|
| PostgreSQL | 5433 | Durable mission records, event and action history, approvals, build artifacts, usage and knowledge revisions. Start with the persisted record for a disputed state. |
| Redis | 6380 | Intake and state streams, bus messages, idempotency, rate limits and short-lived mission vault context. Confirm consumer progress separately from connectivity. |
| Qdrant | 6334 | Vector search and knowledge indexing under `QDRANT_ENABLED`. Check the intended collection and revision. |
| Milvus | 19530 | Additional vector mirror and retrieval path under `MILVUS_ENABLED`. Verify mirror status independently. |
| Neo4j | 7474 | Project and mission graph relationships under `NEO4J_ENABLED`. Check graph freshness against the mission revision. |
| SeaweedFS / S3 | 9000 | Object storage under `OBJECT_STORAGE_ENABLED`. Verify the referenced object, bucket settings and retention policy for the specific deployment. |

### Database Schema (PostgreSQL)

[Versioned migrations](../services/orchestrator/orchestrator/migrations/) define tables. Start with `missions`, `mission_state_events`, `mission_build_artifacts` and `mission_audit_reports` for a delivery investigation. `agent_action_events` records actions and `llm_usage_events` records model use. V013 and V014 add telemetry and cache fields. [V015](../services/orchestrator/orchestrator/migrations/V015_knowledge_packs.sql) introduces Knowledge Pack persistence.

The [pack routes](../services/orchestrator/orchestrator/routes/knowledge_packs.py) separate preview, staging, approval, publication and revision operations. A file in the [repository inventory](knowledge/README.md) may still be a draft. Check the active revision and mission snapshot before claiming an agent used it.

### Redis Streams

| Default stream or pattern | Purpose |
|---|---|
| `missions.intake` | Intake work for the orchestrator |
| `missions.state` | Mission events observed by pod and audit workers |
| `factory:dlq:intake-stream` | Intake dead letters |
| `protocol:{lane}:{recipient}` | Directed or broadcast Protocol Bus traffic |
| `dlq:{lane}` | Bus dead letters |

## Event Bus Architecture

The event transport references registry payloads. The Protocol Bus accepts an inline typed payload for each lane. Use the [lane and consumer table](PROTOCOL_ENVELOPES.md#5-six-protocol-lanes) for current assignments.

The default orchestrator consumer subscribes to Sigma knowledge notices, Delta audit verdicts and Rho traffic instructions. Alpha directs work, Beta reports production and Omega carries user intent and design information. Enabling `EVENT_DRIVEN_CONTROL_PLANE_ENABLED` makes a consumed passing pod verdict a completion condition. The default is false. Keep support findings separate from the pod verdict.

## LangGraph State Machine

[Engine selection](../services/orchestrator/orchestrator/lifecycle_interface.py) checks `MISSION_FLOW_V2_ENABLED` first. To select the experimental LangGraph engine, disable v2 and enable `LANGGRAPH_ENABLED`. Base Compose defaults `LANGGRAPH_CHECKPOINTER` to `none`. Verify the checkpoint backend, setup and effective `LANGGRAPH_FAIL_OPEN` value before interpreting a recovery. The compatibility engine handles the case where both engines are disabled. See [engine selection](MISSION_FLOW_V2.md#engine-selection).

## Security Architecture

### Auth Modes

The [gateway](../services/api-gateway/api_gateway/) supports `api_key`, `hybrid` and `oidc`. Review effective role configuration and route requirements. [Mission Control proxy checks](../apps/mission-control/proxy.ts) apply before application routes. Local session bypass settings require particular attention before allowing access outside a personal workstation.

### Defense Layers

- Inspect host bindings and the selected Compose overlays before exposing any endpoint. A local UI can still contact a remote model provider through backend services.
- Gateway authorization, rate limits and mission idempotency protect request handling. Protocol Bus sender checks and replay protection apply to a separate message path.
- [Mission vault handling](../shared_runtime/mission_vault.py) separates provider credentials from mission metadata. [Desktop configuration](../apps/mission-control/electron/main.ts) passes private TLS mount paths to Compose. CLI certificate defaults remain under `deploy/.local`.
- [Sandbox execution](../services/orchestrator/orchestrator/sandbox_exec.py) separates generated-code execution from dependency provisioning. Check the actual invocation, limits and mounted files when assessing isolation.
- [CI](../.github/workflows/ci.yml) defines release signing and scanning steps. Verify evidence for each release or mission artifact separately.

## Observability Architecture

Use `/health` and `/readyz` on the gateway, orchestrator and dashboard for service checks. Mission Control exposes [`/api/health`](../apps/mission-control/app/api/health/route.ts) as a local web-service probe. A successful web probe alone does not validate database writes, provider acceptance or end-to-end execution.

The [monitoring overlay](../deploy/docker-compose.monitoring.yaml) adds observability services. Correlate alerts, logs, traces, mission events and stored usage by the corresponding mission ID or trace identifier. Follow the [Protocol Bus correlation rules](PROTOCOL_ENVELOPES.md#4-correlation-replay-and-delivery) when crossing transports.

## Contract Artifacts

| Source | Purpose |
|---|---|
| [Event schema](../schemas/event.envelope.schema.json) and [topic catalog](../protocol/topics.yaml) | Mission event shape and accepted topics |
| [Protocol Bus models](../services/protocol-bus-mcp/protocol_bus/mcp_server.py) | Send requests, message envelopes and typed lane payloads |
| [LogicNode](../schemas/logicnode.schema.json), [module](../schemas/rir.module.schema.json) and [function](../schemas/rir.fn.schema.json) | Intermediate representations |
| [Gateway OpenAPI](openapi/api-gateway.v1.json) and [orchestrator OpenAPI](openapi/orchestrator.v1.json) | Exported API contracts |

## Design Decisions (ADRs)

- [Design reconciliation](ADR_DESIGN_RECONCILIATION_2026-08-01.md) covers single-specialist routing, source delivery and event-driven control.
- [Authentication decision](ADR_SECURITY_MODEL_API_KEY_VS_OIDC_2026-03-04.md) records the gateway authentication options.
- [Topology decision](ADR_35_AGENT_RUNTIME_TOPOLOGY_2026-03-04.md) explains the original condensed and dedicated deployment choices. The current role count is in the registry.

## Brownfield Modernization Architecture

[Workspace management](../services/orchestrator/orchestrator/workspace.py) isolates imported code from edits. [Repository indexing](../services/orchestrator/orchestrator/workspace_indexer.py) and [context packs](../services/orchestrator/orchestrator/context_pack.py) supply relevant source and symbol information to the specialist.

For an existing project, inspect [baseline verification](../services/orchestrator/orchestrator/baseline_verification.py) and compare the final revision against previously passing behavior. For ports, review [paired execution](../services/orchestrator/orchestrator/equivalence_execution.py) and its input coverage. [GitHub export](../services/orchestrator/orchestrator/github_pr_exporter.py) is a separate opt-in action. A source bundle can be reviewed without publishing it.
