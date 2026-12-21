# P21-10 · Choose statement or transaction snapshots in SQL Server

**Suggested agent IDs** 45, 44, 10

**Deliverable** Two-session isolation acceptance cases

## Quick guidance

SQL Server read committed snapshot gives versioned statement-level reads under READ COMMITTED. SNAPSHOT isolation can provide a consistent view across a transaction. Select the required boundary explicitly and test update conflicts separately from ordinary read behavior.

## How to apply it

Record database options and connection isolation. In an isolated fixture, start a reader and perform its first read before another session commits an update. Repeat the same predicate without changing the reader’s transaction. Avoid lock hints that change the intended behavior.

## Acceptance criteria library

| Actor | Setup | Action | Expected result |
|---|---|---|---|
| Report reader | READ COMMITTED with row versioning | Reread after concurrent commit | Second statement sees new committed value |
| Report reader | SNAPSHOT enabled and selected | Repeat the sequence | Both reads retain the starting view |
| Editor | Stale SNAPSHOT row | Attempt conflicting update | Handle conflict and re-evaluate from a fresh transaction |

## Worked example

The report reads 12 available units. A writer commits a reduction to 9. The two report designs should explicitly choose whether the second section sees 12 or 9. Neither selection authorizes a later sale automatically.

## Acceptance check

Record session options, ordered timestamps, returned values and conflict handling. If the target lacks a required database option, mark the case unavailable rather than changing production settings.

## Reference

[Microsoft • Transaction locking and row versioning](https://learn.microsoft.com/en-us/sql/relational-databases/sql-server-transaction-locking-and-row-versioning-guide?view=sql-server-ver17)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
