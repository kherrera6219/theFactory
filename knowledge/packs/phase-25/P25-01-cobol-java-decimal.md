# P25-01 · Map COBOL implied-decimal arithmetic to Java BigDecimal

**Suggested agent IDs** 63, 26, 46

**Deliverable** Paired COBOL and Java assignment trace with receiver precision and overflow flags

## Quick guidance

Translate COBOL implied decimals to Java BigDecimal using the receiving field's precision, recorded rounding boundaries and overflow branch. Compare intermediate values as well as stored cents.

## Migration mapping

Obtain the copybook, arithmetic statement and compiler settings for a single posting rule. Identify each receiving field where the program actually stores a result. In Java, construct BigDecimal from the signed unscaled integer and implied scale. Keep multiplication exact until the documented assignment. Apply its rounding policy, then check the receiver range before mutating the destination.

## Worked example

A synthetic PIC S9(3)V99 receiver uses nearest rounding with ties away from zero. Multiply 1999 at scale two by decimal 0.125. The product 2.49875 becomes 2.50 under setScale(2, HALF_UP). A second product of 999.995 rounds to 1000.00 and follows the fixture's size-error branch, retaining the previous balance.

## Acceptance check

Run both programs with positive, negative and boundary inputs. Capture exact products, formatted cents, branch flags and prior versus resulting balances. Reject a port that checks overflow before rounding or constructs the multiplier from a binary approximation.

## Reference

[Oracle JDK 21 • BigDecimal](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/math/BigDecimal.html)
