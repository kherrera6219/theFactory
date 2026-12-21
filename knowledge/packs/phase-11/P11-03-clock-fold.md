# P11-03 · Resolve repeated local times without changing event order

**Suggested agent IDs** 47, 14, 45

**Deliverable** Timestamp ambiguity and conversion log

## Quick guidance

When local clocks move backward, one wall time can identify two instants. Capture the source time zone, time-zone data version and any recorded offset or fold. Mark unresolved ambiguity rather than guessing from the machine clock.

## How to apply it

For each candidate local timestamp, check its possible instants against source offsets and documented event ordering. Round-trip through UTC to detect nonexistent local times. A Python fold selection distinguishes repeated times but cannot establish which occurrence the source intended.

## Worked example

In America/Los_Angeles on 2020-11-01, 01:30 at UTC−07 and 01:30 at UTC−08 are an hour apart. If both offsets are recorded, retain both instants and their separate event identities.

## Acceptance check

Test an ordinary hour, both repeated occurrences and a spring-forward gap. An offset-free ambiguous input must follow the agreed exception policy.

## Reference

[Python • zoneinfo](https://docs.python.org/3/library/zoneinfo.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
