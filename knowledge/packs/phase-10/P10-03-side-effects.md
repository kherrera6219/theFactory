# P10-03 · Compare filesystem side effects outside standard output

**Suggested agent IDs** 41, 46, 10

**Deliverable** File effect delta and protected-input record

## Quick guidance

Capture file creation, mutation and deletion in separate disposable directories for source and target. Compare before and after inventories against the expected side-effect contract. Equal console output alone cannot prove parity.

## How to apply it

1. Use authorized isolated runners. Seed identical directory trees from immutable fixtures. Keep reference captures outside both writable areas. Record relative names, types, content digests and any required permissions. Never grant access to live destinations.
2. Identify required and forbidden changes. Check after completion, explicit cancellation and an approved failure fixture. Final snapshots cannot reveal transient writes. Where that matters, request a permitted observation mechanism or mark the requirement unverified.

## Worked example

A converter rejects a malformed row and returns the correct exit status. The target still writes an empty final report, overwriting the last valid fixture. Compare the retained report digest as well as the error text.

## Acceptance check

Detect a missing output, unexpected replacement and extra file independently. Verify the original source fixture remains intact.

## Reference

[pytest • Temporary paths](https://docs.pytest.org/en/stable/how-to/tmp_path.html)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
