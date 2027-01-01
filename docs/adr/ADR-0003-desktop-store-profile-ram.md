# ADR-0003: Desktop Data Store Profile, 16 GB RAM Budget, and Ephemeral Stores

Document version: 1.0.0
Last updated: 2027-01-01
Status: Provisional
Audience: Maintainers, data/runtime engineers, compliance reviewers, and v4.0 implementation agents

- **Decision ID:** `AD-3` (`Gate D0-Provisional`)
- **Approver:** Owner
- **Hardware-Matrix Supplier:** Platform Owner
- **Date:** 2027-01-01
- **Tracking Reference:** [theFactory v4.0 Master Execution Plan (`TF-26-007`)](../theFactory_v4_Master_Plan.md)

## Context

Measured `mem_limit` sums from `deploy/docker-compose.yaml` and `deploy/docker-compose.company-lite.yaml` show that the full 6-DB stack cannot comfortably fit alongside Windows 11 host OS (~3–4 GB) and a multi-service Job VM (up to 3.00 GiB) on a 16 GB desktop machine:

- **Base 6-DB stack (21 unprofiled services):** `22,528 MB` (`22.00 GB`), of which the 7 data/pooler services alone consume `11.25 GB` (`postgres` 4g, `redis` 3g, `milvus` 1536m, `qdrant` 1g, `neo4j` 1g, `object-store` 512m, `pgbouncer` 256m).
- **`company-lite` (18 services, base limits):** `19,456 MB` (`19.00 GB`), profiling out `milvus`, `neo4j`, and `object-store` (`-3.00 GB`).
- **`company-lite` (18 services, with lite overrides):** `15,104 MB` (`14.75 GB`), overriding `postgres -> 2g`, `redis -> 1g`, `jaeger -> 256m` (`-4,352 MB`). This corrects the prior double-subtracted `11.75 GB` draft estimate. Existing defect: `deploy/redis/redis.conf:22` still sets `maxmemory 3gb` (`noeviction`).

Two companion storage choices are coupled to this profile decision:
1. **Jaeger trace persistence (`deploy/docker-compose.yaml:348-361`, `company-lite.yaml:34-36`, `AUD-37`):** `jaegertracing/all-in-one:1.59` runs with `--memory.max-traces=5000` (`1000` in `company-lite`) — strictly in-memory; traces do not survive restarts.
2. **Neo4j `workspace_code_graph` (`services/orchestrator/orchestrator/neo4j_store.py:479-561`):** No `storage*.py` module mirrors `workspace_code_graph` in PostgreSQL (only `logicnode` and `mission_knowledge` are mirrored in PG).

Also note (`AUD-06`): `local_artifact_store.py` provides **best-effort tamper detection only** and is **not** equivalent to SEC 17a-4 or S3 Object Lock `COMPLIANCE`.

## Options & Tradeoffs

### Desktop Store Profile
| Option | Aggregate Declared Limit (Un-tuned) | 16 GB Host Viability | Tradeoffs |
|---|---|---|---|
| **A. `company-lite` default + opt-in `full-6db` (32 GB+)** | `14.75 GB` un-tuned; Phase `03.2` target **`5,888 MB` (`5.75 GB`)** Trusted VM cap (`GAP-23`) | **Viable after Phase `03.2` tuning** (`>= 2.00 GB` free OS headroom) | Omits `milvus`, `neo4j`, and `object-store` by default. Best-effort tamper detection only on `local_artifact_store.py`; regulated/17a-4 WORM requires SeaweedFS/S3 Object Lock `COMPLIANCE`. |
| **B. Full 6-DB stack default** | `22.00 GB` | **Fails on 16 GB** | Exceeds 16 GB RAM before Windows OS or Job VM overhead; forces 32 GB+ minimum hardware requirement. |

### Companion Store Policies
- **Jaeger:**
  - *Option 3a (Default):* Bounded in-memory ring buffer as **ephemeral operational telemetry** (100% sampling on error/security/spend-cap spans) + **persist W3C `trace_id`/`span_id` on every PostgreSQL audit and spend ledger row** (`AUD-37`). Opt-in external OTLP export or Badger disk store for Enterprise debugging.
  - *Option 3b:* Enable local Badger disk persistence inside the Trusted VM data disk (adds disk growth, compaction, and backup/DSAR scope).
- **Neo4j `workspace_code_graph`:**
  - *Option 3c (Default):* Treat as a **derived index rebuilt from workspace Git trees on demand** when `full-6db` (32 GB+) is enabled.
  - *Option 3d:* Require full Neo4j graph dump/restore during Phase `05` migration even when Git history is intact.

## Provisional Default

**Option A (`company-lite` default) + Option 3a (Jaeger ephemeral telemetry with W3C IDs in PG) + Option 3c (Neo4j rebuild-from-Git on demand).**

- `full-6db` (plus optional 4 dedicated manager workers, `+2.00 GB`, `GAP-37`) remains an opt-in **`32 GB+` profile**.
- Regulated / SEC 17a-4 / legal-hold WORM deployments **must** use SeaweedFS (or compatible S3) Object Lock `COMPLIANCE` — never claim equivalence for `local_artifact_store.py`.
- Before relying on `company-lite` RAM ceilings, Phase `03` must fix `deploy/redis/redis.conf:22` (`maxmemory` <= service limit), `local_artifact_store.py:31-38`, Jaeger config probing, and `proxy_helpers.py:471`.

## Ratification / Tie-Breaker Criteria

To transition from `Provisional` (`D0-Provisional`) to `Accepted` (`D0-Ratified`) after Phase `01.4` (from `theFactory_v4_Master_Plan.md`, `GAP-02`, `GAP-23`):

| Criterion | Pass Threshold | Measured In |
|---|---|---|
| Idle RAM headroom on 16 GB host | Trusted VM (`company-lite` tuned toward `5,888 MB` cap) + host hypervisor overhead leaves **`>= 2.00 GB`** free headroom | `01.4` |
| Cold-start latency (Trusted VM) | Median **`<= 20 s`** (warm restart **`<= 8 s`**) across 5 runs | `01.4` |
| Concurrency headroom | Active mission + multi-service Job VM fits without OOM or >10% regression vs v3 (`Q02`) | `01.4`, `Q02` |
| Trace & audit durability | W3C `trace_id`/`span_id` persisted in PG audit/spend rows independently of Jaeger restarts | `03.2`, `05` |

## Consequences

- **Positive:** Makes a 16 GB Windows 11 laptop viable without sacrificing audit/spend forensic durability (PG stores W3C trace IDs) or data safety (Git rebuilds `workspace_code_graph`).
- **Negative / Risks:** Regulated WORM customers must explicitly select SeaweedFS/S3 Object Lock `COMPLIANCE`; `full-6db` users must provision 32 GB+ RAM and manage Neo4j Community 5.26 (`GPL-3.0-only`) licensing boundaries (`AUD-07`).
- **Scope:** Authorizes Phase `01.4` benchmarking of `company-lite` vs `full-6db`; locks Phase `03`, `05`, and Appendix A upon `D0-Ratified`.

## Non-Conflict Check (`docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md`)

Confirmed **no conflict** with canonical decisions `D1–D3` in [ADR_DESIGN_RECONCILIATION_2026-08-01.md](../ADR_DESIGN_RECONCILIATION_2026-08-01.md):

- **`D1` (Single-specialist routing & contract-oracle behavioural equivalence):** Unchanged. Store-profile sizing does not alter mission routing or equivalence verification.
- **`D2` (Binary/LLVM synthesis retired; source + cryptographic evidence chain):** Unchanged. PostgreSQL retains immutable audit (`V016`/`V017`), spend ledgers, and W3C trace correlation; delivered artifacts remain source bundles plus signed evidence.
- **`D3` (EDCP bus-as-control-plane deferral):** Unchanged. Redis Streams remain present in `company-lite` with `appendonly yes` / `noeviction` and tuned `maxmemory`.
