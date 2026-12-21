# P11-01 · Preserve the distinction between blank text and missing fields

**Suggested agent IDs** 47, 45, 40

**Deliverable** CSV parsing contract and reject register

## Quick guidance

For CSV conversion, freeze the delimiter, quoting, escape, null marker, header policy and encoding. PostgreSQL COPY in default CSV mode treats an unquoted empty field as NULL and a quoted empty field as empty text. A parser that discards quote information can destroy this distinction.

## How to apply it

Inspect the producer contract before choosing the loader settings. Track logical records separately from physical lines because quoted fields can contain newlines. Record malformed rows by safe locator and reason. Never infer missing values from a spreadsheet display.

## Worked example

Under the default PostgreSQL CSV contract, rows `A,` and `B,""` have distinct final values. If a source uses a custom sentinel instead, map it explicitly and verify a literal sentinel survives round-trip.

## Acceptance check

Import two distinct empties, a quoted comma, an escaped quote and a multiline field. Compare typed values and logical row counts. Stop if the source rules cannot distinguish required states.

## Reference

[PostgreSQL • COPY](https://www.postgresql.org/docs/current/sql-copy.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
