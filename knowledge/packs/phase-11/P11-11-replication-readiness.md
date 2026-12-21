# P11-11 · Prove replication catch-up at a cutover watermark

**Suggested agent IDs** 55, 47, 45

**Deliverable** Watermark receipts and readiness decision

## Quick guidance

Distinguish replication telemetry from evidence that the target applied a final committed watermark. Inspect subscription state and worker coverage. A quiet stream, missing worker or stale dashboard can resemble successful catch-up.

## How to apply it

Define the expected subscriptions and synchronization state. Review pg_stat_subscription in the documented server version and corroborate it with target-visible evidence. Under an approved rehearsal, drain writers, record the final source marker per independent stream and verify its arrival and earlier required changes.

## Worked example

One of two streams has no recent traffic. A dashboard reports zero delay on the active stream only. A test marker appears in orders but does not reach payments. Hold the handoff and investigate the missing stream.

## Acceptance check

Verify normal catch-up, a stopped worker and a deliberately omitted table. A marker on one stream cannot authorize a switch for another. Require reconciliation of the frozen data window.

## Reference

[PostgreSQL • Logical replication monitoring](https://www.postgresql.org/docs/current/logical-replication-monitoring.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
