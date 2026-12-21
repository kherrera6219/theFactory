# P21-03 · Read PostgreSQL execution plans before changing a query

**Suggested agent IDs** 45, 49

**Deliverable** Before-and-after query scorecard

## Quick guidance

Review PostgreSQL plans on identical fixtures and parameter sets. Separate estimated cost from elapsed time. Inspect actual row counts per loop, buffer activity and spill indicators. EXPLAIN ANALYZE runs the statement, so use an authorized read-only query on isolated test data.

## How to apply it

Record server release, dataset, statistics, query text, parameters and cache protocol. Compare the same output projection and order. Account for repeated inner scans using rows per loop and loop counts. Do not add inclusive parent and child timings.

## Quality scorecard

| Measure | Evidence | Decision |
|---|---|---|
| Output identity | Exact ordered keys for deterministic output | Mandatory |
| Repeated work | Inner rows per loop multiplied by loops | Explain unexpected amplification |
| Buffer activity | Shared reads and hits per execution | Compare like cache states |
| User latency | Repeated median and upper percentile | Predeclare a workload budget |

## Worked example

In a synthetic 100-run comparison, both plans return the same 80 keys. Median time falls from 32 to 18 ms but p95 rises from 70 to 96 ms against an 80 ms ceiling. The performance owner holds the change.

## Acceptance check

Repeat with sparse and dense parameters. Include run count, plan artifacts and excluded background work. No pass if results differ or the chosen tail budget is missed.

## Reference

[PostgreSQL • Using EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
