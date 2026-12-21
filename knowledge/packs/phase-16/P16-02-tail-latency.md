# P16-02 · Compute fleet latency percentiles from compatible measurements

**Suggested agent IDs** 49, 55

**Deliverable** Tail-latency calculation and sample ledger

## Quick guidance

Estimate fleet p95 from a combined distribution of request durations. Avoid averaging per-replica percentiles. Align units, populations, bucket boundaries and time windows. Report measurement precision and gaps in observations.

## How to apply it

1. For classic Prometheus histograms, calculate rates per series before aggregation to account for resets. Preserve the bucket upper bound label and relevant dimensions when combining compatible distributions. Use a supported histogram quantile function on the combined buckets.
2. Separate success latency from error latency when a fast rejection would obscure slow successful requests. Check sample volume and the bucket width around the decision threshold. Mark absent samples as unknown.

## Worked example

One replica serves 990 calls in 50 ms each. A second serves 10 calls in 2 seconds each. Their local p95 values average 1.025 seconds. The exact pooled nearest-rank p95 is 50 ms. A bucket estimate may be less precise.

## Acceptance check

Compare the reported value with a known fixture distribution. Verify that a quiet replica does not receive equal weight and that a missing scrape cannot become a fabricated zero.

## Reference

[Prometheus • Histograms and summaries](https://prometheus.io/docs/practices/histograms/)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
