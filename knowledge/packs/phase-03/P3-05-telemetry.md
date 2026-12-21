# P3-05 · Measure where mission time and spend go

**Suggested agent IDs** 55, 49, 04

**Deliverable** Mission timeline with measurement definitions

## Quick guidance

Use traces to follow a mission across queueing, provider calls, parallel slices, retries and QC. Use metrics for rates and distributions, and logs for discrete events. Distinguish wall time from summed worker time. Token counts and time to first token cannot establish reasoning duration.

## How to apply it

1. Record a mission trace with spans for queue wait, context preparation, request, validation and repair. Propagate correlation across jobs. Capture first output as an event only when streaming reveals it. Use a monotonic timer for local durations.
2. Keep unique mission and request IDs in restricted trace records rather than high-cardinality metric labels. Aggregate latency and usage by phase, provider, status and model. Redact prompts, customer identifiers and credentials. Retain usage receipts independently of trace sampling.
3. Report elapsed time, overlapping work and retry spend separately. Classify reasoning tokens, output tokens and cache counts using the provider schema. Do not add a subset twice. Mark unsupported durations unavailable. Include failed attempts when computing cost per accepted result.

## Worked example

Two workers start together and finish after 30 and 45 seconds. QC then takes 10 seconds. The run spans 55 seconds while the worker and QC spans sum to 85 seconds. A reported reasoning token count supplies no independent clock.

## Acceptance check

Check the overlapping fixture and a sequential retry. Verify that missing first-token timestamps remain unavailable and that the cost ledger still includes unsampled failures.

## References

- [OpenTelemetry • Signals](https://opentelemetry.io/docs/concepts/signals/)

Original theFactory guidance reviewed 2026-12-20. Recheck applicable versions and usage fields before a provider or platform change. See the [pack index](README.md).
