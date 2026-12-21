# P7-11 · Preserve Wolfram evaluation order and exact arithmetic

**Suggested agent IDs** 35

**Deliverable** Symbolic evaluation and precision fixtures

## Quick guidance

In Wolfram Language, distinguish exact values from machine approximations and immediate Rule from RuleDelayed. Record assumptions, kernel version and evaluation state. Verify replacement order and pattern scope in a fresh session before porting symbolic expressions.

## How to apply it

Keep exact integers and rationals through symbolic steps when required. Decide where numerical approximation is intentional. An immediate right-hand side is evaluated when constructing the rule, while a delayed one is evaluated on each use. Localize temporary symbols and clear unrelated definitions.

## Worked example

Use a localized counter with two matches of the same symbol. An immediate rule whose right side increments the counter once reuses that value. A delayed increment runs for each replacement. Separately compare exact 1/3 with a machine approximation.

## Acceptance check

Check the two replacement sequences, the final counter and exact versus approximate outputs. Record differences when a compatible interpreter substitutes for the intended kernel.

## References

- [Wolfram Language • Documentation](https://reference.wolfram.com/language/)
- [Focused reference](https://reference.wolfram.com/language/ref/RuleDelayed.html)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
