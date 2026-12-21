# P17-02 · Cancel sibling tasks when a parallel mission stops

**Suggested agent IDs** 03, 04, 41, 49

**Deliverable** Cancellation and charge reconciliation log

## Quick guidance

Define the cancellation boundary for each task group. Stop admitting new work, record in-flight request identities and reconcile paid calls independently from task cancellation. A cancelled local await cannot confirm a remote request stopped.

## How to apply it

Use a task group for work that should fail together. Treat an optional review failure separately when policy permits independent progress. Perform cleanup in a finally block and propagate cancellation. Persist completed artifacts in isolated staging and reject late promotion to a cancelled mission.

## Worked example

An operator stops a mission while a render response is arriving. The local task exits. A late usage receipt is charged once against the request ID and the response stays outside the accepted release.

## Acceptance check

Simulate cancellation before send, after send and after receipt. Check that no worker publishes a cancelled revision and ambiguous charges remain pending until reconciled.

## Reference

[Python • asyncio tasks](https://docs.python.org/3/library/asyncio-task.html)

Original theFactory guidance prepared 2026-12-21. The fixture and decision criteria are local recommendations. See the [pack guide](README.md).
