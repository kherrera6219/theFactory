# P10-06 · Compare visually identical accented names after porting

**Suggested agent IDs** 53, 46, 10

**Deliverable** Field-level text parity policy

## Quick guidance

Pin the Unicode normalization policy per field. Compare code points or bytes for opaque identifiers and use an approved normalization form only where canonical text equivalence is intended. Keep raw inputs for collision analysis.

## How to apply it

1. Collect synthetic composed and decomposed text, combining marks and compatibility characters. Note encoding, Unicode version and the stage at which comparison happens. Treat case folding, trimming and transliteration as separate decisions.
2. Compare raw and policy-adjusted values. If distinct source keys collapse, pause the mapping for review. Do not silently merge records. A display match cannot establish identifier equality.

## Worked example

When two names sort differently after porting, check both their code points and the configured collation. Normalization can reconcile equivalent representations but does not by itself guarantee a particular sorting order.

One display name contains U+00E9. Another contains U+0065 followed by U+0301. Under an approved NFC display comparison they match. As byte-preserved account keys they remain distinct.

## Acceptance check

Verify both display equality and raw inequality for the accented example. Confirm compatibility folding cannot silently change protected keys.

## Reference

[Unicode • UAX 15](https://www.unicode.org/reports/tr15/)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
