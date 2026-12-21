# P25-03 · Preserve COBOL midpoint rounding in C# decimal rules

**Suggested agent IDs** 63, 27, 46

**Deliverable** Signed midpoint and neighboring-value test table with assignment scales

## Quick guidance

Map a documented COBOL midpoint rule to C# decimal rounding. Compare signed ties, nearby non-ties and repeated assignments to expose both default midpoint behavior and double rounding.

## Migration mapping

Record the source statement's rounding mode and the scale of the receiving item. Check whether intermediate assignments occur before the final store. For a verified nearest rule with ties away from zero, use Math.Round(value, 2, MidpointRounding.AwayFromZero) on decimal operands. Obtain separate fixtures for truncation, directed rounding or values outside the target's decimal range.

## Worked example

The source test harness stores 1.225 as 1.23 and -1.225 as -1.23. The default midpoint policy can yield 1.22 for the positive tie. For 1.2249, the correct single assignment yields 1.22. Rounding to three places first would create an artificial tie and incorrectly produce 1.23.

## Acceptance check

Capture source and target values at matching assignment boundaries. Include both signs of 1.2249, 1.2250 and 1.2251, plus zero. Fail on a cent difference even if opposite errors cancel in the total.

## Reference

[Microsoft • Math.Round](https://learn.microsoft.com/en-us/dotnet/api/system.math.round)
