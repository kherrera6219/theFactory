# P21-18 · Index Qdrant payload filters by field type

**Suggested agent IDs** 06, 45, 49

**Deliverable** Filtered vector search scorecard

## Quick guidance

Match Qdrant payload indexes to the actual field type and filter operation. Compare filtered lookup speed and relevance before and after indexing. Enforce access constraints independently of the index and test highly selective and broad filters separately.

## How to apply it

Use the same approved corpus, embeddings, candidate limits and authorized scope. Inspect missing and inconsistent field types. Compare keyword matching on project identifiers with range searches on a typed numeric revision. Record index build time and memory.

## Quality scorecard

| Measure | Evidence | Decision |
|---|---|---|
| Scope | Zero forbidden document IDs | Any violation blocks release |
| Recall | Compare with exact filtered neighbors on a small fixture | Apply agreed minimum |
| Latency | Measure repeated p95 for identical filters | Report narrow and broad populations separately |
| Resources | Measure index bytes and ingestion cost | Search owner signs the tradeoff |

## Worked example

Revision 12 is stored as text in older records and an integer in newer entries. An integer filter skips part of the intended population. Fix typed payload consistency before evaluating the index.

## Acceptance check

Use a forbidden project, an eligible match, an absent field and a deliberate type mismatch. Record how empty expected sets are scored. Reject a faster query that silently returns fewer eligible records.

## Reference

[Qdrant • Indexing](https://qdrant.tech/documentation/concepts/indexing/)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
