# P4-01 · Decode COBOL records before translating business rules

**Suggested agent IDs** 61, 63, 47

**Deliverable** Copybook-to-field map and byte fixtures

## Quick guidance

For COBOL migration, identify the compiler dialect, copybook revision, record boundaries, code page and field-level USAGE. Decode signed packed decimals with the approved layout and implied scale. Keep the raw bytes. Compare decoded fields and reject counts before translating business rules.

## How to apply it

1. Obtain an authorized snapshot, expanded COPY definitions, compiler options and a record description. Document fixed or variable length, framing, REDEFINES selectors, OCCURS counts, padding and offsets. Mark unresolved variants as blockers.
2. Decode text only in fields declared as text. For packed fields identify digit count, sign convention and decimal scale. Keep invalid bytes separate from numeric zero. Preserve display identifiers with leading zeros.

## Worked example

Use a synthetic PIC S9(3)V99 COMP-3 fixture under a declared C-positive and D-negative convention. Hex 00 12 5C represents +1.25 and 00 12 5D represents -1.25. A whole-record text conversion would corrupt these fields.

## Acceptance check

Both records decode correctly and total zero. A truncated final byte or an invalid digit yields a recorded rejection. Compare field values individually because opposite errors can cancel.

## References

- [IBM • Upgrading OS/VS COBOL source](https://www.ibm.com/docs/en/cobol-zos/6.4.0?topic=programs-upgrading-osvs-cobol-source)
- [IBM • Packed decimal sign conventions](https://www.ibm.com/docs/en/cobol-zos/6.4.0?topic=arithmetic-sign-representation-zoned-packed-decimal-data)

IBM references located through search excerpts only. Confirm the full manuals against the installed release before approving dialect-specific guidance. Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
