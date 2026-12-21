# P25-17 · Port VBA Currency fields to a fixed-point ledger

**Suggested agent IDs** 65, 45, 47

**Deliverable** Scaled integer mapping with signed endpoint and excess-precision fixtures

## Quick guidance

Map VBA Currency values to signed integers scaled by 10,000. Validate decimal precision and range before conversion and preserve the smallest positive and negative units in round-trip tests.

## Migration mapping

Capture the source field type and whether an export preserves all four fractional digits. Parse its agreed decimal notation exactly. Multiply by 10,000 in a wider decimal representation and require an integral result within signed 64-bit bounds before narrowing. Record the scale alongside the target column definition so report code can restore the original unit.

## Worked example

The source fixture contains 12.3400, -0.0001 and 0.0001. Store 123400, -1 and 1 respectively. A text import of 0.00015 cannot be represented exactly. Send that row to the exception queue with its source identifier. Reject 922337203685477.5808 because the scaled positive integer exceeds capacity.

## Acceptance check

Read every accepted value back at four decimal places and compare signed units against the VBA harness. Include both range endpoints. Verify rejected inputs leave prior values intact and cannot be mistaken for posted zeroes.

## Reference

[Microsoft VBA Currency data type](https://learn.microsoft.com/en-us/office/vba/language/reference/user-interface-help/currency-data-type)
