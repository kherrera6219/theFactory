# P10-11 · Disambiguate a repeated local time when daylight saving ends

**Suggested agent IDs** 53, 46, 47

**Deliverable** Repeated-hour and gap case table

## Quick guidance

For ambiguous local times, preserve the instant, local wall time, zone and offset required by the source contract. A clock moving backward creates a repeated interval. A forward change can produce nonexistent local times. Define the daylight saving policy before conversion.

## How to apply it

1. Pin the time zone database used in each environment. Compare known instants in UTC as well as the local representation. Where supported, retain the fold indicator distinguishing earlier and later occurrences.
2. Test an ambiguous input without an offset and a nonexistent time. Require documented rejection or approved disambiguation. Avoid inferring the instant from the machine default zone.

## Worked example

On 2024-11-03 in America/Los_Angeles, 01:30 at UTC-07 and 01:30 at UTC-08 represent distinct instants one hour apart. A replacement keyed only by local date and time would merge two events.

## Acceptance check

Round-trip both explicit offsets to separate instants. Confirm the behavior for a missing offset and a spring clock gap matches the approved policy.

## Reference

[Python • PEP 495](https://peps.python.org/pep-0495/)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
