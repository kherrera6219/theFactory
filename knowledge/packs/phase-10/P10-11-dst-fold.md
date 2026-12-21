# P10-11 · Disambiguate a repeated local time when daylight saving ends

**Suggested agent IDs** 53, 46, 47

**Deliverable** Repeated-hour and gap case table

## Quick guidance

For ambiguous local times, preserve the instant, local wall time, zone and offset required by the source contract. A clock moving backward creates a repeated interval. A forward change can produce nonexistent local times. Define the daylight saving policy before conversion.

## How to apply it

1. Pin the time zone database used in each environment. Compare known instants in UTC as well as the local representation. Where supported, retain the fold indicator distinguishing earlier and later occurrences.
2. Test an ambiguous input without an offset and a nonexistent time. Require documented rejection or approved disambiguation. Avoid inferring the instant from the machine default zone.

## Worked example

On 2024-11-03 the source ledger recorded two Los Angeles transactions at 01:30, one at UTC-07 and one at UTC-08. Convert to 08:30 and 09:30 UTC respectively. Keep both transaction IDs and compare totals before and after the port.

## Acceptance check

Round-trip the two source rows through the replacement. Require two distinct UTC instants, the original offsets, unchanged transaction IDs and an identical sum. Include a separate nonexistent-hour row and compare its rejection to the legacy result. Fail a port that merges either row.

## Reference

[Python • PEP 495](https://peps.python.org/pep-0495/)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
