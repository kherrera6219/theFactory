# P13-07 · Separate skipped tests from expected and unexpected outcomes

**Suggested agent IDs** 10, 41, 14

**Deliverable** Exception register and gate decision

## Quick guidance

Track skipped, expected-failure and unexpected-pass outcomes separately from ordinary passes. A required assertion that never ran remains unverified. Use strict expected-failure handling where an unexpected pass must trigger review.

## How to apply it

Assign an owner, issue, exact expected failure mode, applicable version and review date to each exception. Narrow any conditions to affected environments. Inspect the failure cause so a new error cannot hide under an old exception.

## Worked example

A known export defect is marked xfail with strict handling. After a fix, an unexpected pass signals that the waiver needs removal. A missing external tool instead prevents execution and should be tracked as a blocked prerequisite.

## Acceptance check

Verify a known failure, an unexpected success, an unrelated error and a skipped prerequisite. Remove an obsolete marker and run the repaired case as a normal required test.

## Reference

[pytest • Skip and xfail](https://docs.pytest.org/en/stable/how-to/skipping.html)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
