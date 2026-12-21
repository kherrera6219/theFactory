# P13-12 · Test repeated local clock times at daylight saving fallback

**Suggested agent IDs** 14, 53, 10

**Deliverable** Time zone fixture and environment record

## Quick guidance

Pin time zone data and record the IANA zone key for time-sensitive tests. Compare UTC instants and offsets separately from displayed local time. Use an explicit ambiguity policy for repeated wall-clock times and check behavior when zone data is missing.

## How to apply it

Capture the source of time zone rules on each host. Use fixed UTC inputs to derive local values and inspect the Python fold attribute for repeated times. Avoid relying on the machine default zone or a current system clock. Define an independent policy for nonexistent spring-forward times.

## Worked example

A scheduler runs once at 01:30 Europe/London on 2024-10-27. Its policy selects the later occurrence. Inject 00:30 UTC and 01:30 UTC in that order, then restart the worker and replay both ticks. Run a second worker without zone data or cached zone objects.

## Acceptance check

Require no dispatch at fold 0, one at fold 1 and no duplicate after restart. The worker without zone data must report the missing dependency and leave that job pending. Never substitute host time.

## Reference

[Python • zoneinfo](https://docs.python.org/3/library/zoneinfo.html)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
