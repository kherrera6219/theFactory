# P11-03 · Resolve repeated local times without changing event order

**Suggested agent IDs** 47, 14, 45

**Deliverable** Timestamp ambiguity and conversion log

## Quick guidance

When local clocks move backward, one wall time can identify two instants. Capture the source time zone, time-zone data version and any recorded offset or fold. Mark unresolved ambiguity rather than guessing from the machine clock.

## How to apply it

For each candidate local timestamp, check its possible instants against source offsets and documented event ordering. Round-trip through UTC to detect nonexistent local times. A Python fold selection distinguishes repeated times but cannot establish which occurrence the source intended.

## Worked example

A New York import contains 2024-03-10 02:15 without an offset. That clock reading falls in the spring gap. A second row at 03:15 is valid. Under the fixture policy, quarantine the first row and import only the second. Silently advancing the invalid time would create a false duplicate.

## Acceptance check

Reconcile two input rows against one accepted row and one exception. Preserve the original text and reason. Repeat with a fall-back hour lacking an offset. Require an explicit source decision before accepting the ambiguous row.

## Reference

[Python • zoneinfo](https://docs.python.org/3/library/zoneinfo.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
