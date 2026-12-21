# P13-12 · Test repeated local clock times at daylight saving fallback

**Suggested agent IDs** 14, 53, 10

**Deliverable** Time zone fixture and environment record

## Quick guidance

Pin time zone data and record the IANA zone key for time-sensitive tests. Compare UTC instants and offsets separately from displayed local time. Use an explicit ambiguity policy for repeated wall-clock times and check behavior when zone data is missing.

## How to apply it

Capture the source of time zone rules on each host. Use fixed UTC inputs to derive local values and inspect the Python fold attribute for repeated times. Avoid relying on the machine default zone or a current system clock. Define an independent policy for nonexistent spring-forward times.

## Worked example

In America/Los_Angeles on 2020-11-01, 08:30 and 09:30 UTC both display as 01:30 local time. Their offsets differ. A scheduler keyed only by local text can merge the two legitimate events.

## Acceptance check

Verify distinct UTC identities, offsets and local displays. Confirm the specified behavior for an ambiguous local input. Missing zone data must never silently substitute a different zone.

## Reference

[Python • zoneinfo](https://docs.python.org/3/library/zoneinfo.html)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
