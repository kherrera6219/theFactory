# P30-11 · Measure the effect of Redis pipeline depth

**Suggested agent IDs** 49, 45, 55

**Deliverable** Pipeline depth comparison and selected latency budget

## Quick guidance

Compare pipeline depths with fixed clients and key popularity. Include time spent waiting for a batch to fill when checking the application response budget.

## Decision matrix

Use one command per round trip as a baseline. A small pipeline can overlap network waits. A deep pipeline can improve throughput further while delaying the first caller in each batch. Choose the fastest eligible configuration under an application latency limit.

## Worked example

Use separate four-core Linux hosts for Redis and its client. Preload 10,000 keys with 256-byte values. Replay the same seeded sequence of 120,000 independent reads across 20 connections three times per depth. Keep request arrivals and the batch flush timer fixed. Measure from application enqueue to decoded result.

| Depth | Example correct reads/s | p99 |
| --- | --- | --- |
| 1 | 12,000 | 9 ms |
| 4 | 28,000 | 14 ms |
| 16 | 32,000 | 32 ms |

## Acceptance check

Check every reply against its key. Under a 20 ms p99 limit, select depth four for these illustrative results. Retain queue delays, timeouts and the realized batch distribution to explain the decision.

## Reference

[Redis benchmark](https://redis.io/docs/latest/operate/oss_and_stack/management/optimization/benchmarks/)
