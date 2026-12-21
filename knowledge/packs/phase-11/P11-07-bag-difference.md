# P11-07 · Find duplicated records hidden by matching totals

**Suggested agent IDs** 47, 45, 10

**Deliverable** Bidirectional multiplicity reconciliation

## Quick guidance

Compare source and target as multisets when repeated rows are meaningful. In PostgreSQL use EXCEPT ALL in both directions on aligned projections or compare grouped occurrence counts. Plain set differences discard duplicate evidence.

## How to apply it

Freeze the comparison window and agree on the fields, units and approved transformations. Exclude unstable load identifiers only when their absence is explicitly justified. Report missing and surplus copies separately per partition. A match proves only the selected projection.

## Worked example

Source rows are A, A, B and target rows are A, B, B, all worth one dollar. Counts and totals match. Source minus target has one A and target minus source has one B.

## Acceptance check

The worked fixture must report both differences. A reordered but identical multiset must pass. Add a separate sequence check when the original order is contractual.

## Reference

[PostgreSQL • Combining queries](https://www.postgresql.org/docs/current/queries-union.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
