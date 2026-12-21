# Trace source, credentials and artifacts through a mission

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: System architects, data owners and operators

[Document ID TF-14-006](../MASTER_INDEX.md#section-14)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

## Example — an imported project

An operator imports a working copy, selects a subset and requests a port. Follow the mission ID from the scope review through the downloaded files. Preserve the original project separately. Record both the source revision and the revision used for verification.

```mermaid
flowchart TD
  A["Repository copy"] --> B["Workspace and scope review"]
  B --> C["Approved statement of work"]
  C --> D["Gateway and mission intake"]
  D --> E["Orchestration and selected roles"]
  E -->|"Selected context"| F["Configured model endpoint"]
  F -->|"Generated content"| G["Mission workspace"]
  E -->|"Deterministic work"| G
  G --> H["Runtime and delivery checks"]
  H -->|"Blocked"| I["Operator decision"]
  I -->|"Approved retry"| E
  H -->|"Accepted for delivery"| J["Review and export"]
```

This diagram follows the main work product. PM planning and repository review may contact a model before final SOW approval. The approval is not a guarantee that no data has yet left the machine.

## Trace the records

| Stage | Data and reader | Verification question |
|---|---|---|
| Import | [Workspace](../../services/orchestrator/orchestrator/workspace.py) processes the archive and maintains the project copy. | Which files were imported, excluded and selected? Match the original inventory against the review. |
| Planning | [PM endpoint](../../services/orchestrator/orchestrator/routes/internal.py) prepares a feature contract and charter. [Intake](../../services/orchestrator/orchestrator/mission_flow_v2/phases_intake.py) can reuse approved scope. | Does the approved revision match the intended source and target behavior? |
| Dispatch | [Gateway](../../services/api-gateway/api_gateway/main.py) separates mission credentials. [Runtime](../../services/orchestrator/orchestrator/runtime.py) handles queued work and loads mission credentials when needed. | Can the operator trace the same mission ID without including secret values in the evidence? |
| Build | [Specialist planning](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) uses selected context, role plans and briefs. Generated files may change across attempts. | Which assignment, provider and workspace revision produced each attempt? |
| Testing | [Runtime QC](../../services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py) records test results and selected specialty reports. | Does the result cover the current artifact, real dependencies and requested behavior? |
| Delivery | [Delivery processing](../../services/orchestrator/orchestrator/mission_flow_v2/phases_delivery.py) assembles reports and conditional outputs. [Artifact route](../../services/orchestrator/orchestrator/routes/missions.py) can serve a ZIP directly from an available workspace. | Is the exported file set the same one that passed? Record the ZIP digest separately from the validator's artifact digest. |

## Credential and knowledge paths

The [mission vault](../../shared_runtime/mission_vault.py) stores mission credentials in Redis separately from the saved operator slots. The [base topology](SECURITY_ARCHITECTURE.md#transport-and-service-boundaries) uses a plaintext internal client hop to PgBouncer and verified TLS on the upstream database connection. Record those hops separately in the deployment review.

For a [Knowledge Pack](../../services/orchestrator/orchestrator/routes/knowledge_packs.py), follow the content digest from review through approval, publication and retrieval. The [pack schema](../../services/orchestrator/orchestrator/migrations/V015_knowledge_packs.sql) records ingestion state. Compare the approved revision with a retrieved sample. A [repository draft](../knowledge/README.md) can exist without appearing in any active index. Verify outbound embedding policy before indexing private material.

## Storage and recovery inventory

The [storage guide](../STORAGE_LAYER.md) provides broader context. The table separates important records from derived views. A healthy adapter alone cannot establish that a particular mission used it.

| Store | Data to account for | Read-back evidence | Retention or recovery decision |
|---|---|---|---|
| [PostgreSQL](../../services/orchestrator/orchestrator/storage_missions.py) | Persisted mission state and metadata | Retrieve the same mission ID and reconcile its last state with recorded decisions. | Include history and reference integrity in a restore rehearsal. |
| [Redis](../../shared_runtime/mission_vault.py) | Mission credentials, plus operational streams and queues handled by runtime services | Verify credential availability without displaying values. Check pending work and consumer state independently. | The mission credential TTL applies only to that record. Establish separate stream and backup policies. |
| [Qdrant](../../services/orchestrator/orchestrator/qdrant_store.py) | Indexed knowledge and identifiers | List records for a known mission and compare with source identifiers. | Document the authoritative source and embedding configuration before considering a rebuild. |
| [Milvus](../../services/orchestrator/orchestrator/milvus_store.py) | Vector records and associated fields | Retrieve a known result by mission and check a representative search. | Confirm which writes and queries actually ran. Another index's health is insufficient. |
| [Neo4j](../../services/orchestrator/orchestrator/neo4j_store.py) | Graph nodes, audit references and relationships | Retrieve the mission graph and verify a chosen dependency. | Preserve identifiers and relationships across recovery. |
| [SeaweedFS through S3](../../services/orchestrator/orchestrator/object_store.py) | Objects and audit artifacts referenced by key | Retrieve an approved sample and compare its digest with the recorded object. | Verify bucket policy, retention and recovery separately from the database. |
| Host files | Workspaces, downloaded copies, local logs and desktop settings | Match the selected revision to the export and identify duplicate copies. | Track the host paths independently of container volumes. |

Except for the specific credential expiry above, this review establishes no universal retention period. Document the site's actual settings, backup schedule, deletion authority and last restore result for each row. Removing an exported ZIP does not remove its source records.

## Network destinations to inventory

| Activity | What to verify before using private input |
|---|---|
| Inference | Effective provider and endpoint for PM, specialist, repair and review requests. Include saved overrides and provider failover behavior. |
| Knowledge retrieval | The [Knowledge Lake](../../services/orchestrator/orchestrator/knowledge_lake.py) has a separate embedding provider. Record whether indexing or lookup sends text externally. |
| Research | Identify enabled fetch tools, approved sources and whether queries contain project-specific terms. |
| Provisioning | Account for registry access, image pulls and [dependency preparation](../../services/orchestrator/orchestrator/dependency_provisioner.py), including cold-cache behavior. |
| Delivery and maintenance | Identify configured repository exports, object storage endpoints, update services and telemetry destinations. |

For an offline assessment, document a pre-staged installation and observe attempted as well as completed connections on a separate test system. Compare the first launch, a repeated run, a blocked retry and an export. Record which steps fail without connectivity. See [security architecture](SECURITY_ARCHITECTURE.md) and [independent checks](QUALIFICATION.md).
