# P8-10 · Find the earliest reproducible regression

**Suggested agent IDs** 07, 10, 41

**Deliverable** Regression interval with endpoint evidence

## Quick guidance

Use Git bisect only after establishing a repeatable good and bad outcome. Freeze fixtures, tools and environment. Mark untestable revisions as skipped. Report a range when skipped revisions prevent identifying a single change.

## How to apply it

1. Work in a disposable checkout. Verify both endpoints with the same behavioral oracle. Distinguish an application failure from a missing historical dependency. Check whether the history plausibly contains one transition rather than repeated fixes and regressions.
2. For automated classification use an approved test harness. Git bisect run treats exit 0 as good, 125 as skip and ordinary failure codes from 1 to 127 except 125 as bad. Map missing tools and other infrastructure failures explicitly to avoid a false attribution.

**Narrow down what broke a working build.** If it worked last Friday, use the last known passing receipt to identify a concrete commit. The date is a clue, not a revision. Verify the failure on the current branch and keep the same pass criterion for the entire search.

## Worked example

A game starts advancing two turns per click. A fixed interaction replay detects the defect. An intermediate revision cannot launch because its offline artifact is missing. Skip that revision and preserve ambiguity if it borders the first failure.

## Acceptance check

Recheck the identified revision and its relevant parent when possible. A skipped neighbor leaves the result qualified. Confirm the proposed fix against the original failing fixture.

## Reference

[Git • git bisect](https://git-scm.com/docs/git-bisect)

Original theFactory guidance prepared 2026-12-21. The example and review criteria are local recommendations. See the [pack guide](README.md).
