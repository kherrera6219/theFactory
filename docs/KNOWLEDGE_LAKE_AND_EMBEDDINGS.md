# Knowledge Lake and embeddings

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Canonical
Audience: Operators, developers and technical reviewers

[Document ID TF-08-001](MASTER_INDEX.md#section-08)

**Use this guide to distinguish available files, published revisions and retrieved context.** The [playbook catalog](knowledge/README.md) describes the source inventory. To find out what a specific installation serves, inspect the active revision and run a query in the same scope as the intended user. To confirm use in a mission, check the selected IDs and snapshot for that call where recorded.

## What the application stores

| Material | Authority and use |
| --- | --- |
| Curated playbooks | Git contains Markdown sources and manifests. PostgreSQL [migration V015](../services/orchestrator/orchestrator/migrations/V015_knowledge_packs.sql) defines eight tables for packs, revisions, documents, memberships, chunks, imports, jobs and snapshots. Publication selects a revision for a scope and owner. |
| Bootstrap guidance and lessons | [IS agent](../services/orchestrator/orchestrator/is_agent.py) and [Knowledge Lake helpers](../services/orchestrator/orchestrator/knowledge_lake.py) use the separate PostgreSQL `mission_knowledge` table. Shared language documents and mission lessons can live under `__knowledge_lake__`. A source mission ID on a lesson does not imply private visibility. |
| Workspace code | [Workspace indexing](../services/orchestrator/orchestrator/workspace_indexer.py) writes code chunks under `workspace:<workspace_id>`. The pack approval workflow does not apply to those rows. |
| Derived data and evidence | Qdrant and Milvus hold vector indexes. Neo4j supports graph data. Redis carries protocol traffic. SeaweedFS/S3 can hold mission artifacts such as visual QC screenshots. The pack job plan targets Qdrant, Milvus, Neo4j and Sigma. It does not archive the original ZIP in object storage. |

## Preview, approve and verify a pack

1. From the repo root, run the [offline preview](../scripts/preview_knowledge_pack.py) with the project Python environment. It reads the manifest and local files without publishing, writing to a database or requesting embeddings.

   ```powershell
   python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-01 --check-acceptance knowledge/ingestion-acceptance.json
   ```

2. Open **Databases** (`/databases`) in Mission Control. Use the **Knowledge Packs** panel to select a registered pack or upload a manifest ZIP. Explicitly check scope and owner before staging. The defaults are `organization` and `default`. Select `project` and the intended owner for project material. Verify the deployment's access controls independently before importing sensitive content.
3. Preview against the installed catalog. Compare the candidate digest, active generation, additions, changes, removals and excluded files. An uploaded directory can take precedence over bundled content with the same name. Resolve discrepancies before proceeding.
4. Stage with a unique idempotency key for the candidate. Check representative queries on the staged import. A review query uses `review_import_id` and can return unpublished material. Reviewers should inspect both the content and its source permissions.
5. Choose **Approve Exact Digest**, then **Publish**. Check that the import ID, digest and generation correspond to the reviewed candidate. Record the pack key, source commit, manifest version, digest, revision ID and resulting generation. Publication can start paid embedding work automatically. Review the [configuration](#configuration) first.
6. Inspect the revision history and per-store jobs. Run an ordinary query without `review_import_id`, using the same scope and owner. Compare retrieved IDs and revision with the receipt. A successful PostgreSQL publication alone cannot demonstrate vector quality or prompt inclusion.
7. To recover, select a prior eligible revision and record the reason for rollback. Use revocation to exclude a revision or document version from eligible results. Recheck active and snapshot queries. Previously delivered files, prompts and external copies require separate handling.

### API and CLI

The [gateway contract](openapi/api-gateway.v1.json) exposes the following operations under `/v1/knowledge-packs`. The [orchestrator routes](../services/orchestrator/orchestrator/routes/knowledge_packs.py) use `/internal/knowledge-packs`. Use deployment-authorized credentials. Treat caller-supplied scope and operator labels as inputs, not proof of identity or independent approval.

| Method | Path relative to the prefix | Use |
| --- | --- | --- |
| GET | Base path | List registered catalog entries and preview metadata |
| GET | `/{pack_name}/revisions` | Inspect revisions, active pointer and active jobs for a scope and owner |
| POST | `/upload`, `/preview`, `/stage` | Register ZIP content, compare with active state and create a hidden candidate |
| POST | `/approve`, `/publish` | Approve the digest, then switch the active revision with a generation check |
| POST | `/query` | Review a staged import or search published content |
| POST | `/rollback`, `/revoke` | Restore a permitted version or exclude material |
| POST | `/jobs/process` | Drain pending work, optionally for one revision. Omitting a revision can process other packs. |

The [management CLI](../scripts/manage_knowledge_packs.py) uses a direct database connection and the configured catalog. Its preview compares with database state. Run `python scripts/manage_knowledge_packs.py --help` for command arguments. Use the offline preview above when no database access is intended.

## Retrieval behavior

- **Planning and mission prompts.** [Planning context](../services/orchestrator/orchestrator/knowledge_pack_planning.py) calls the [pack service](../services/orchestrator/orchestrator/knowledge_pack_service.py) for local lexical results. It can reuse a snapshot ID or create one when a mission ID is supplied. If snapshot creation fails, lookup can continue without a pin. Inspect the returned snapshot ID before claiming repeatability. The helper uses a default of six results and estimates one token per four characters. It tries whole playbooks, then labeled summaries, and records omitted IDs. Routine, planning and complex ceilings are 4,000, 32,000 and 64,000 estimated tokens before caller and model limits. The actual provider request can differ.
- **Published pack API queries.** [Hybrid retrieval](../services/orchestrator/orchestrator/knowledge_pack_worker.py) can use cached IDs, PostgreSQL lexical ranks and eligible semantic hits. It tries Qdrant first and Milvus when no eligible primary hits remain. Reciprocal rank fusion combines lexical and semantic results when both exist. Review queries use local ranking directly. The planning helper and the hybrid API can therefore produce different rankings.
- **Shared guidance.** `query_agent_context` defaults to four hits, clips snippets at 420 characters and applies an overall 1,800-character target. `get_language_context` uses a separate 8,000-character cap. These limits do not set pack token budgets.
- **Missing guidance.** Optional lookup failures can return empty context. The agent can proceed with its existing instructions and model knowledge. A miss does not automatically authorize web research, remove a required gate or count as verified evidence. See [fallback tests](knowledge/V3_QC_RETEST.md).

## Configuration

Check the effective environment inside the orchestrator. [Compose](../deploy/docker-compose.yaml), the [environment template](../.env.example) and standalone [settings](../services/orchestrator/orchestrator/settings.py) have different defaults.

| Setting | Effect |
| --- | --- |
| `KNOWLEDGE_PACKS_ENABLED` | Defaults to true in Python. False disables the pack API with HTTP 503, pauses background jobs and prevents automatic planning service resolution. Check whether the deployment forwards the variable. |
| `KNOWLEDGE_PACKS_DIR`, `KNOWLEDGE_PACKS_EXTRA_DIR` | Primary catalog defaults to `knowledge/packs`. The [orchestrator image](../services/orchestrator/Dockerfile) copies packs at build time. Compose mounts the extra catalog at `/data/knowledge-packs`. A local source edit alone does not update a running image or active revision. |
| `KNOWLEDGE_EMBEDDING_PROVIDER`, `KNOWLEDGE_EMBEDDING_MODEL` | Bare Compose falls back to `deterministic` and `deterministic-hash-v1`. The template selects `gemini` and `gemini-embedding-2`. Standalone settings default to Gemini with a blank model. Set both values together. The OpenAI adapter's blank-model default is `text-embedding-3-large`. |
| `KNOWLEDGE_EMBEDDING_API_KEY` | The dedicated key takes precedence over the matching `GEMINI_API_KEY` or `OPENAI_API_KEY`. A blank dedicated key alone does not prevent external calls. |
| `KNOWLEDGE_EMBEDDING_TIMEOUT_SECONDS` | Defaults to 10 seconds. Provider availability and successful semantic indexing require separate checks. |
| `QDRANT_ENABLED`, `MILVUS_ENABLED`, `NEO4J_ENABLED` | Control the corresponding pack job targets. Compose vector size defaults are 256 for Qdrant and 64 for Milvus. Check index compatibility when changing models or dimensions. |
| `KNOWLEDGE_REFRESH_ENABLED`, `KNOWLEDGE_REFRESH_INTERVAL_SECONDS` | Control the bootstrap refresh loop. Python defaults to enabled and 3,600 seconds. Pack publication has its own workflow. |

## Operational limits and troubleshooting

- **Missing pack.** Check the catalog in the running image and the extra directory. Confirm the scoped revision is published. Inspect snapshot pins, revocation, language, query terms and budget omissions.
- **Stale candidate.** HTTP 409 can mean a digest, label, idempotency, generation or lifecycle conflict. Preview again and compare with the active revision. Avoid blindly retrying a changed candidate.
- **Pending indexes.** The [background loop](../services/orchestrator/orchestrator/main.py) normally polls every 15 seconds and claims up to 25 jobs when enabled and the database is ready. Check individual job states and error classes. The worker checks document revocation and can reuse embeddings within a batch. Cache reuse across restarts and complete billing telemetry are not guaranteed.
- **Unexpected costs or outbound traffic.** Mirror jobs can send playbook text to an embedding provider. Hybrid queries can send query text. Selected guidance can reach the mission model even after local retrieval. For offline use, select deterministic embeddings and separately control model routing, research, telemetry and network access.
- **Unexpected ranking.** [Embedding generation](../services/orchestrator/orchestrator/knowledge_embeddings.py) can return a deterministic hash vector when a provider produces no vector. A successful store write can therefore coexist with poor semantic results. Compare representative queries with known expected IDs and check provider responses before relying on scores.

The [ingestion design](../knowledge/INGESTION_DESIGN.md) distinguishes implementation from longer-term requirements. The [catalog](knowledge/README.md) links to the offline qualification evidence.
