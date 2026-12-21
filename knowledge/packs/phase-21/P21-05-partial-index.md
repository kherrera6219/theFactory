# P21-05 · Choose a partial index for active work only

**Suggested agent IDs** 45, 49

**Deliverable** Queue index decision matrix

## Quick guidance

Consider a PostgreSQL partial index when a stable, selective predicate identifies frequently read work. Verify the planner can establish that actual queries imply its predicate. Measure both pending-job selection and the write cost of changing status.

## How to apply it

Capture the real prepared query, plan mode, selected columns, queue depth and job churn. A generic parameter for status may prevent the planner from proving a specific predicate. Confirm with real representative plans in a test environment.

## Decision matrix

| Option | Best fit | Tradeoff |
|---|---|---|
| Full index | Several states are queried frequently | Larger index covers more cases |
| Partial index restricted to pending jobs | Pending subset stays small | Updates entering or leaving the subset require maintenance |
| No added index | Small table or infrequent lookup | Reassess if scan cost increases |

## Worked example

A queue retains one million finished jobs and 600 pending. A dedicated pending query may benefit from a partial index on priority and job ID. The all-state dashboard requires a separate evaluation.

## Acceptance check

Compare disk footprint, dequeue p95, update throughput and plans for both prepared and literal forms. Confirm the worker still receives the correct next job under ties.

## Reference

[PostgreSQL • Partial indexes](https://www.postgresql.org/docs/current/indexes-partial.html)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
