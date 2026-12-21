# P12-13 · Traverse a collection without dropping short pages

**Suggested agent IDs** 59, 45, 10

**Deliverable** Cursor traversal and consistency contract

## Quick guidance

For an AIP-158 style contract, continue while a next page token exists, even after an empty or short page. Treat continuation tokens as opaque. Preserve query parameters except permitted page-size changes.

## How to apply it

Keep filters and scope with the cursor. Reauthorize each request. Define expiry and restart behavior. Detect repeated tokens. Require a stable revision or equivalent guarantee for point-in-time completeness.

## Worked example

A collection returns 20 records, an empty page with a continuation token and then three records with no token. Stopping on page length loses three records.

## Acceptance check

Recover all 23 fixture records. Detect a repeated cursor and an unauthorized scope change. Report unknown consistency for a mutable unsnapshotted list.

## Reference

[Google • AIP-158 Pagination](https://google.aip.dev/158)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
