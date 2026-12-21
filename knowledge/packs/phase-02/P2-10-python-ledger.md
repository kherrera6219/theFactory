# P2-10 · Preserve exact Python ledger values

**Suggested agent IDs** 14, 10, 47

**Deliverable** Numeric conversion policy and reconciliation tests

## Quick guidance

For a Python ledger import, parse decimal values from validated text, preserve sign and units, and define scale and rounding explicitly. Check non-finite values and bounds before aggregation. Test zero, refunds and unsupported precision against an independent integer-cent oracle.

## How to apply it

1. Pin the Python version and input format. Define separators, currency, character encoding, maximum magnitude, accepted signs and the policy on extra decimal places. Explicitly decide whether exponent notation and blank cells are allowed.
2. Use Decimal from the original validated string or an exact integer minor-unit parser. Avoid an intermediate float. Check finiteness and permitted scale before rounding. Size the decimal context for the largest supported aggregate or use bounded integer cents.
3. Keep source records unchanged. Reject malformed values with a safe row reference. Total each currency separately and compare with independent expected values. Do not publish partial totals as a complete reconciliation.

## Worked example

The fixture contains 1.25, -0.25 and 0.00 USD. Expected total is 100 cents. A fourth row of 0.001 is rejected under a two-decimal input rule. Changing the result by rounding silently would violate the contract.

## Acceptance check

Exact results match the signed cent fixture. Blank text, non-finite tokens, excessive precision and out-of-range values have explicit outcomes.

## References

- [Python • Standard library](https://docs.python.org/3/library/)
- [Python decimal arithmetic](https://docs.python.org/3/library/decimal.html)

Original theFactory guidance reviewed 2026-12-20. Check the target version before applying these recommendations. See the [pack index](README.md).
