# P1-04 · Turn criteria into executable examples

**Suggested agent IDs**  01, 10, 40, 41  
**Deliverable**  Acceptance scenario set

## Quick guidance

For acceptance scenarios, link each criterion to a known starting state, one user action and an observable result. Cover success, a boundary and failure. Record fixture version and execution evidence. A scenario without a run remains unverified.

## How to apply it

1. Give each scenario an ID and one business rule. Keep setup independent of previous scenarios. Use synthetic fixtures and specify exact expectations including units, ordering or tolerance.
2. Use Given for initial conditions, When for the event and Then for observable outcomes. Use a table for values that exercise the same rule. Separate cases with different causes or outcomes.
3. Capture command, fixture revision, actual result and artifact revision. If setup fails, record the blocker separately. Re-run affected examples after repairs.

## Worked example

AC-01. Given two USD rows of 125 and -25 cents, when the analyst previews the batch, then the USD total is 100 cents. Repeat with a zero row. AC-02. Given a malformed amount in row 2, when preview starts, then row 2 is identified and no final total is published.

## Acceptance check

Every in-scope criterion has an expected result and evidence location. Change a fixture amount and confirm the expected total would detect a stale result.

## Reference

[Cucumber • Gherkin reference](https://cucumber.io/docs/gherkin/reference/)

Original theFactory guidance, reviewed 2026-12-20. The example is fictional. See the [pack index](README.md) for review and scope.
