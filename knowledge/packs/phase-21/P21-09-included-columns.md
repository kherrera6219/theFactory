# P21-09 · Select included columns for a SQL Server covering index

**Suggested agent IDs** 45, 49

**Deliverable** Covering index cost matrix

## Quick guidance

Separate SQL Server nonclustered index keys used for filtering or ordering from nonkey included columns used for projection. Compare lookup cost against leaf size, update overhead and actual selectivity before approving a covering index.

## How to apply it

Capture the common query, existing clustered key, result width and update rate. Inspect whether key lookups dominate the baseline. A column included only for output does not provide an additional sorted seek key.

## Decision matrix

| Option | Best fit | Tradeoff |
|---|---|---|
| Narrow key | Few matching rows | Cheap maintenance, possible repeated base lookups |
| Key plus included columns | Frequent narrow projection | Fewer lookups, larger leaf pages |
| Wide key or large included payload | Rare wide response | Assess a separate detail query first |

## Worked example

For recent orders by account, compare a key on account and order date with the same key including amount and status. Do not add the full receipt body when the list never displays it.

## Acceptance check

Verify matching rows, ordering, lookup operators and logical reads. Exercise status updates and measure additional writes and space. The DBA records why one alternative meets the workload budget.

## Reference

[Microsoft • Included columns](https://learn.microsoft.com/en-us/sql/relational-databases/indexes/create-indexes-with-included-columns?view=sql-server-ver17)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
