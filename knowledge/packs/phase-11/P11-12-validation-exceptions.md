# P11-12 · Decide whether migration validation is actually complete

**Suggested agent IDs** 47, 10, 60

**Deliverable** Validation exception register and coverage decision

## Quick guidance

Separate matched records, failures, pending checks, suspended comparisons and excluded scope. For AWS DMS review table-level validation states and row counters against the agreed migration population. An empty failure count alone cannot prove complete coverage.

## How to apply it

Map provider statuses to a review ledger without adding overlapping counters. Record the validation time, task scope, unsupported types and active changes. Investigate unmatched keys using synthetic or authorized redacted evidence. Restart the appropriate checks after fixes.

## Worked example

A table has 10,000 eligible rows. Independent review shows 9,980 compared and 20 awaiting verification. Zero known mismatches describes only the compared subset. The remaining 20 require follow-up before declaring complete coverage.

## Acceptance check

Exercise a pending row, an excluded table and a confirmed mismatch. Require a disposition, owner and repeat-check result for every outstanding group.

## Reference

[AWS DMS • Data validation](https://docs.aws.amazon.com/dms/latest/userguide/CHAP_Validating.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
