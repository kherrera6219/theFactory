# P17-07 · Recover an abandoned task without accepting stale output

**Suggested agent IDs** 03, 07, 55

**Deliverable** Lease generation and recovery trace

## Quick guidance

Claim pending jobs atomically and assign a lease generation to each attempt. A worker that loses its lease must not publish stale output. Use SKIP LOCKED for queue consumers only where skipping busy rows is acceptable.

## How to apply it

Select and mark work in a short transaction. Commit before calling a model. Renew only the active lease. On expiry reconcile possible external effects before resending. Condition completion on current owner, generation, state and validity. Make each external publication idempotent.

## Worked example

Worker A pauses. B claims the expired task with a new generation. A returns first. Its stale receipt is retained for cost reconciliation but cannot replace the current candidate.

## Acceptance check

Simulate two workers, lease expiry and a late return. Only one publication is accepted. Skip-locked reads must not serve as proof that every job is complete.

## Reference

[PostgreSQL • SELECT locking clauses](https://www.postgresql.org/docs/current/sql-select.html)

Original theFactory guidance prepared 2026-12-21. The fixture and decision criteria are local recommendations. See the [pack guide](README.md).
