# P30-08 · Distinguish Node event loop delay from remote latency

**Suggested agent IDs** 15, 49, 55

**Deliverable** Event loop and upstream timing breakdown

## Quick guidance

Distinguish Node.js event loop delay from upstream latency by comparing delay histograms, utilization and request spans. Convert nanoseconds to milliseconds before comparing delay measurements with application response budgets.

## Troubleshooting tree

If requests slow while delay and utilization stay near baseline, examine downstream timing and connection waits. If loop delay and utilization rise together, ask the runtime owner to inspect synchronous computation. Correlate CPU scheduling and garbage collection before attributing all delay to application code.

## Worked example

On a four-vCPU Linux host with 8 GiB RAM and a pinned Node release, replay 5,000 requests per condition. Compare a normal response, an intentionally delayed asynchronous fixture and a bounded CPU-intensive transform. Use the same monitoring resolution. A 30,000,000 nanosecond observation represents 30 milliseconds.

## Acceptance check

Record p99 loop delay, utilization deltas, upstream spans and matching response digests. If both dependencies and the loop slow together, stop attribution and repeat with one factor changed. Do not add overlapping spans as independent delays.

## Reference

[Node.js • Performance measurement APIs](https://nodejs.org/api/perf_hooks.html)
