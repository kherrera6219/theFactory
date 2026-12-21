# P25-04 · Reproduce mainframe record collation in a Java comparator

**Suggested agent IDs** 63, 26, 70

**Deliverable** Mainframe and Java sorted record sequences with rank table and duplicate checks

## Quick guidance

Verify Java record sorting against a mainframe export with an explicit character rank table, fixed key width and equal-key policy. Preserve duplicates and significant padding.

## Acceptance criteria library

The migration tester obtains a sorted source extract with stable record IDs, its collation definition, key widths and equal-key settings. Build a Java Comparator over unsigned source-byte ranks for this single-byte file. Compare fields in source priority order and stop at the first unequal rank. Confirm how short input is padded before comparing.

## Worked example

A test table ranks space before lowercase a, then uppercase A, then digit 1. Sort two-byte keys a-space, A-space, a-space and 1-space. When the source preserves ties, a stable list sort must return input IDs 1, 3, 2, 4. A sorted set using only the comparison key can lose ID 3.

## Acceptance check

Compare complete ID sequences and multiplicities. Exercise a key ending in a significant nonblank and check comparator symmetry and transitivity on triples. Reject unmapped byte ranks or undocumented tie ordering before approving the export.

## Reference

[Oracle JDK 21 • Comparator](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/Comparator.html)
