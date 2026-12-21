# P3-08 · Reconcile Claude cache reads, writes and plain input

**Suggested agent IDs** 03, 04, 06

**Deliverable** Claude cache lifecycle and charge breakdown

## Quick guidance

For Claude prompt caching, verify model eligibility, cache_control placement and lifetime. Reconcile input_tokens, cache_creation_input_tokens and cache_read_input_tokens separately. Compare total cost including initial writes, partial reuse, expiry and retries across equivalent accepted missions.

## How to apply it

1. Choose an eligible stable prefix. Automatic caching can manage the final eligible boundary. When using explicit breakpoints, place them after genuinely reusable blocks. Verify the provider and deployment support the requested retention and its price before enabling it.
2. Track the cache write and read counters alongside uncached input. For the Messages usage schema, sum all three to reconstruct total input. If a lifetime breakdown is reported, reconcile it against total writes rather than adding it again. Preserve missing values as unavailable when semantics are unknown.
3. Compare a first write, a later request with the same prefix and a request after expiry. A single call can read earlier content and write a new segment. Price the actual write categories and read volume separately. Include the uncached suffix and output.

## Worked example

An illustrative Messages response shows 400 ordinary input tokens, 1,600 cache creation tokens and 8,000 cache read tokens. Total input is 10,000. If a nested field also reports 1,600 short-lived writes, total input remains 10,000.

## Acceptance check

Verify the mixed example and a read-only hit. Ensure an expensive initial write is included in the comparison even if later calls report a high cache read fraction.

## References

- [Anthropic • Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)

Original theFactory guidance reviewed 2026-12-20. Recheck applicable versions and usage fields before a provider or platform change. See the [pack index](README.md).
