# P8-13 · Report flaky browser tests without hiding the first failure

**Suggested agent IDs** 10, 41, 49

**Deliverable** First-pass, flaky and failed outcome report

## Quick guidance

Keep Playwright first-attempt and retry outcomes separate. A pass after a failure is flaky. Account for worker replacement, repeated setup and external state. Preserve the first failure evidence before deciding whether a retry supports release.

## How to apply it

1. Capture test identity, browser project, seed, worker attempt, initial assertion and relevant artifacts. A failed test can lead to worker replacement and fresh browser state. Shared accounts, server data and filesystem outputs may still survive the restart.
2. Repeat the failing path in isolation and alongside neighboring tests. Reset only owned fixtures. Compare order dependence, timing and external state. Apply an explicit policy for flaky critical paths and retain the original failure even if a later rerun is clean.

Count a test that fails once and passes on retry separately in the reported pass rate. If only the final attempt is shown, an unstable test becomes invisible. Include the attempt history and link each run to the same tested revision.

## Worked example

End Turn advances twice after a previous match. The fresh worker passes on retry. Reproduce both matches inside a single test and inspect listener cleanup instead of increasing the retry count.

## Acceptance check

A controlled first-fail then pass is counted as flaky. A persistent failure remains failed. The release report discloses retry count and lost first-pass coverage.

## Reference

[Playwright • Retries](https://playwright.dev/docs/test-retries)

Original theFactory guidance prepared 2026-12-21. The example and review criteria are local recommendations. See the [pack guide](README.md).
