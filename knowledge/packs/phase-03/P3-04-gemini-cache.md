# P3-04 · Verify Gemini cache usage across mission slices

**Suggested agent IDs** 03, 04, 06

**Deliverable** Gemini per-call usage and prefix comparison

## Quick guidance

For Gemini implicit caching, keep eligible shared content stable across requests. Record the exact model, endpoint and usage schema. Compare reported cached input with total input and effective cost. Separate a missing usage field from a measured zero and avoid padding a prompt merely to reach a threshold.

## How to apply it

1. Check current eligibility and the minimum prefix for the selected model. Google documents implicit-only caching for Gemini 4 at review time. For other families, verify eligibility before considering explicit cache creation, retention or storage charges.
2. Put approved shared instructions, fixed interface definitions and the pinned playbook selection first. Place the individual slice, timestamps and changing diagnostics later. Compare the serialized prefix digest under the same model and policy. Preserve meaningful ordering.
3. For generateContent inspect usageMetadata.cachedContentTokenCount. For the Interactions usage schema check usage.total_cached_tokens. Validate field names against the actual wire response or SDK. If absent, report unavailable unless the API contract explicitly defines omission as zero. Keep raw usage fixtures free of prompt text.

## Worked example

Two similar repairs report 19,000 input tokens each. The first has no cache field and the second explicitly reports zero. Only the second confirms a zero. Inspect the adapter, model and common prefix before claiming that the entire mission missed the cache.

## Acceptance check

A synthetic positive count, explicit zero and missing field produce three distinct outcomes. Compare costs for equivalent accepted builds and include any applicable storage charge.

## References

- [Google • Gemini context caching](https://ai.google.dev/gemini-api/docs/caching)
- [Google • Generate content API](https://ai.google.dev/api/generate-content)

Original theFactory guidance reviewed 2026-12-20. Recheck applicable versions and usage fields before a provider or platform change. See the [pack index](README.md).
