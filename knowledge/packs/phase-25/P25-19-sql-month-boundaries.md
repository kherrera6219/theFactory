# P25-19 · Translate SQL Server month-boundary counts to PostgreSQL

**Suggested agent IDs** 45, 47, 46

**Deliverable** Calendar month index mapping and paired source-target timezone cases

## Quick guidance

Reproduce SQL Server month-boundary counting in PostgreSQL for a documented business time zone. Compare calendar month indices across end-of-month, reversed and cross-zone fixtures.

## Migration mapping

Confirm that the source rule counts crossed month boundaries rather than completed months of elapsed time. Record the timestamp types and the zone actually used by the source query. For PostgreSQL timestamptz inputs, project each instant into that agreed zone with AT TIME ZONE. Compute an integer index as twelve times the extracted year plus the extracted month, then subtract start from end.

## Worked example

In UTC, January 31 at 23:59 through February 1 at 00:01 crosses one boundary. Reversing the pair gives minus one. In Los Angeles both instants belong to January, yielding zero for a source contract using that local calendar.

## Acceptance check

Compare paired queries with identical typed inputs, including a December rollover, a same-month pair and a null endpoint. Vary the PostgreSQL session zone. Investigate any changed result before migrating reports or accepting mixed-offset records.

## Reference

[PostgreSQL • Date and time functions](https://www.postgresql.org/docs/current/functions-datetime.html)
