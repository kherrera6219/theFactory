# P13-01 · Detect a generated test that accepts a wrong production answer

**Suggested agent IDs** 10, 60, 41

**Deliverable** Oracle rationale and negative control

## Quick guidance

An independent test oracle states the correct outcome using an approved rule, worked example or reference the reviewer can verify separately. Avoid computing expected values through the same production helper. Check that a deliberately incorrect result is rejected.

## How to apply it

Record the requirement, fixture inputs, expected value, units and source of the expectation before inspecting code. Have a second reviewer check the arithmetic. For changing requirements, version the decision with the fixture.

## Worked example

A game assigns two movement points to a forest and one to a plain. The approved three-step path forest, plain, forest costs five. A helper used by both engine and test incorrectly returns four. A literal five derived from the rules catches the discrepancy.

## Acceptance check

A synthetic result of four fails the assertion and five passes. Changing the production calculation cannot silently rewrite the expectation. An ambiguous rule goes back to the product owner.

## Reference

[Google Testing Blog • Logic in tests](https://testing.googleblog.com/2014/07/testing-on-toilet-dont-put-logic-in.html)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
