# P1-10 · Split implementation into reviewable changes

**Suggested agent IDs**  12, 18, 24, 30, 44, 50, 61  
**Deliverable**  Dependency and ownership plan

## Quick guidance

For work decomposition, isolate one coherent behavior per change. Declare dependencies, file ownership, contracts and a passing check. Keep tightly coupled edits together. Split mechanical churn from behavioral changes. Serialize conflicting writes.

## How to apply it

1. Start by defining the smallest change that can be verified and reverted. Identify shared files and generated artifacts. Expose required types and fixtures early.
2. Give each work item its inputs, owned paths, expected output and test. Remove unnecessary dependencies. A line count is a review signal and cannot establish correctness.
3. Plan integration after independently validated changes. If a required interface changes, revisit downstream checks. Explain a larger atomic change when splitting it would break a working revision.

## Worked example

First lock the preview contract and two fixtures. Then parser and renderer work can proceed separately using the fixtures. A final integration change owns the entrypoint and runs the complete preview flow.

## Acceptance check

No cycle or overlapping writes in concurrent work. A parser failure blocks dependent integration while independent renderer checks can still complete.

## Reference

[Google • Small CLs](https://google.github.io/eng-practices/review/developer/small-cls.html)

Original theFactory guidance, reviewed 2026-12-20. The example is fictional. See the [pack index](README.md) for review and scope.
