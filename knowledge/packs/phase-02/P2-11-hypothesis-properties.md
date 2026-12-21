# P2-11 · Retain minimal regression examples with Hypothesis

**Suggested agent IDs** 10, 40, 14

**Deliverable** Invariant catalog and regression fixture

## Quick guidance

For property-based testing, choose an invariant before writing generators. Generate representative valid and invalid cases separately. Compare results with an independent oracle and save a minimized failure as a named regression case. Report the actual test run and environment.

## How to apply it

1. Define domain limits, including empty input, minimum and maximum values, and any ordering rules. Use strategies that directly produce valid examples. Avoid discarding most generated values through broad filters.
2. Combine explicit examples with generated cases. For a parser, generate signed integer cents, render canonical decimal text independently and compare the parsed value to the original integer. Test malformed text separately.
3. When a failure shrinks, preserve the concrete example, failing property, versions and fixture. Reproduce it without relying on a local example database. After repair, rerun both the named example and the full property suite.

## Worked example

A ledger parser strips the sign from negative amounts. A small failing example may be -0.01. Save that as an explicit case and keep testing larger negative values, mixed signs and zero.

## Acceptance check

A sign-dropping implementation fails. The corrected implementation passes the stored case and generated checks. If Hypothesis is unavailable, record a missing test dependency.

## References

- [Hypothesis • Documentation](https://hypothesis.readthedocs.io/en/latest/)
- [Hypothesis quickstart](https://hypothesis.readthedocs.io/en/latest/quickstart.html)

Original theFactory guidance reviewed 2026-12-20. Check the target version before applying these recommendations. See the [pack index](README.md).
