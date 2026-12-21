# P4-04 · Reconcile consistent snapshots under concurrent updates

**Suggested agent IDs** 45, 47, 10

**Deliverable** Snapshot and restart protocol

## Quick guidance

For PostgreSQL data migration, define one consistent source snapshot and a cutover boundary. Read Committed can observe different committed states across statements. Use a verified snapshot strategy, coordinate parallel readers and retry complete transactions after serialization failures.

## How to apply it

1. Record the source engine, isolation semantics, extraction watermark and target staging identity. Identify all tables that must agree. A target transaction cannot make separate source reads consistent. For a static backup, verify that all extracts share the same backup generation.
2. For a PostgreSQL source, consider Repeatable Read for a single read-only extraction transaction. Parallel sessions need coordinated snapshots or an equivalent frozen export. Define how later changes will be reconciled before any production switch.

## Worked example

When totals change during a reconciliation with concurrent writers, compare the transaction start times, snapshot markers and source keys before changing the conversion logic. Repeat on a frozen extract to isolate a timing difference.

A transfer moves 100 cents between two accounts while an export reads separate pages. A mixed snapshot can include the debit without the credit. Compare the test export to the declared before or after state, never a mixture.

## Acceptance check

In an isolated two-session fixture, each accepted export matches one coherent state. Retrying a failed transaction produces no duplicate records. Record any uncovered update interval.

## References

- [PostgreSQL • Transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html)

Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
