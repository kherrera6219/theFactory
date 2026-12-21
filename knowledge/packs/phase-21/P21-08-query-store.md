# P21-08 · Isolate SQL Server plan regressions with Query Store

**Suggested agent IDs** 45, 49, 55

**Deliverable** Plan history and workload comparison

## Quick guidance

Use SQL Server Query Store to compare plan identities, time intervals, execution counts and weighted runtime measures for the same query. Separate changes in call volume and parameter mix from plan regressions. Check capture completeness before recommending intervention.

## How to apply it

Record database, query identity, plan IDs, capture settings, time zone and interval coverage. Include like execution types. Weight each interval average by its execution count. Compare workload composition and waits where supported.

## Troubleshooting tree

| Symptom | Discriminating check | Owner or stop condition |
|---|---|---|
| Execution count rises, cost per call flat | Confirm request volume | Application owner checks caller behavior |
| New plan and higher per-call cost | Replay representative parameters | DBA investigates reversible mitigation |
| Capture gaps or changed workload | Collect comparable observations | Stop attribution until evidence exists |

## Worked example

A query runs 100 times at 10 ms and then 300 times at 10 ms. Total execution time triples without a per-call change. A new plan that takes 40 ms at the same volume is a separate finding.

## Acceptance check

Check both scenarios, preserve the comparison window and record a removal condition for any temporary plan intervention. Do not infer tail percentiles from averages alone.

## Reference

[Microsoft • Query Store monitoring](https://learn.microsoft.com/en-us/sql/relational-databases/performance/monitoring-performance-by-using-the-query-store?view=sql-server-ver17)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
