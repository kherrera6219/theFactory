# P11-08 · Compare NULL and zero with a null-aware SQL filter

**Suggested agent IDs** 47, 45, 10

**Deliverable** Null-aware column discrepancy matrix

## Quick guidance

For row-level reconciliation, pair unique business keys before comparing values. Use PostgreSQL IS DISTINCT FROM for nullable fields. Ordinary inequality can yield unknown, causing a changed value to disappear from a filtered result.

## How to apply it

Check key uniqueness and missing records before field comparisons. Use explicit row-presence indicators to distinguish an absent row from an existing row of nulls. Record field names, approved transformation rules and redacted locators for discrepancies.

## Worked example

A source discount is unknown and the target discount is zero. The expression NULL <> 0 does not produce true. A null-aware comparison flags the change. If both values are NULL they agree under this comparison policy.

## Acceptance check

Compare null/null, null/zero, zero/null, equal values, different values and a missing record. Keep missing-row counts separate from changed-field counts.

## Reference

[PostgreSQL • Comparison operators](https://www.postgresql.org/docs/current/functions-comparison.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
