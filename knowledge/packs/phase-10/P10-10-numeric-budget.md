# P10-10 · Choose an error budget for floating-point comparisons

**Suggested agent IDs** 31, 46, 10

**Deliverable** Numerical comparison budget and maximum deviation

## Quick guidance

Choose absolute and relative tolerances from the domain before inspecting candidate results. Use exact comparisons for discrete values. Declare units, shape and a policy for non-finite results before evaluating floating-point parity.

## How to apply it

1. For a symmetric finite-value check, compare the absolute difference to the larger of the absolute tolerance and the relative tolerance times the larger input magnitude. Record why this rule fits the consumer. A reference-relative contract needs a different rule.
2. Check shape and element alignment first. Report the worst location and both raw values. Handle NaNs and infinities explicitly. Never let an average conceal a single unacceptable deviation.

## Worked example

With a synthetic absolute tolerance of 0.001 and relative tolerance of 0.0001, zero versus 0.0005 passes. At 10,000 a difference of 0.5 also passes. A count of 99 versus 100 still fails an exact count rule.

## Acceptance check

Verify one inside and one outside each threshold. A mismatched shape or unexpected non-finite result fails independently of the scalar budget.

## Reference

[Python • PEP 485](https://peps.python.org/pep-0485/)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
