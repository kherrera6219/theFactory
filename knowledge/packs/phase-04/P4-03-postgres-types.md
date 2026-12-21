# P4-03 · Map legacy fields to PostgreSQL without silent changes

**Suggested agent IDs** 45, 47

**Deliverable** Field crosswalk and reconciliation report

## Quick guidance

Build a PostgreSQL type map from actual source values. Preserve identifier formatting, decimal precision, scale, null semantics, text encoding and timestamp meaning. Check rejected records and per-key totals before accepting a migrated snapshot.

## How to apply it

1. Profile a read-only sample for maximum length, distinct representations of missing values, duplicate keys and unusual characters. Distinguish binary payloads from text, calendar dates from instants and identifier digits from amounts.
2. Stage the original representation alongside parsed values. Validate precision and scale before inserting into a constrained numeric column that could round the input. Preserve source time zone labels separately when they matter. Document every approved conversion.

## Worked example

For fixed width exports, keep account IDs as strings. Document how trailing padding should be removed and which spaces are meaningful. Store exact currency amounts as validated decimal values or integer minor units with an explicit currency code.

Account 0007 is distinct from 7 under the source contract. Use a text key. For a USD field requiring two decimal places, accept 1.25 and reject 1.255 before storage unless an approved rounding rule exists.

## Acceptance check

Verify leading zeros, empty versus null, non-ASCII text and out-of-scale amounts. Reconcile accepted plus rejected record counts against the source and compare totals per currency.

## References

- [PostgreSQL • Data types](https://www.postgresql.org/docs/current/datatype.html)
- [PostgreSQL • Numeric types](https://www.postgresql.org/docs/current/datatype-numeric.html)

Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
