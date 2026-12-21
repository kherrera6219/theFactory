# P11-10 · Prevent duplicate IDs on the first insert after replication

**Suggested agent IDs** 45, 47, 55

**Deliverable** Generator inventory and first-write rehearsal

## Quick guidance

Replicated rows with serial or identity values do not imply matching sequence state. Inventory each target-generated identifier, its sequence ownership, increment, bounds, cache and possible allocations. Verify next-write readiness independently from row parity.

## How to apply it

Record source reservations and outstanding writers at the cutover boundary. Include shared sequences, manually inserted values and descending sequences. Have the database owner derive a safe allocation plan from the actual generator configuration. Never assume maximum ID plus one fits every case.

## Worked example

Rows through ID 800 were copied but an isolated target generator is still at its starting value. A new insert collides. Rehearse the approved allocation plan in a disposable clone, since probing a live sequence can consume values.

## Acceptance check

Generate multiple new records in the clone, including concurrent writers. Verify no existing or reserved ID is reused. Treat an unexplained allocation gap separately from a duplicate.

## Reference

[PostgreSQL • Logical replication restrictions](https://www.postgresql.org/docs/current/logical-replication-restrictions.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
