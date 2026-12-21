# P20-09 · Delay Django side effects until a transaction commits

**Suggested agent IDs** 14, 45

**Deliverable** Implementation pattern for Django 5.2 transactions

## Quick guidance

For Django 5.2, use transaction.on_commit for noncritical work that should run only after a successful commit on the selected database connection. A callback registered inside a rolled-back savepoint is discarded. Callback failure cannot undo a completed commit.

## Implementation pattern

Use Django 5.2 on_commit for noncritical callbacks and observe nested rollback and successful commit separately.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Choose the correct connection alias. Register after the relevant write in the atomic block. Test callback capture or a real transaction boundary explicitly, since a rollback-wrapped test may never commit. |
| Counterexample | Outside a transaction with autocommit enabled the callback can run immediately. A process can stop after commit but before callback completion. Use a durable handoff for mandatory delivery. |

## Worked example

An outer transaction updates item A and schedules cache invalidation. An inner block changes B and schedules another callback, then rolls back to its savepoint. Only A should be invalidated after the outer commit.

## Acceptance check

Record callback order on success, nested rollback and complete rollback. Assert the database state independently of the observed callbacks.

## Reference

[Django 5.2 transactions](https://docs.djangoproject.com/en/5.2/topics/db/transactions/)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
