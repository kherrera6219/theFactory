# P3-06 · Retrieve prior decisions within project boundaries

**Suggested agent IDs** 06, 46

**Deliverable** Scoped dependency and decision references

## Quick guidance

For Neo4j project context, anchor a bounded traversal to the authorized project and pinned revision. Constrain relationship types, direction and every intermediate node. Return only approved dependency and decision references. Recheck authorization when resolving their text.

## How to apply it

1. Derive scope from the authenticated request. Use parameterized values for project and revision, with an explicit allowlist of graph relationships. Decide whether you need direct dependencies, a short transitive path or the decision that introduced a dependency.
2. Bound path length and result count separately. Verify visibility throughout the path, including intermediate nodes and relationships. For shared references, require explicit membership in an approved snapshot. Distinguish a missing graph from a project with no prior decisions.
3. Deduplicate by stable identity and choose a deterministic order. Resolve the corresponding canonical records in PostgreSQL. If the graph is unavailable, use an authorized relational fallback and label missing context. Never broaden the scope to fill an empty result.

## Worked example

Two projects each have a component named Ledger and a decision ADR-01. Only project A authorizes the requesting analyst. A graph edge through a shared package must not expose B’s component name, decision, path or counts.

## Acceptance check

Verify a permitted path, an unrelated project, a cross-project intermediate edge, a cycle and a stale revision. The cycle terminates and no forbidden metadata reaches the user.

## References

- [Neo4j • Cypher patterns](https://neo4j.com/docs/cypher-manual/current/patterns/)

Original theFactory guidance reviewed 2026-12-20. Recheck applicable versions and usage fields before a provider or platform change. See the [pack index](README.md).
