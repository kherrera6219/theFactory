# P11-14 · Measure recovery from a base backup and archived changes

**Suggested agent IDs** 55, 45, 47

**Deliverable** Restore drill report and measured recovery gap

## Quick guidance

A PostgreSQL point-in-time recovery rehearsal needs a compatible base backup and a continuous archive of required write-ahead log segments. Define the target point, tolerated data loss and recovery time before the drill. Verify application records after recovery.

## How to apply it

Use an authorized isolated restore environment. Record backup identity, timeline, version, archive coverage and required configuration. Prevent restored jobs from reaching production services. Measure elapsed time through application validation, including environment preparation and service checks.

## Worked example

A synthetic ledger has a committed marker A before the recovery boundary and marker B after it. A successful restore contains A and excludes B under the chosen recovery semantics. Record any approved post-boundary changes that would require replay.

## Acceptance check

Verify marker placement, representative queries, record totals and service startup. Simulate an archive gap separately. A missing segment must produce a blocked result rather than an assumed recovery point.

## Reference

[PostgreSQL • Continuous archiving and point-in-time recovery](https://www.postgresql.org/docs/current/continuous-archiving.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
