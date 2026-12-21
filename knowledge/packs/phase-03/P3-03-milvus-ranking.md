# P3-03 · Evaluate Milvus retrieval against known questions

**Suggested agent IDs** 06, 60

**Deliverable** Ranking comparison and scope test results

## Quick guidance

Evaluate Milvus hybrid search with labeled questions, expected document IDs and forbidden results. Compare lexical, dense and fused rankings under identical permissions. Measure top-three recall, duplicate sections and latency. Distinguish server-side multi-vector search from fallback between separate stores.

## How to apply it

1. Freeze a small corpus and an independent set of exact names, paraphrases, ambiguous requests and questions with no relevant answer. Include at least two isolated scopes with similar titles. Record the index profile and candidate limits.
2. For a collection with multiple vector fields, check that each request uses the correct field, metric and compatible query representation. Apply the same access constraints to every search. Evaluate rank fusion before tuning weights. A single dense fallback cannot establish multi-vector performance.
3. Record candidate ranks before and after collapsing repeated sections. For each labeled query, divide distinct relevant documents in the first three by the number expected. Average across positive queries. Measure false positives for negative queries separately. Any unauthorized result fails the run.

## Worked example

A query needs both the discovery and metrics guides. The first three results include two discovery fragments and an unrelated document. Recall is 1/2. After deduplication and refill, check whether metrics actually enters the top three.

## Acceptance check

Report the baseline and candidate on held-out questions with the same snapshots. Include response latency and any inaccessible records. Never substitute synthetic keyword ranks for Milvus measurements.

## References

- [Milvus • Multi-vector hybrid search](https://milvus.io/docs/multi-vector-search.md)

Original theFactory guidance reviewed 2026-12-20. Recheck applicable versions and usage fields before a provider or platform change. See the [pack index](README.md).
