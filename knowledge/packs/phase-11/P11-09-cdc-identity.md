# P11-09 · Verify update and delete coverage in change capture

**Suggested agent IDs** 45, 47, 55

**Deliverable** Change operation coverage matrix

## Quick guidance

Inspect the change publication for each required operation. PostgreSQL logical replication needs an appropriate replica identity for published updates and deletes. A successful initial copy or an insert-only test cannot demonstrate full change coverage.

## How to apply it

List tables, publication filters, replica identities and expected operations. Compare the selected identity with the subscriber’s ability to locate a row. Check source and target schema compatibility. Rehearse key changes, filtered row transitions and deletes independently using disposable fixtures.

## Worked example

A price correction changes an already copied item. A subsequent withdrawal removes it. A target that only appends inserts retains the old price and the withdrawn item. Capture evidence after each event, even if a later full reload would hide both errors.

## Acceptance check

Verify one insert, an update, a qualifying key change and a deletion. Confirm missing replica identity or an excluded operation blocks the affected cutover claim.

## Reference

[PostgreSQL • Logical replication publications](https://www.postgresql.org/docs/current/logical-replication-publication.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
