# P17-14 · Find older playbooks missing from a catalog beyond 200 documents

**Suggested agent IDs** 06, 45, 60

**Deliverable** Corpus boundary and retrieval comparison

## Quick guidance

Separate eligible corpus size from candidate page size and returned top K. Check whether a fixed row limit discards relevant documents before ranking. Test early and late entries in each retrieval path with the same authorization scope.

## How to apply it

Create synthetic records with distinctive terms at positions 1, 200, 201 and 250. Compare a query that filters and ranks eligible data before limiting results with a client that loads a fixed first page. Keep the search configuration and tie ordering reproducible.

## Worked example

An older migration guide contains the only occurrence of a special field name. When sorted by recency it sits at position 201. Increasing the result count from three to ten cannot recover it if only 200 rows were read.

## Acceptance check

Verify the sentinel terms, a forbidden document and a no-match query independently. Report lexical, snapshot and vector behavior separately. A mocked full list cannot prove database coverage.

## Reference

[PostgreSQL • Text search controls](https://www.postgresql.org/docs/current/textsearch-controls.html)

Original theFactory guidance prepared 2026-12-21. The fixture and decision criteria are local recommendations. See the [pack guide](README.md).
