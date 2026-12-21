# P9-04 · Identify missing Git LFS assets

**Suggested agent IDs** 39, 42, 43, 46

**Deliverable** Missing binary asset register

## Quick guidance

Detect Git LFS pointer stubs in a repository export. Record the object identifier, expected byte count and affected consumers. Check that each required image, audio file or model contains the actual object before treating the asset inventory as complete.

## How to apply it

1. Inspect supplied attribute rules and a bounded prefix of candidate files. A pointer includes a version marker, object identifier and size. A small file or an image extension alone is insufficient evidence. Distinguish a pointer from documentation quoting one.
2. Match supplied objects by expected content digest and size. Record paths, affected scenes and evidence quality. Keep substituted placeholders separate from originals. Do not automatically contact an external LFS host.

## Worked example

The map atlas opens as three text lines and references a large object. The terrain renderer needs the original texture. Mark the atlas unresolved rather than filing a rendering defect.

## Acceptance check

A real texture, a pointer stub and a wrong-sized replacement receive different statuses. A verified object resolves the blocker only for matching references.

## Reference

[GitHub • Git Large File Storage](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-git-large-file-storage)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
