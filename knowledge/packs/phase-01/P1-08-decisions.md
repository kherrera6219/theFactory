# P1-08 · Record consequential design decisions

**Suggested agent IDs**  02, 44, 51  
**Deliverable**  Decision record

## Quick guidance

For a consequential architecture decision, record status, context, options, criteria, tradeoffs, owner and review trigger. Link evidence and supersede earlier decisions explicitly. Keep unapproved options out of the delivery contract.

## How to apply it

1. Use a stable decision ID. Identify the constraint that makes the choice necessary and who can accept it. Skip routine reversible choices already covered by conventions.
2. Compare feasible alternatives against the same criteria, including failure behavior and operating cost. Record the rejected options and what evidence would change the choice.
3. Link the selected approach to a test, the affected requirements and a rollback path. Preserve earlier decisions when replaced and link in both directions.

## Worked example

ADR-01 proposed. Store USD amounts as integer cents for exact reconciliation. Compare fixed-scale decimal for additional precision. Reject unsupported fractional cents explicitly. Revisit before introducing currencies with different minor units.

## Acceptance check

A reviewer can explain why the chosen representation meets the current contract and identify the exact change that reopens the decision.

## Reference

[MADR • Architectural decision records](https://adr.github.io/madr/)

Original theFactory guidance, reviewed 2026-12-20. The example is fictional. See the [pack index](README.md) for review and scope.
