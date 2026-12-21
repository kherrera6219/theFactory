# P11-02 · Detect identity collisions during Unicode conversion

**Suggested agent IDs** 47, 53, 45

**Deliverable** Normalization policy and collision ledger

## Quick guidance

Separate human-readable labels from opaque identifiers. Test Unicode normalization and the target comparison rules independently. Preserve the original representation and surface collisions before creating a new uniqueness constraint.

## How to apply it

Agree which fields permit normalization. Distinguish canonical equivalence from compatibility folding and case-insensitive collation. Group source IDs by the proposed destination key. Require an explicit mapping decision for every many-to-one group. Never merge records on visual similarity alone.

## Worked example

A composed é and the sequence e plus combining acute accent normalize to the same NFC text. Two distinct source accounts must keep distinct identities even if their search labels become identical.

## Acceptance check

Verify canonical equivalents, a deliberately distinct pair and a case-only difference. Each source ID remains traceable or has an approved merge record.

## Reference

[Unicode • Normalization forms](https://unicode.org/reports/tr15/)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
