# P15-04 · Promote an uploaded document only after review

**Suggested agent IDs** 05, 39, 06

**Deliverable** Attachment promotion receipt

## Quick guidance

Separate receipt, isolated review and release of uploaded files. Validate accepted type, size, ownership and processing status before parsing or indexing. Treat the original filename as display metadata. Keep unapproved objects outside publicly served locations.

## How to apply it

1. Specify supported formats, file limits and required checks. Compare the declared type with actual content using an approved parser. Assign a generated storage identity and retain the original only under the allowed retention policy.
2. Record each review outcome against the exact object revision. If a required scanner is unavailable, hold the content for review. A replacement upload starts its own decision. Do not reuse a prior verdict just because the display name matches.

## Worked example

Two policy files arrive as handbook.pdf. The first is accepted. The second is still queued for review. Only the first is available to ordinary retrieval, and the latest upload cannot inherit its approval.

## Acceptance check

Verify a valid supported object, a mismatched type, an oversized fixture and a pending review. Only authorized, accepted bytes become visible to readers.

## Reference

[OWASP • File upload](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
