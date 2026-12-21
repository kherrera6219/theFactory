# P21-07 · Reconcile PostgreSQL logical replication conflicts

**Suggested agent IDs** 45, 55, 47

**Deliverable** Subscriber discrepancy decision tree

## Quick guidance

Diagnose logical replication conflicts separately from transport lag. A constraint violation can stop apply, while an incoming update or delete for a missing subscriber row can be skipped. Resolve discrepancies by the intended source of truth before restoring reader trust.

## How to apply it

Capture the publication scope, table key, relevant positions, publisher and subscriber versions, sanitized conflict details and any authorized local-write history. Use server-version-specific logs and counters. A moving position alone cannot prove row equivalence.

## Troubleshooting tree

| Symptom | Discriminating check | Owner or stop condition |
|---|---|---|
| Apply stopped on uniqueness | Compare both row identities and write origins | Database owner resolves ownership before controlled replay |
| Apply moves, row differs | Review missing-row events and filtering | Data owner reconciles affected keys |
| No authoritative version | Quarantine affected reads | Escalate without silently skipping transactions |

## Worked example

A local test insert reused account 77. A later source insert now conflicts. Separately an update to account 80 encounters a missing local row. Treat the stopped and advancing cases as different operational incidents.

## Acceptance check

In an isolated replica rehearsal verify both cases and compare affected rows at the agreed recovery boundary. Check related operations in the same transaction before declaring reconciliation.

## Reference

[PostgreSQL • Logical replication conflicts](https://www.postgresql.org/docs/current/logical-replication-conflicts.html)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
