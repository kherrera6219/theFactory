# P12-10 · Protect critical traffic from slow background work

**Suggested agent IDs** 49, 55, 44

**Deliverable** Capacity allocation and overload policy

## Background exports starving interactive connections

Use bulkhead isolation to reserve capacity for critical workloads. Bound queues and concurrency per class. Check shared lower-level resources as well as worker counts.

## How to apply it

Measure how many connections, threads and queue slots tasks hold. Plan limits across replicas against the actual upstream budget. Choose a reject, wait or defer action for a saturated class.

## Worked example

Divide twelve available connections between exports and interactive lookups. If both pools share one saturated worker queue, exports can still starve lookups. Test both constraints.

Trace incoming requests through the shared connection pool. Under an export backlog, reserve interactive capacity and cap background concurrency. Verify that canceled exports return their connections and that an ordinary interactive request still meets its latency target.

## Acceptance check

Saturate the export path in a fixture. Verify interactive latency meets its target and canceled jobs release resources.

## Reference

[Microsoft • Bulkhead](https://learn.microsoft.com/en-us/azure/architecture/patterns/bulkhead)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
