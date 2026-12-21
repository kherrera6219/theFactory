# P1-09 · Review changes against the approved requirements

**Suggested agent IDs**  12, 13, 18, 19, 24, 25, 30, 31, 50, 62  
**Deliverable**  Review findings linked to tests

## Trace a working patch back to the customer request

In code review, trace a working patch through the approved requirement, diff and tests. A patch that works still needs authorization. Ask for the missing ticket ID before you approve it. Reproduce defects against the tested revision and separate blocking findings from optional suggestions.

## How to apply it

1. Read the change description, then inspect surrounding code and callers. Identify unintended changes, duplicated logic, hidden assumptions and boundaries where data can change representation.
2. Check that tests would detect a meaningful defect. Compare normal, edge and failure behavior. Distinguish environment failures from code defects and identify checks that did not run.
3. Record the affected requirement, location, impact, reproduction and expected correction. After a change, recheck affected evidence against the new revision. Leave independent approval to the assigned reviewer.

## Worked example

A preview looks correct for positive inputs, but the parser drops a minus sign. AC-01 fails on the refund fixture. Block the change on the incorrect total, request a regression case and leave a naming preference as optional.

Before signing off, connect the code change to the approved acceptance criteria. If a patch works but no one can trace it to what the customer asked for, separate it from the requested revision. Ask the scope owner to decide whether to approve the extra behavior.

## Acceptance check

One finding can be reproduced from its fixture and revision. A clean formatting check cannot close a failed behavior test.

## Reference

[Google • What to look for in a code review](https://google.github.io/eng-practices/review/reviewer/looking-for.html)

Original theFactory guidance, reviewed 2026-12-20. The example is fictional. See the [pack index](README.md) for review and scope.
