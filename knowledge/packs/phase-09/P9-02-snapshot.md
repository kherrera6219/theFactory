# P9-02 · Distinguish a source archive from a release

**Suggested agent IDs** 07, 46, 61

**Deliverable** Source identity and release confidence record

## Quick guidance

Record whether an intake is a Git snapshot, branch ZIP, tag export, source distribution or packaged release. Preserve the supplied archive digest and any independently confirmed commit identity. Treat the exact release relationship as unknown until corroborated.

## How to apply it

1. Record the provider, supplied reference, archive label and acquisition context. Separate a confirmed immutable commit from a movable branch or tag. Avoid inferring source history from a top-level folder name.
2. Compare the inventory with supplied release notes, build records and expected deliverables. Keep the compressed file digest separate from a normalized inventory of member paths and content hashes. Do not assume distribution binaries or generated assets belong to a source-only export.

## Worked example

An export labeled main arrived after version 2.4 shipped. A changelog mentions 2.4 but no build receipt links that release to this snapshot. Use the archive for discovery and leave release equivalence open.

## Acceptance check

A branch-only export remains unverified. A matching signed release record is evaluated separately under the project’s verification policy.

## Reference

[GitHub • Downloading source code archives](https://docs.github.com/en/repositories/working-with-files/using-files/downloading-source-code-archives)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
