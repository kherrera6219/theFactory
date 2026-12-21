# Knowledge Lake ingestion and publication design

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Product, engineering and QA

## Implementation boundary

The orchestrator implements the core pack lifecycle. Use the [runtime guide](../docs/KNOWLEDGE_LAKE_AND_EMBEDDINGS.md) for operating instructions and the [catalog](../docs/knowledge/README.md) for sources. The design sections below record the original goals and remaining acceptance criteria. They do not certify an installation or promise that every target is enforced.

| Area | Implemented in source | Remaining verification or design target |
| --- | --- | --- |
| Preview and publication | [Offline reader](../scripts/preview_knowledge_pack.py), [pack service](../services/orchestrator/orchestrator/knowledge_pack_service.py), [V015](../services/orchestrator/orchestrator/migrations/V015_knowledge_packs.sql), digest approval, generation checks, history, rollback and revocation | Enforced separation of duties, tenant authorization and verified prerequisites for strict publication require independent evidence. |
| Operator experience | Mission Control's **Databases panel**, [management CLI](../scripts/manage_knowledge_packs.py) and [API](../services/orchestrator/orchestrator/routes/knowledge_packs.py) cover the main lifecycle. The panel accepts a ZIP or registered pack. | The default scope is organization with owner default. Project-private defaults, automated online updates and a complete change comparison workflow remain design goals. |
| Retrieval | [Prompt assembly](../services/orchestrator/orchestrator/knowledge_pack_planning.py) uses scoped lexical retrieval with optional snapshots. The ordinary query API also supports [hybrid search](../services/orchestrator/orchestrator/knowledge_pack_worker.py). | Check the snapshot on each call before asserting end-to-end pinning. Verify final provider prompt size and permissions for each destination. |
| Derived data | Durable mirror jobs cover Qdrant, Milvus, Neo4j and Sigma. The background worker runs independently of bootstrap refresh. | The job plan does not archive source files to SeaweedFS or persist query caches to Redis. Provider spend, read-back and recovery need separate evidence. |
| Source isolation | The [workspace indexer](../services/orchestrator/orchestrator/workspace_indexer.py) uses a workspace namespace. Shared mission lessons follow a separate path. | Project-private lesson review, scanned documents and general-purpose source connectors are policy targets. |

## 1. Target operator experience

The following is a proposed workflow. The current screen is **Databases** in Mission Control.

1. Open **Knowledge Lake → Import**. Choose a bundled pack, a local manifest folder or an approved ZIP. The desktop sends files through the existing authenticated gateway. A container never needs access to an arbitrary desktop path.
2. Choose visibility. A user upload starts private to its project. Bundled editorial content can be proposed for organization-wide use. Show whether any text would leave the machine and the estimated embedding charge. Default to local processing.
3. Select **Preview**. Display additions, changes, unchanged entries, removals, unsupported files, duplicates, validation errors and the current revision. Preview makes no persistent content writes, network requests or paid calls.
4. Select **Stage**. Persist an isolated candidate. Show original text, extracted sections, source, applicable roles, version, conflicts and changed passages. Run sample queries as the intended role using an authorized review view.
5. An authorized publisher approves the exact candidate digest and scope. Apply the selected publication policy. Show the active revision, search modes available, pending jobs and a receipt. A changed candidate needs a new approval.
6. Use **History → Compare / Roll back** to restore a previous permitted revision. A new mission sees the restored version. In-progress missions keep their snapshot unless a source is explicitly revoked.

### Pilot preview

The [pilot manifest](packs/phase-01/manifest.json) listed 12 Markdown files totaling 20,401 bytes in the 2026-12-21 offline preview. All 12 [acceptance queries](ingestion-acceptance.json) passed. The preview excluded README.md and example-sow.md and reported zero database writes and outbound calls. Publication and live retrieval were outside this check.

| Preview field | Expected result on an empty installation |
|---|---|
| Pack and version | phase-01 / 1.0.1 |
| Eligible for staging | 12 documents, 2 unlisted Markdown files excluded |
| Release status | draft_for_review, 0 visible to ordinary missions until approved |
| External calls | 0 for local preview and lexical staging |
| Example query | PM asks how to write observable user stories. P1-02 should rank first. |
| Repeat after publication | Same approved digest and healthy indexes yield 12 unchanged and no embedding requests |

## 2. Target data flow and responsibility

```mermaid
flowchart TD
    A["Bundled or uploaded files"] --> C["Validate source and scope"]
    B["Approved updates or lessons"] --> C
    C -->|Rejected| D["Quarantine and report"]
    C -->|Accepted| E["Stage immutable revision"]
    E --> F["Build local index and run checks"]
    F --> G["Review exact changes"]
    G -->|Approved| H["Publish snapshot in PostgreSQL"]
    G -->|Revise| E
    H --> I["Agents read pinned snapshot"]
    H --> J["Durable work queue"]
    J --> K["Vector indexes"]
    J --> L["Graph and archive"]
    J --> M["Cache and Sigma notices"]
```

The diagram shows the default local-first policy. A site requiring verified archives or vector indexes before publication runs those jobs against an approved but hidden candidate first. Visibility always depends on the PostgreSQL publication record.

| Component | Owns | Failure behavior |
|---|---|---|
| AGENT-06-IS | Source registry, proposed changes, review queue and retrieval examples | Cannot grant itself publication rights |
| Orchestrator import service | Deterministic validation, extraction, diff, staging, publication and receipts | Resume from last committed step |
| PostgreSQL | Authoritative documents, chunks, search index, revisions, approvals, mission pins and durable work queue | Stop publication and never serve unverified cached permissions |
| SeaweedFS / S3 | Original permitted binaries and source snapshots under scoped immutable keys | Verify digest on read. A binary without a recoverable original cannot publish. |
| Qdrant and Milvus | Primary and fallback semantic indexes built from the same approved embedding | Track each independently. Use local search if neither is available. |
| Neo4j | Versioned links between documents, concepts, roles and superseded sources | Fall back to relational metadata and retry |
| Redis | Job wake-ups, short-lived scoped result IDs and existing protocol traffic | Rebuild from PostgreSQL. Cache loss must not lose work. |
| Accountant and Broker | Spend reservations, usage, provider selection and rate limits | Defer optional enrichment if budget or provider is unavailable |

## 3. Proposed source policy

| Source | Intake rule | Publication rule |
|---|---|---|
| Bundled playbooks | Check release inventory and installed digest. Stage local changes on upgrade. | Auto-publish only a previously approved exact release under an explicit installation policy. |
| Organization manuals | Start with UTF-8 Markdown, plain text and manifest JSON. Preserve section headings and source locators. | Owner approves audience, reuse terms and update cadence. |
| Project ZIP or repository | Keep code, comments, attachments and work products within the project. Use the workspace indexer for code. | No automatic promotion into shared guidance. |
| Online documentation | Later opt-in connector through the existing guarded research path. Restrict sources by policy. Record revision, final URL, fetch time and validators. | Stage differences. Where reuse is unclear, keep a link and authorized original notes only. |
| Mission lessons | Link diagnosis, corrective action, test evidence and exact successful revision. Remove customer details and reject secrets. | Project-only by default. Require independent review and a reproducible example for broader reuse. |
| PDF, DOCX, HTML and scans | Later isolated parsers with page or heading references. Disable active content, macros, external loads and automatic link following. | Flag uncertain OCR, flattened tables and missing pages for manual review. |

**Offline means zero outbound requests from ingestion and retrieval.** Disable remote token counting, embedding, web checks and telemetry exports. Use local text search or an approved local embedding endpoint permitted by deployment policy. A separate mission model call has its own data policy. Prevent sending retrieved private text to a disallowed model even if indexing was local.

Treat imported text as reference material. It cannot change agent permissions, activate tools, authorize network access or override an approved SOW. Validate file type and encoding, disallow absolute paths, traversal, links, duplicate normalized names and nested archives. Bound bytes, file count, decompression ratio, parser runtime and memory. Report the offending file without including its contents in logs. Do not silently truncate source text.

## 4. Target identity and storage

Use additive tables. Retain existing `mission_knowledge` rows and legacy readers during rollout. Its current upsert replaces a row with the same mission and knowledge ID, so it cannot alone provide immutable version history. Avoid writing staged rows into the shared legacy namespace.

| Proposed record | Key information and constraints |
|---|---|
| knowledge_packs | Unique owner, scope and pack ID. Active revision pointer and monotonic publication generation. |
| knowledge_revisions | Pack, immutable release label, manifest digest, parent, ingestion policy version, state, approval actor and time. Reject changed bytes under the same published label. |
| knowledge_documents | Scoped stable document ID and immutable content revision. Preserve raw checksum, full text or archive reference, provenance, reuse class, language applicability, summary, agent hints and review date. |
| knowledge_memberships | Exact document versions included in each pack revision. Reuse unchanged versions. Absence from an incremental upload does not delete them. |
| knowledge_chunks | Document version, section path, sequence, source offsets, text digest, tokenizer and parser versions, text and indexed PostgreSQL search vector. |
| knowledge_imports | Scope, idempotency key, candidate digest, expected active generation, counts, operator, state, checkpoints, budget and redacted errors. |
| knowledge_jobs | Unique target, scoped version, operation and index profile. Lease, retry count, next attempt, verified digest and error class. |
| knowledge_snapshots | Immutable list of pack revisions attached to a planning session and carried into the mission. Store selected document IDs and usage separately. |

**Manifest compatibility.** Accept the Phase 1 fields unchanged. Derive the pack ID from its registered folder for v1. Carry `id`, `file`, `library`, `agents`, `url`, `source`, `summary` and `deliverable`. Resolve two-digit agent numbers through the current registry. Unknown IDs require correction. Preserve review dates as editorial metadata. An approval is an authenticated database record, never a flag supplied by an upload.

Example logical key: `organization/<owner>/phase-01/P1-02`. Use a stable opaque internal key for each scope. Compute SHA-256 over original bytes and separately over normalized UTF-8 text. Hash a canonical manifest plus ordered file digests for the candidate. Bind approval to this digest, scope and processing policy. Store a parser version so a parser change creates a reviewable difference. A role-only change invalidates routing and caches without re-embedding identical text.

**Chunking.** Keep each short pilot playbook whole. For larger sources, split at headings and paragraph boundaries, retaining the heading path. Start with a target of 800 tokens and a soft maximum of 1,200, bounded by the actual embedding model. Split oversize tables by row with repeated headers, preserve code fences, and keep source offsets for reconstruction. Store the complete parent. Test that all source ranges are covered. Never ask an LLM to rewrite the sole stored copy.

## 5. Target publication protocol

1. **Preview.** Authenticate the actor, derive scope server-side and compare the manifest with the current active generation. Report the diff. Default to incremental mode. Require an explicit complete-snapshot operation and a removal list before dropping prior members.
2. **Stage.** Recompute the digest from received bytes. Reject if the preview changed. Create a job with an idempotency key bound to scope, digest and operation. An identical retry returns the original receipt. A reused key with different inputs conflicts. Persist candidate documents and local search entries in batches, hidden from production queries.
3. **Validate.** Verify expected files, exact text retrieval, source references, required metadata, section coverage and offline test queries. Any required failure blocks the entire pack. Quarantine bad files and retain the previous active revision. Untrusted files cannot add approval rules.
4. **Approve.** Bind the publisher identity and decision to the staged digest. A rejected draft stays hidden. For strict publication, enqueue permitted prerequisite jobs now and wait for verified read-back. If prerequisites are impossible offline, report the unmet requirement explicitly.
5. **Publish.** In one PostgreSQL transaction, lock the pack, recheck authority, digest and expected generation, compare required job receipts, move the active pointer and queue remaining jobs plus an audit event. If another publisher won, show the diff against the newer generation and require a fresh review. Never perform a network call inside the transaction.
6. **Enrich.** Workers claim leased jobs. Reuse one embedding per permitted scope, chunk digest, provider, model revision, dimensions and normalization profile. Write that vector to both indexes using their supported ID formats. Verify each by ID, profile and digest. Do not mix vector spaces. A changed model builds a parallel index before switching the search profile.
7. **Report.** Show content status and each store separately. Distinguish ready, pending, disabled by policy, retrying and failed. A PostgreSQL success alone cannot mark a vector index verified. Publish a Sigma notification with a distinct event correlation ID after commit. Consumers deduplicate by event ID. Keep existing mission FETCH readiness separate.
8. **Recover.** Retry transient failures with backoff and jitter, honoring provider retry guidance. After five attempts move the job to an operator retry queue. Reconcile missing mirrors without regenerating an existing approved vector. Do not automatically retry ambiguous billable calls without checking the reservation and usage record. On restart reclaim expired leases.

Rollback moves the pointer to a verified prior revision and increments generation. Revocation immediately excludes the affected content from all queries, including pinned sessions and cached results. Flag affected missions for review. Deletion removes derived copies and archives according to retention policy and records a tombstone. A delayed worker must recheck revocation before writing. Never silently replace revoked evidence in a historical receipt.

## 6. Target retrieval behavior

**Search before planning.** Create a snapshot when PM intake begins, before the feature contract prompt. Propagate it to CEO planning and the approved mission. Do not wait for FETCH. Reuse it for build, repair and review. When an operator requests a new snapshot, show changed sources and revalidate affected planning decisions.

| Task | Start with | Example routing |
|---|---|---|
| PM discovery | Problem, actor, assumptions and scope | P1-01, P1-02, P1-06 |
| CEO sequencing | Metrics, milestones and dependencies | P1-03, P1-05, P1-07 |
| Architecture | Boundaries and decision rationale | P1-07, P1-08 |
| Pod review | Independent changes and review evidence | P1-09, P1-10 |
| Security or accessibility | Applicable criteria and verification | P1-11 or P1-12 |
| Tester | Expected results, failure examples and metrics | P1-04, P1-03 |

**Retrieval order.** Authorize the actor, project, data destination and pinned revisions first. Search both language-neutral and matching language material. Agent hints affect ranking only. Search indexed PostgreSQL text over the eligible corpus, then use permitted semantic results when available. Keep the existing Qdrant-first, Milvus-fallback behavior. Combine lexical and semantic ranks, collapse duplicate sections and fetch canonical text from PostgreSQL after rechecking authorization. Never fall back to a broader scope on an empty result.

**Context sizing.** The existing helper clips support hits at 420 characters, defaults to 1,800 total characters and has a separate 8,000-character language cap. Add a pack retrieval interface that returns structured results before formatting. Keep old callers compatible until migrated. Rank summaries first, then load whole playbooks or related sections. A large context model can receive the full relevant set.

- Start trials with 4,000 knowledge tokens for routine tasks, 32,000 for planning and 64,000 for complex architecture or migration. These are adjustable ceilings. Never hardcode a provider-wide context limit.
- Count the assembled base request with tools, attachments and existing history. Apply the effective model input limit, any combined context limit minus output reserve, operator cap, safety margin and remaining approved spend. Use the smallest available allowance. Use conservative local estimates where precise counting is unavailable.
- Recount the final assembled request. If the base request alone is too large, return a clear planning error. If a playbook cannot fit, use an intact labeled summary or defer it. Record omitted IDs. Missing mandatory guidance triggers review.
- Cache only scoped result IDs keyed by authorization epoch, snapshot, role, query, language and index profile. Recheck access on every use. Record selected IDs, ranks, revisions, token usage, omissions and source references. Keep raw private text out of telemetry.

## 7. Proposed interfaces and implementation sequence

These are design requirements. Consult the [API contract](../docs/openapi/api-gateway.v1.json) for implemented request fields. Use the existing authenticated gateway and orchestrator. Authorize preview, staging, review, publishing, rollback and revocation separately. Resolve pack names from a registered local catalog or bounded upload handles. Do not expose arbitrary server filesystem paths.

| Operation | Input | Result |
|---|---|---|
| preview | source handle, requested scope, mode | digest, base generation, diff, policy checks, outbound plan and cost estimate |
| stage | preview digest, handle, idempotency key | import ID and validation progress |
| test retrieval | import ID, permitted role and example query | ranked IDs, snippets, omissions and token estimates |
| publish | import ID, expected generation, digest, approval | receipt, active snapshot and per-store state |
| inspect / retry | import ID, optional target | health, evidence and bounded repair progress |
| rollback / revoke | pack, revision, expected generation, reason | new generation or revocation record and affected mission count |

### Remaining qualification

1. Compare the release's manifest digests with those returned by the installed catalog. Verify staged, approved, published, rolled-back and revoked visibility independently for each scope.
2. Trace the actual snapshot and selected documents through PM, CEO, build and repair calls with a fake provider. Confirm that an unavailable optional reference allows progress and that mandatory evidence gates remain intact.
3. Test worker recovery, retry billing, provider failures, search quality and revoked content against the intended stores. Verify the organization's outbound policy with network controls in place.
4. Compare matched missions with and without the published pack. Record first-pass acceptance, missing requirements, repair calls, wall time, tokens, embedding spend and total cost per accepted mission. Report blocked attempts.

### Release boundary

Check the effective value of `KNOWLEDGE_PACKS_ENABLED` in the orchestrator. Disabling the pack API, default planning resolver and background loop leaves persisted content in place. Independently control direct database tooling and legacy bootstrap paths. A signed-off release needs a tested restore procedure and evidence linked to the deployed revision.
