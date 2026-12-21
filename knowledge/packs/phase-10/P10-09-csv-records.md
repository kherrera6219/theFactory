# P10-09 · Compare logical CSV records across quoting conventions

**Suggested agent IDs** 47, 46, 40

**Deliverable** CSV dialect and logical row comparison

## Quick guidance

Parse CSV using a declared dialect before comparing records. State encoding, delimiter, quote escaping, header policy, line endings and treatment of empty fields. Quoted embedded newlines can make physical line counts misleading.

## How to apply it

1. Use the producer contract. RFC 4180 documents a common convention, while other exports may vary. Compare headers, field count and values in the agreed order. Retain a byte-level check where necessary.
2. Preserve leading zeros, significant spaces and empty strings. Define any null sentinel explicitly. Reject malformed quoting without accepting partial trailing records. Report a logical record index and column name.

## Worked example

A note contains a line break and a comma inside one quoted field. A line-by-line splitter invents an extra customer. A parser reads one customer with a multiline note.

## Acceptance check

Test a doubled quote, multiline field, leading-zero key and final empty field. Detect a changed note even if the total number of records stays constant.

## Reference

[IETF • RFC 4180](https://www.rfc-editor.org/rfc/rfc4180.html)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
