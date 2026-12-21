# How a mission reaches delivery

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Technical evaluators, architects and operators

[Document ID TF-04-006](../MASTER_INDEX.md#section-04)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

## Follow one request

A user asking for a port makes two separate decisions. The repository review fixes which source material is in scope. The statement of work fixes what change to attempt. The [operator walkthrough](OPERATE.md) illustrates both approvals. In a new project only the second decision applies.

```mermaid
flowchart TD
  UI["Mission Control"] --> PM["Gateway and PM contract"]
  PM --> Consent{"Operator accepts scope?"}
  Consent -->|Revise| UI
  Consent -->|Yes| O["Orchestrator"]
  O --> W["Selected roles and workspace"]
  W --> Q["Runtime and delivery checks"]
  Q -->|Blocked| B["Inspect evidence and cost"]
  B -->|Authorized retry| O
  Q -->|Required checks pass| D["Export and independent review"]
```

This is a decision diagram. Individual phases and conditional checks are in the [lifecycle](../../services/orchestrator/orchestrator/mission_flow_v2/lifecycle.py).

| Decision | Implementation | Evidence to inspect |
|---|---|---|
| What did the operator request? | [PM endpoint](../../services/orchestrator/orchestrator/routes/internal.py) and [intake](../../services/orchestrator/orchestrator/mission_flow_v2/phases_intake.py) | Approved contract, selected paths, explicit exclusions |
| Who builds it? | [Pod and specialist assignment](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py), [slice execution](../../services/orchestrator/orchestrator/sliced_execution.py) | Assigned language, dependencies, file ownership and actual workers |
| Is another paid call warranted? | [Cost ledger](../../services/orchestrator/orchestrator/llm_cost_ledger.py) | Spend policy, reservations, completed calls and usage |
| Can it run? | [Runtime checks](../../services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py) and [sandbox boundary](../../services/orchestrator/orchestrator/sandbox_exec.py) | Runner, dependencies, executed command, diagnostics, exit status and tested revision |
| Can it be delivered? | [Delivery](../../services/orchestrator/orchestrator/mission_flow_v2/phases_delivery.py) | Required checks, equivalence scope, security report, outstanding exceptions and final files |

## Why VERIFIED can still be blocked

The lifecycle can record `MISSION_RUNTIME_QC_BLOCKED` while a mission remains in `VERIFIED`. Read the transition reason before acting. When `EVENT_DRIVEN_CONTROL_PLANE_ENABLED` is enabled, the Delta audit gate also requires a consumed passing verdict. A missing verdict blocks that gate. When disabled, this particular gate returns success without requiring the event. Consult the [protocol contract](../PROTOCOL_ENVELOPES.md) before interpreting events.

For a dependency error, separate three questions. Did the project declare the package? Did the [provisioner](../../services/orchestrator/orchestrator/dependency_provisioner.py) make it available in the target environment? Did the test actually load it? Preserve the first diagnostic and checked revision. A model response or a partial repair is insufficient evidence of delivery.

## Where data goes

| Store | Writer and reader to inspect | If the view is missing or stale |
|---|---|---|
| [PostgreSQL](../../services/orchestrator/orchestrator/storage_missions.py) | Mission persistence and state retrieval | Compare the mission ID and persisted state before resubmitting. |
| [Redis](../PROTOCOL_ENVELOPES.md) | Intake, protocol publishers and consumers | Check consumer progress and event correlation before replay. |
| [Qdrant](../../services/orchestrator/orchestrator/qdrant_store.py) | Knowledge upsert and mission-scoped listing | Compare a known record with the source index. |
| [Milvus](../../services/orchestrator/orchestrator/milvus_store.py) | Knowledge upsert, listing and search | Confirm expected records exist and a relevant query retrieves them. |
| [Neo4j](../../services/orchestrator/orchestrator/neo4j_store.py) | Knowledge, audit and LogicNode writes, mission graph retrieval | Check the graph for the specific mission before relying on it for planning. |
| [SeaweedFS via S3](../../services/orchestrator/orchestrator/object_store.py) | Object and audit writers, retrieval by key | Confirm the referenced object can be retrieved and matches its expected content. |

These are adapter capabilities. They do not establish that each adapter was enabled, read or written on a given mission. Review the [Knowledge Lake](../../services/orchestrator/orchestrator/knowledge_lake.py), [storage design](../STORAGE_LAYER.md) and [incident runbook](../runbooks/optional_data_plane_incident_runbook.md) together. Retention periods, authoritative backup sets and restore behavior for each installation require separate verification.

## Deployment boundary

See [security architecture](SECURITY_ARCHITECTURE.md) for the Docker proxy, operator access and credential lifetime. Use [data flows](DATA_FLOWS.md) to reconcile source, retained records and the exported archive.

The Electron shell and browser UI are operator entry points. The service stack handles orchestration and persistence. The sandbox runner executes generated programs separately. Check [Compose](../../deploy/docker-compose.yaml) for published ports, mounts and service boundaries. Keep provider keys out of mission text, screenshots, support tickets and diagnostic exports.

Before claiming an offline deployment, account for provider and embedding endpoints, research, repository integrations, update checks, image pulls and dependency downloads. Require an independent network-isolated run with pre-staged dependencies. No such result is claimed here.
