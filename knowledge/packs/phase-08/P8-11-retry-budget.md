# P8-11 · Stop repeated paid repair attempts on mission resume

**Suggested agent IDs** 03, 04, 41

**Deliverable** Retry decision, spend and blocker history

## Quick guidance

Set one shared retry and spend budget across nested calls. Retry transient failures with bounded backoff. For a deterministic QC blocker, require a relevant change before another paid attempt. Preserve retry history when a mission resumes.

## How to apply it

1. Build a blocker fingerprint from normalized error class, failing operation, candidate revision, dependency inventory, toolchain and relevant configuration. Exclude timestamps and request IDs. Preserve the first cause and remaining reservations. Distinguish provider overload from missing inputs.
2. Before spending, compare the new evidence with prior attempts. A missing dependency needs a changed runner or package set. Overload may justify a delayed retry within quota. Avoid independent retry loops at multiple layers. Stop at the strictest attempt, time or cost limit.

**Agent keeps trying the identical fix and burning credits.** Treat an unchanged diff and identical failure as a stop signal. Record the remaining credits, close duplicate queued attempts and identify the single prerequisite that would justify resuming.

## Worked example

A mission resumes with the same tree, missing Phaser and unchanged runner. Report the existing blocker and allow a local preflight. Once provisioning changes, rerun the failed dependency check before requesting another code repair.

## Acceptance check

Two unchanged Resume actions produce zero additional paid repair requests in the fixture. A changed dependency inventory permits revalidation. A transient service response observes the shared retry ceiling.

## Reference

[Google SRE • Addressing cascading failures](https://sre.google/sre-book/addressing-cascading-failures/)

Original theFactory guidance prepared 2026-12-21. The example and review criteria are local recommendations. See the [pack guide](README.md).
