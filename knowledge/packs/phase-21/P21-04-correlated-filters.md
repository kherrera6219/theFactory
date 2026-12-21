# P21-04 · Correct correlated-column selectivity estimates

**Suggested agent IDs** 45, 49

**Deliverable** Selectivity diagnostic tree

## Quick guidance

For PostgreSQL planner errors on correlated columns, compare single predicates against the conjunction. Check statistics freshness first. Evaluate extended dependency or multicolumn frequency statistics for matching workloads, then measure estimates on parameter pairs outside the tuning set.

## How to apply it

Find the earliest large divergence between estimated and actual rows in a representative plan. Check skew, sampling and predicate form. Dependency statistics cannot model every incompatible pair or arbitrary range condition.

## Troubleshooting tree

| Symptom | Discriminating check | Owner or stop condition |
|---|---|---|
| One predicate already inaccurate | Refresh representative statistics in a clone | DBA checks sampling |
| Each alone accurate, combined estimate poor | Inspect correlation and frequent pairs | DBA trials extended statistics and ANALYZE |
| Estimates accurate, duration still high | Inspect actual waits and I/O | Performance owner stops statistics tuning |

## Worked example

A city filter matches 10 percent of addresses. One ZIP inside it matches 1 percent. Independent multiplication predicts 0.1 percent, yet the actual intersection is 1 percent. Measure the effect of combining statistics.

## Acceptance check

Compare unseen common and rare combinations plus a mismatched pair. Keep a candidate only if representative estimates improve without unacceptable maintenance cost.

## Reference

[PostgreSQL • Planner statistics](https://www.postgresql.org/docs/current/planner-stats.html)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
