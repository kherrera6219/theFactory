# P9-08 · Preserve checkout transformations and encoding evidence

**Suggested agent IDs** 07, 47, 46

**Deliverable** Checkout and byte-preservation inventory

## Quick guidance

Read .gitattributes alongside the supplied bytes. Record text, eol, working-tree-encoding and filter declarations by path. Distinguish repository blobs from checkout representations. Preserve byte-sensitive records before decoding, newline conversion or reformatting.

## How to apply it

1. Identify applicable attribute files from root to the target path. Note explicit overrides, known platform configuration and missing environment settings. Do not execute clean or smudge filters. Capture the evidence required to reproduce a transformation separately.
2. For approved samples record byte length, newline convention and encoding clues. Compare supplied raw file and repository blob digests only when both exist. A transform may intentionally produce different bytes. Do not label unverified encodings as facts.

## Worked example

A Windows export contains CRLF lines while the Git blob uses LF. A fixed-width reader expects a particular byte count. Identify the expected consumer representation before choosing a normalization policy.

## Acceptance check

Plain text and binary records are classified separately. A required filter with no approved implementation is recorded as missing. Original input digests remain unchanged.

## Reference

[Git • gitattributes](https://git-scm.com/docs/gitattributes)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
