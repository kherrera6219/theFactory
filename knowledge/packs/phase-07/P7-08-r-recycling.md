# P7-08 · Detect silent vector recycling and missingness in R

**Suggested agent IDs** 33

**Deliverable** R shape, key and missingness checks

## Quick guidance

In R, verify lengths, row identities, factor levels and missing-value semantics before vectorized operations. Exact-multiple recycling can produce plausible but unintended results without warning. Pin the R release, packages, locale and random seed for reproducible comparisons.

## How to apply it

Join by keys where identity matters. Allow scalar expansion only when the contract specifies it. Check factors against their labels instead of treating internal integer codes as measurements. Specify how NA, NaN and empty groups affect denominators.

## Worked example

Four account balances multiplied by two unrelated exchange rates reuse the rates in alternating order. Require one matched rate per account or an explicitly shared scalar. A missing rate should remain visible in reconciliation.

## Acceptance check

Test unequal lengths of four and two, shuffled rows, an unknown factor level and an all-missing group. Compare totals and reported missing counts in a clean session.

## References

- [R Project • Manuals](https://cran.r-project.org/manuals.html)
- [Focused reference](https://cran.r-project.org/doc/manuals/r-release/R-intro.html)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
