# P11-13 · Rehearse transfer of write authority and return decisions

**Suggested agent IDs** 55, 47, 02, 11

**Deliverable** Write ownership timeline and return decision tree

## Quick guidance

Define the writer of record at each cutover step. Distinguish rollback before a target write from recovery after new transactions arrive. Routing traffic back to stale data can strand accepted writes. Require a decision owner and tested reconciliation path.

## How to apply it

Prepare a rehearsal timeline covering interactive users, jobs, queues and delayed clients. Identify how to confirm old writers have stopped, how to verify target readiness and who can authorize each transition. Set stop conditions and a maximum decision window.

## Worked example

The new application accepts order 901 before a downstream failure. The old system ends at 900. Preserve the new order and associated effects, then assess an approved reverse reconciliation or forward recovery. A traffic flip alone cannot restore order 901.

## Acceptance check

Rehearse a failure before and after the first accepted target write. Demonstrate a single authoritative writer, no lost accepted orders and no duplicate external effects. Escalate when the return path is unproven.

## Reference

[AWS Prescriptive Guidance • Cutover stage](https://docs.aws.amazon.com/prescriptive-guidance/latest/best-practices-migration-cutover/cutover-stage.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
