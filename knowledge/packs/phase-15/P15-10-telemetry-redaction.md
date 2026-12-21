# P15-10 · Filter sensitive telemetry before export

**Suggested agent IDs** 56, 55, 49

**Deliverable** Telemetry field and exporter test matrix

## Quick guidance

Review telemetry by signal and destination. Sensitive data may appear in trace attributes, span events, metric labels, resource metadata and logs. Prefer collecting safe fields at the source. Verify redaction before each permitted export.

## How to apply it

1. Inventory signal producers, processors and exporters. Identify exception text, query strings and labels derived from user input. Define which diagnostic fields remain necessary. Avoid treating an opaque transformation as proof that data cannot be linked.
2. Use synthetic markers in each signal type. Inspect permitted test destinations after processing, including alternate export paths. Confirm that a missing processor cannot silently forward disallowed content. Keep private diagnostics within the appropriate trust boundary.

## Worked example

A log formatter removes a customer email but a span still records the raw search term. Replace it with a bounded operation category and retain duration, result and an approved correlation identifier.

## Acceptance check

Search each test sink for the synthetic marker. No unapproved occurrence remains. Confirm that latency and error attribution still work after filtering.

## Reference

[OpenTelemetry • Handling sensitive data](https://opentelemetry.io/docs/security/handling-sensitive-data/)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
