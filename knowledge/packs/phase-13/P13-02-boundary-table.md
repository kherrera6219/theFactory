# P13-02 · Turn adjacent boundary values into explicit test cases

**Suggested agent IDs** 10, 40, 14

**Deliverable** Boundary table and expected side effects

## Quick guidance

Create a boundary table with an explicit outcome for each adjacent value. Give parameterized cases stable names that describe the decision. Keep table rows independent and choose the smallest meaningful unit for the domain.

## How to apply it

Record inclusive or exclusive endpoints, integer versus fractional units and which errors must leave state unchanged. Supply fresh mutable input per case because pytest passes parameter values without copying. Review each expected result independently.

## Worked example

A batch accepts one to 100 rows inclusive. Use counts 0, 1, 2, 99, 100 and 101. Assign separate cases to a missing rows field and an invalid count type. Both may need different messages from an oversized batch.

## Acceptance check

A candidate that rejects exactly 100 rows fails the upper-limit case. Running the cases in reverse order preserves outcomes and leaves rejected batches unpublished.

## Reference

[pytest • Parametrization](https://docs.pytest.org/en/stable/how-to/parametrize.html)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
