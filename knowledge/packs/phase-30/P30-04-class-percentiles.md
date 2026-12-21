# P30-04 · Separate slow request classes in latency reports

**Suggested agent IDs** 49, 59, 10

**Deliverable** Operation-specific latency and sample matrix

## Quick guidance

Separate latency distributions by operation type, workload size and outcome before comparing performance. Use bounded tags or groups and report the number of observations behind each percentile. Preserve slow minority request classes.

## Implementation pattern

Apply when one dashboard combines cheap reads with expensive exports. Define stable metric names and a small approved set of class labels before the run. Keep request identifiers and private payloads out of metric labels. Measure end-to-end duration with the same clock boundaries for both releases.

## Worked example

Replay 10,000 requests on a four-vCPU Linux instance with 8 GiB RAM. Include 9,800 reads and 200 exports. Even if every export is slower than every read, the aggregate p95 remains among the reads. Compute export p95 and p99 separately and flag the small tail sample.

## Acceptance check

Report sample size, timeouts and correctness per class. Compare exported row counts with the fixture. Fail the export budget independently if the aggregate improves while export latency worsens beyond its limit.

## Reference

[Grafana k6 • Tags and groups](https://grafana.com/docs/k6/latest/using-k6/tags-and-groups/)
