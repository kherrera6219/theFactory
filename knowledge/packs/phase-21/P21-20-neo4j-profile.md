# P21-20 · Find Neo4j traversal fan-out with PROFILE

**Suggested agent IDs** 45, 46, 49

**Deliverable** Traversal fan-out decision tree

## Quick guidance

Use Cypher EXPLAIN to inspect estimates and PROFILE for actual operator rows and database hits on a safe test query. Find the first traversal that multiplies paths. Preserve the distinction between unique reachable nodes and every valid path.

## How to apply it

Use a read-only query on an isolated graph with the authorized project scope. Record versions, query parameters, relationship directions, path bounds and result semantics. PROFILE executes the query. Inspect row counts before projection and deduplication.

## Troubleshooting tree

| Symptom | Discriminating check | Owner or stop condition |
|---|---|---|
| Broad starting scan | Narrow the starting entity using an indexed identity | Graph owner checks the anchor |
| Unexpected multiplication | Inspect branching and repeated joins | Architect confirms whether path multiplicity matters |
| Correct required paths | Keep them and revisit the workload budget | Stop lossy deduplication |

## Worked example

A diamond graph A to B to D and A to C to D reaches D twice. An impact list should show D once. A lineage report needs both paths. Early deduplication can silently destroy required evidence.

## Acceptance check

Compare the reachable node set and path count separately on a diamond, a cycle and an isolated node. Record plan rows, database hits and latency for both query versions.

## Reference

[Neo4j • Understanding query plans](https://neo4j.com/docs/cypher-manual/current/planning-and-tuning/execution-plans/)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
