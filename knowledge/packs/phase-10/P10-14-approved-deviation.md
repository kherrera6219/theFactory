# P10-14 · Separate intended behavior changes from unexplained drift

**Suggested agent IDs** 46, 01, 60

**Deliverable** Deviation register and qualified parity verdict

## Quick guidance

Maintain a scoped deviation register for intentional differences between the original and replacement. Bind each decision to a case, field, source observation, new expected behavior, approver and revision. Preserve raw mismatches. Report approved changes separately from exact matches.

## How to apply it

1. Classify each delta as unexplained, an environment issue or a proposed change. Require a documented product decision for altered behavior. Explain alternatives, affected consumers and review triggers.
2. Give the new behavior an independent regression test. Match only the approved case and precise difference. Never suppress a whole file or error class because one change was authorized.

## Worked example

A legacy bug permits a duplicate invoice. A reviewed requirement changes that case to rejection. Keep its original receipt and require the agreed rejection. A new rounding difference in another invoice remains a defect.

## Acceptance check

The approved case appears as changed by design. An adjacent case still fails, a missing reference stays unverified and an expired approval triggers review.

## Reference

[MADR • Architecture decision records](https://adr.github.io/madr/)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
