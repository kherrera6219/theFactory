# P21-06 · Prove range partition pruning at month boundaries

**Suggested agent IDs** 45, 55

**Deliverable** Partition boundary acceptance cases

## Quick guidance

Define monthly PostgreSQL range partitions with inclusive starts and exclusive ends in one declared time basis. Inspect plans for partition pruning under the deployed query form. Distinguish excluded partitions from partitions merely returning zero rows.

## How to apply it

Use typed bounds matching the partition key. Freeze the reporting zone and record how civil month boundaries map to instants. Review expression wrappers and prepared parameters. Capture plan-time and execution-time behavior when available.

## Acceptance criteria library

| Actor | Setup | Action | Expected result |
|---|---|---|---|
| Reporting client | Last instant before March and first March instant | Request February | Only February row returned |
| Reporting client | Same boundary | Request March | Only March row returned |
| DBA | Query spans both rows | Inspect accessed partitions | Both relevant partitions considered, unrelated scans explained |

## Worked example

A dashboard extracts a month number from every timestamp. Compare that plan with an equivalent lower bound and exclusive upper bound for the actual year. A month number without a year changes the result on multiyear data.

## Acceptance check

Keep output keys, converted bounds and partition names for each test. Fail on an omitted or double-counted boundary row. Route unexplained broad scans to query review.

## Reference

[PostgreSQL • Table partitioning](https://www.postgresql.org/docs/current/ddl-partitioning.html)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
