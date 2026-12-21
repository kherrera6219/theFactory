# P8-08 · Retain measurable repair progress without shipping a broken build

**Suggested agent IDs** 41, 07, 50

**Deliverable** Candidate comparison and rollback record

## Quick guidance

Keep the last accepted release separate from the best repair candidate. Compare each patch against its exact parent with Git diff and the same checks. Retain progress in isolated staging only when evidence improves without introducing a regression.

## How to apply it

1. Record base revision, candidate tree, changed paths, untracked files, expected ownership and test environment. Review additions, deletions, generated substitutions and test changes. Verify that a lower error count did not come from removing files, weakening settings or bypassing checks.
2. Compare normalized diagnostic sets, affected requirements and previous passing checks. If independent defects disappear while a known environment blocker remains, checkpoint the candidate as blocked. If a required check regresses, return to the better candidate or escalate the tradeoff.

Decide which fixes should be kept before rolling back the whole repair. If the candidate repairs a source defect but cannot prove integration, preserve its exact parent and test evidence so the next worker can resume without treating partial progress as a pass.

## Worked example

The original has four source errors plus a missing dependency. A patch fixes three source errors and retains every previously passing check. Keep that candidate for the next attempt. The released revision stays unchanged until the remaining gates pass.

## Acceptance check

Simulate an interrupted repair and resume from the recorded checkpoint. A candidate that hides errors by deleting tests is rejected. A blocked checkpoint cannot become a release.

## Reference

[Git • git diff](https://git-scm.com/docs/git-diff)

Original theFactory guidance prepared 2026-12-21. The example and review criteria are local recommendations. See the [pack guide](README.md).
