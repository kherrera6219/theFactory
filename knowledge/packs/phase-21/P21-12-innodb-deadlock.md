# P21-12 · Recover an InnoDB deadlock without double posting

**Suggested agent IDs** 45, 59, 10

**Deliverable** Transaction retry decision tree

## Quick guidance

Identify the InnoDB deadlock victim and the operations that acquired locks in conflicting orders. Retry an aborted business transaction as a bounded unit. Distinguish deadlocks from lock wait timeouts and unknown commit outcomes before replaying any work.

## How to apply it

Use synthetic account pairs and captured diagnostic metadata. Record transaction boundaries and externally visible effects. Standardize resource acquisition order where practical, keep transactions short and inspect indexes used to select affected rows.

## Troubleshooting tree

| Symptom | Discriminating check | Owner or stop condition |
|---|---|---|
| Confirmed victim rollback | Re-read state in a fresh transaction | Service owner applies a bounded retry |
| Lock wait timeout | Verify rollback scope and transaction state | DBA checks deployment settings |
| Commit result unknown | Reconcile operation identity first | Stop automatic replay until resolved |

## Worked example

Two transfers touch accounts A and B in opposite orders. A controlled fixture induces a deadlock. The victim retries with the same transfer identity and obtains resources in the agreed order. External notifications deduplicate independently.

## Acceptance check

Check final balances, one posting per transfer and one intended notification. Verify the retry budget stops recurring contention. A timeout with uncertain state must not trigger a duplicate debit.

## Reference

[MySQL 8.4 • InnoDB deadlocks](https://dev.mysql.com/doc/refman/8.4/en/innodb-deadlocks-handling.html)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
