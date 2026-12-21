# Knowledge Lake and Embeddings

Document version: 2026.12.18
Last updated: 2026-12-18
Status: Canonical
Audience: Developers and operators

See the [playbook catalog and ingestion instructions](knowledge/README.md) for repository copies, original references, pack manifests and offline preview commands.

## Overview

The **Knowledge Lake** is a shared multi-store memory and evidence plane backed by **all six always-on data stores** (`PostgreSQL`, `Redis`, `Qdrant`, `Milvus`, `Neo4j`, `SeaweedFS/S3`):

- **PostgreSQL (`mission_knowledge` table)** is the **single source of truth** — all docs and lessons are written there first alongside the digest-chained `agent_action_events` audit ledger.
- **Qdrant + Milvus dual-mirroring** — when a real embedding provider is configured (`gemini` or `openai` with a valid API key), `index_documentation(...)` and `index_mission_lesson(...)` mirror chunks to both **Qdrant** and **Milvus** (`milvus_store.search_knowledge`), and `_vector_search(...)` falls back transparently from Qdrant to Milvus when Qdrant is disabled, empty, or failing.
- **Active Support Ring reads & writes** — `AGENT-06-IS` (`standards_research.py`), `AGENT-05-SECURITY` (`security_engineering.py`), and `AGENT-42-DESIGNER` (`experience_design.py`) read relevant docs/lessons via `query_agent_context(...)` and write back resolved `standards`, `security_spec`, and `qc_repair_lesson` entries via `index_mission_lesson(...)`.
- **Neo4j & SeaweedFS/S3** — `project_bus.load_project_graph_summary(...)` queries `neo4j_store.list_mission_graph(...)` for returning projects, and `visual_qc._save_screenshots(...)` mirrors rendered Chromium JPEGs/PNGs to SeaweedFS via `object_store.put_object(...)` (`object_storage_refs`).
- When no real embedding provider is configured, semantic writes are skipped and `_keyword_search(...)` uses PostgreSQL keyword overlap cleanly.

## Code Locations

| File | Role |
|------|------|
| `services/orchestrator/orchestrator/knowledge_lake.py` | Public API — `index_documentation`, `index_mission_lesson`, `query_agent_context`, `search_hybrid`, Qdrant→Milvus fallback |
| `services/orchestrator/orchestrator/knowledge_embeddings.py` | Vector generation — Gemini, OpenAI, and deterministic (SHA-256) providers |
| `services/orchestrator/orchestrator/storage_logicnodes.py` | Storage layer — `upsert_knowledge`, `list_knowledge` against `mission_knowledge` table |
| `services/orchestrator/orchestrator/qdrant_store.py` | Primary vector store helpers |
| `services/orchestrator/orchestrator/milvus_store.py` | Mirrored vector fallback (`upsert_knowledge`, `list_knowledge`, `search_knowledge`) |
| `services/orchestrator/orchestrator/neo4j_store.py` | Structural mission graph (`list_mission_graph`, consumed by `project_bus.load_project_graph_summary`) |
| `services/orchestrator/orchestrator/object_store.py` | SeaweedFS/S3 artifact & screenshot store (`put_object`, called by `visual_qc._save_screenshots`) |

## Architecture

```
  is_agent.py bootstrap seeding (_upsert_knowledge_safe)
          │
          │  storage.upsert_knowledge(...) directly — NOT via
          │  knowledge_lake.index_documentation(), which is defined but
          │  never called anywhere in the codebase as of 2026-07-03
          ▼
  storage_logicnodes.py
     └── upsert_knowledge()        → PostgreSQL mission_knowledge (always)

  knowledge_lake.py's own index_documentation() (unused today, kept as the
  intended entry point for future callers) would additionally do:
     └── _mirror_to_qdrant()       → Qdrant (only when real embedding + Qdrant enabled)

  Language Specialists — BUILD phase
          │
          │  get_language_context(language)
          ▼
  knowledge_lake.py
     └── list_knowledge()          → PostgreSQL (always)

  query_documentation(language, concept)  [used by codegen agents]
     ├── _semantic_search_enabled()?
     │     yes → _vector_search()  → Qdrant similarity search
     │     no  → skip
     └── _keyword_search()         → PostgreSQL keyword overlap (fallback / only path)
```

## Public API

All entry points are module-level functions in `knowledge_lake.py`. There is no class.

### `is_stocked(*, settings, mission_id=None, language=None) → bool`

Returns True if the Knowledge Lake has entries for the given scope.  Reads PostgreSQL.

- Pass `language` to check whether the global bootstrap doc for that language is indexed.
- Pass `mission_id` (without language) to check whether a mission has any knowledge rows.

### `index_documentation(*, settings, language, library, content) → bool`

Upserts a documentation chunk.  PostgreSQL is always written; Qdrant is written only when
`_semantic_search_enabled()` returns True (real provider configured, Qdrant enabled, and a
non-empty API key available).

Returns True when the PostgreSQL write succeeds.

### `query_documentation(*, settings, language, concept, top_k=5) → list[dict]`

Retrieves the most relevant knowledge records for a language and concept.

1. If semantic search is enabled, tries Qdrant vector search first (using `RETRIEVAL_QUERY` task
   type and the concept as natural-language query text).
2. Falls back to PostgreSQL keyword overlap scoring if Qdrant returns nothing or is unavailable.

Each result: `{"knowledge_id": str, "content": dict, "score": float}`

### `get_language_context(*, settings, language) → str | None`

Returns the bootstrap documentation text for a language as a single string (truncated to 8 000
characters).  Used by codegen specialists to inject library context into their system prompts.
Returns None when nothing is indexed or storage is unavailable.

### `embed_text(text, settings) → list[float] | None`

Async helper that returns a real embedding vector for arbitrary text, or None when no real provider
is configured.  Runs the provider call in a thread via `asyncio.to_thread` so the event loop is
never blocked.

### `broadcast_knowledge_ready(*, settings, languages, mission_id) → bool`

Publishes a `knowledge_ready` event to the Protocol Bus (Sigma lane) so subscribers know that
bootstrap documentation has been indexed for the listed languages.  Fire-and-forget — the mission
proceeds regardless of the result.

## Embedding Pipeline

`knowledge_embeddings.py` provides three provider paths:

| Provider | Env var | Model | Notes |
|----------|---------|-------|-------|
| `gemini` | `GEMINI_API_KEY` or `KNOWLEDGE_EMBEDDING_API_KEY` | `gemini-embedding-2` | Uses Gemini embedContent API (8,192-token input; legacy `gemini-embedding-001` also compatible); supports `task_type` (RETRIEVAL_DOCUMENT / RETRIEVAL_QUERY) |
| `openai` | `OPENAI_API_KEY` or `KNOWLEDGE_EMBEDDING_API_KEY` | `text-embedding-3-large` | Uses OpenAI /v1/embeddings; `dimensions` parameter passed directly |
| `deterministic` | — | SHA-256 hash | No API call; produces vectors that are stable but semantically meaningless (not suitable for similarity search) |

`KNOWLEDGE_EMBEDDING_API_KEY` is checked first; if empty, the matching global provider key is used.

### Fallback chain

```
vector_for_content(content, task_type="RETRIEVAL_DOCUMENT")
  ├── provider == "openai"  → _openai_embedding()  → returns vector or None
  ├── provider == "gemini"  → _gemini_embedding(task_type=task_type)  → returns vector or None
  └── either returns None   → _deterministic_vector()  (SHA-256, always succeeds)
```

The deterministic fallback guarantees `vector_for_content` never raises — but its output is
useless for similarity search and is only written to Qdrant when `_semantic_search_enabled()`
has already confirmed a real key is available (so in practice the fallback path is only exercised
when indexing, not in Qdrant).

## Semantic Search Gate

`_semantic_search_enabled(settings)` returns True **only** when all three conditions hold:

1. `QDRANT_ENABLED=true` and a Qdrant URL is reachable
2. `KNOWLEDGE_EMBEDDING_PROVIDER` is `gemini` or `openai`
3. A non-empty API key exists (`KNOWLEDGE_EMBEDDING_API_KEY`, or `GEMINI_API_KEY` / `OPENAI_API_KEY` matching the provider)

If condition 3 fails, semantic search is silently disabled and the system uses PostgreSQL keyword
search only — no hash vectors are written to Qdrant.

## Configuration

| Env var | Default (compose) | Description |
|---------|-------------------|-------------|
| `KNOWLEDGE_EMBEDDING_PROVIDER` | `deterministic` | `gemini`, `openai`, or `deterministic` |
| `KNOWLEDGE_EMBEDDING_API_KEY` | *(empty)* | Dedicated embedding key; overrides global provider key |
| `KNOWLEDGE_EMBEDDING_MODEL` | *(empty → per-provider default)* | Override embedding model name |
| `KNOWLEDGE_EMBEDDING_TIMEOUT_SECONDS` | `10.0` | HTTP timeout for embedding API calls |
| `QDRANT_ENABLED` | `true` | Enable Qdrant mirror (semantic search requires this AND a real provider) |
| `QDRANT_URL` | `http://qdrant:6333` | Qdrant endpoint |
| `QDRANT_VECTOR_SIZE` | `256` | Embedding dimensions (minimum recommended: 256) |
| `QDRANT_COLLECTION` | `mission_knowledge` | Qdrant collection name |
| `KNOWLEDGE_REFRESH_ENABLED` | `true` | Allow IS Agent to re-index on refresh cycles |
| `KNOWLEDGE_REFRESH_INTERVAL_SECONDS` | `3600` | How often the IS Agent refreshes bootstrap docs |

> **Compose default is `deterministic`**: Out-of-the-box `make up` uses SHA-256 hash vectors.
> To enable real semantic search, set `KNOWLEDGE_EMBEDDING_PROVIDER=gemini` (or `openai`) and
> supply a matching API key in your `.env`, then restart the orchestrator.

## Global Scope Bootstrap

On startup, `ensure_db_schema()` creates a synthetic `MissionRecord` with
`mission_id="__knowledge_lake__"` in state `COMPLETE`.  All global language bootstrap docs (e.g.
`docs.python.bootstrap`, `docs.javascript.bootstrap`) are parented under this sentinel mission to
satisfy the foreign-key constraint on `mission_knowledge` without needing a real mission context.

## Known Limitations

- **No chunking**: Each `index_documentation` call writes the entire library content as one chunk.
  Large docs are stored whole; retrieval precision degrades for very long content.
- **No re-ranking**: `query_documentation` returns Qdrant cosine scores or keyword overlap scores
  directly — no AIM-context re-ranking exists.
- **No mission-scoped knowledge**: All bootstrap docs are written to the global
  `__knowledge_lake__` scope.  Per-mission knowledge isolation is not currently implemented.
- **Milvus and Neo4j are not used here**: They are separate feature-flagged subsystems and are not
  part of the Knowledge Lake pipeline.
