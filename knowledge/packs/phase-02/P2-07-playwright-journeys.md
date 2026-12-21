# P2-07 · Test a complete user journey in Playwright

**Suggested agent IDs** 10, 41, 15

**Deliverable** Journey receipt with initial and retry outcomes

## Quick guidance

Test observable behavior from isolated Playwright fixtures. Prefer accessible roles and labels, wait for meaningful states and capture traces on retries. For canvas applications, verify a visible outcome beyond the existence of the canvas. Preserve first-run failures even when a retry passes.

## How to apply it

1. Choose a journey from an acceptance criterion and record its starting state. Seed only controlled fixtures. Use a new context per test and exclude unrelated third-party dependencies from the fixture.
2. Locate controls by role and accessible name when available. Use retrying assertions on meaningful results instead of elapsed sleeps. For canvas actions, use a known layout and an independent outcome such as a turn counter or selected-unit panel.
3. Run the journey against the packaged target when supported. On failure, preserve the first assertion and console output. Collect an authorized trace on retry, restrict access to it and distinguish intermittent behavior from a clean first pass.

## Worked example

Start a match, select a unit, advance one turn and return to the menu. Start another match. Confirm the new counter resets and advances by one after one action. A painted map alone cannot pass this scenario.

## Acceptance check

The test fails if the action is disconnected or advances twice. It passes with normal rendering delays and does not depend on test order.

## References

- [Playwright • Best practices](https://playwright.dev/docs/best-practices)

Original theFactory guidance reviewed 2026-12-20. Check the target version before applying these recommendations. See the [pack index](README.md).
