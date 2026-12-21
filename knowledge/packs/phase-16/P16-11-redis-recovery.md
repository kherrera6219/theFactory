# P16-11 · Classify Redis recovery data before resuming workers

**Suggested agent IDs** 55, 48, 03

**Deliverable** Redis state classification and reconciliation record

## Quick guidance

Inventory Redis persistence mode, actual snapshot or append-only file generation and the role of each key family. Separate rebuildable caches from durable work and coordination state. Reconcile jobs with authoritative receipts before restarting consumers.

## How to apply it

1. Record the deployed Redis version, persistence settings, recent persistence health and which files belong to one consistent generation. Distinguish scheduled snapshots from append-only logging and the configured synchronization policy. Treat a cache-only instance as a different recovery case.
2. In a disposable recovery environment keep consumers and outbound integrations paused. Compare restored jobs, leases, expirations and completion identities against the durable ledger. Quarantine ambiguous work for review. Rebuild only data with a verified owner and source.

## Worked example

A snapshot contains a pending export whose publication receipt was committed later in PostgreSQL. The recovered worker must recognize the completed operation before attempting another publication. A missing optional cache entry can be regenerated.

## Acceptance check

Use synthetic pending, completed and expired jobs. No duplicate side effect occurs. Missing persistence or unresolved work is recorded as a recovery gap with an owner.

## Reference

[Redis • Persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
