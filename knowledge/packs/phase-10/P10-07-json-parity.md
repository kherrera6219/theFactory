# P10-07 · Compare JSON payloads without erasing contract differences

**Suggested agent IDs** 59, 10, 46

**Deliverable** JSON field and sequence comparison report

## Quick guidance

Compare JSON objects by unique member names and arrays by ordered elements unless a field contract explicitly differs. Keep missing, null, false and zero distinct. Reject ambiguous duplicate keys before a parser silently drops them.

## How to apply it

1. Decide whether consumers require structural or exact byte equality. Preserve raw bytes and validate the expected encoding. Use a parser capable of detecting duplicate names and preserving numeric precision required by the data contract.
2. Report the first differing path, value types and safe summary. Treat numeric strings as strings. Specify whether alternate numeric spellings compare equally. Never sort every array to silence a failing fixture.

## Worked example

The source returns two ordered results and an explicit null cursor. The replacement reverses the results and omits cursor. Object key order is irrelevant, but both observable differences must be recorded.

## Acceptance check

Reordered object members pass structural comparison. Duplicate names, a missing cursor, reversed rows and a rounded large integer each produce an explicit finding.

## Reference

[IETF • RFC 8259](https://www.rfc-editor.org/rfc/rfc8259.html)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
