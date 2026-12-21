# P25-20 · Preserve Oracle empty-string business rules in PostgreSQL

**Suggested agent IDs** 45, 47, 10

**Deliverable** Field-specific empty-string normalization table with aggregate and update checks

## Quick guidance

Preserve confirmed Oracle zero-length text behavior in selected PostgreSQL fields using NULLIF. Distinguish omitted updates, explicit empty strings, spaces and derived empty results.

## Migration mapping

Inventory nullable character columns and expressions whose source behavior treats zero-length input as null. For those PostgreSQL text fields, normalize supplied values with NULLIF(value, ''). Apply the same decision to approved expression outputs before aggregating. Leave whitespace intact unless the source explicitly trims it. Keep absent update fields separate from fields supplied with an empty value.

## Worked example

A report counts populated aliases across four rows containing null, empty text, a single space and Lake. After normalization the count is two. A separate note field intentionally permits empty text and keeps its original value. A substring expression producing zero characters receives the alias policy when used as an alias.

## Acceptance check

Compare source and target counts, null predicates and update readbacks. Submit an omitted alias, an empty alias and a blank alias against the same starting row in separate tests. Reject global trimming or conversions applied to unrelated columns.

Confirm the Oracle version and column types with a fixture. Oracle cautions that treatment of zero-length character values may change. Keep the intentional empty note as a separate target-only case.

## References

- [Oracle Database - Nulls](https://docs.oracle.com/en/database/oracle/oracle-database/26/sqlrf/Nulls.html)
- [PostgreSQL • Conditional expressions](https://www.postgresql.org/docs/current/functions-conditional.html)
