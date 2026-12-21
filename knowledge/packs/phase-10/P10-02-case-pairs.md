# P10-02 · Pair source and target runs by immutable case ID

**Suggested agent IDs** 40, 10, 46

**Deliverable** Paired fixture coverage matrix

## Quick guidance

Pair every source and replacement run by stable test case ID, fixture revision and input digest. Do not pair by completion order. Report missing runs, duplicates and substitutions separately from behavioral mismatches.

## How to apply it

1. Define a case catalog including normal input, an empty record, a boundary, a rejected value and a recovery attempt. Generate both test selections from this catalog. Make per-run copies of mutable inputs.
2. Require one selected terminal result per side for each case. Keep retry attempts under the same case with different attempt IDs. Compare input identity before comparing outputs. Report skipped or unexecuted cases in the denominator.

## Worked example

The original completes A then B. The candidate completes B then A. Matching by index would report two false failures. Matching by case ID reveals that B used yesterday’s fixture and needs rerunning.

## Acceptance check

Shuffling results preserves verdicts. Removing B, duplicating A or changing one input produces three distinct evidence issues.

## Reference

[pytest • Parametrization](https://docs.pytest.org/en/stable/how-to/parametrize.html)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
