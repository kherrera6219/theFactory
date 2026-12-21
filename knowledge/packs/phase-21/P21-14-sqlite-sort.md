# P21-14 · Diagnose SQLite temporary sorting in desktop lists

**Suggested agent IDs** 45, 48, 49

**Deliverable** Desktop list sort diagnosis

## Quick guidance

Use SQLite EXPLAIN QUERY PLAN to separate row lookup from sorting. A temporary B-tree for ORDER BY can show that the chosen access path does not supply the requested order. Compare a compatible index with the existing plan on representative devices.

## How to apply it

Record SQLite version, query bindings, collation, sort directions, limit and list size. Inspect whether filtering is selective and whether a deterministic secondary key exists. Avoid treating the textual plan format as a stable machine interface.

## Troubleshooting tree

| Symptom | Discriminating check | Owner or stop condition |
|---|---|---|
| Temporary sort and broad scan | Compare a combined filter and ordering index | Database owner checks selectivity |
| Temporary sort after a selective lookup | Check direction and collation | UI owner confirms intended order |
| Sort gone, UI still slow | Measure rendering separately | Stop adding indexes without evidence |

## Worked example

A task list filters by workspace and sorts by updated time then ID. Two tasks share a timestamp. Trial an index aligned to workspace and both ordering fields to preserve stable pages.

## Acceptance check

Compare ordered IDs, plan shape, first-page latency and update cost on the target device. Check ties across adjacent pages before accepting a faster plan.

## Reference

[SQLite • EXPLAIN QUERY PLAN](https://www.sqlite.org/eqp.html)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
