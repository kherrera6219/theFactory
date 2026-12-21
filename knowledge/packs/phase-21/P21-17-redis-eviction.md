# P21-17 · Choose Redis eviction behavior for disposable caches

**Suggested agent IDs** 55, 45, 44

**Deliverable** Memory pressure policy matrix

## Quick guidance

Classify Redis keys by whether an eviction can be repaired from authoritative storage. Choose eviction policy and memory headroom for each workload. Expendable cache entries and indispensable workflow state have different failure costs.

## How to apply it

Inventory key classes, expiration coverage, rebuild latency and application handling of write errors. Measure memory, evictions, expired keys, misses and rejected writes separately. Keep test limits confined to an isolated fixture.

## Decision matrix

| Option | Best fit | Tradeoff |
|---|---|---|
| All-keys eviction | Every key can be reconstructed | Cold misses can amplify database load |
| Volatile-only policy | Evictable candidates have expirations | With no eligible keys, writes can be rejected |
| No eviction | Prefer explicit write failure | Requires backpressure and independent durability controls |

## Worked example

A search result can be regenerated but a pending job receipt has no equivalent local copy. Separate the workloads and preserve the receipt in durable storage. Select a cache policy only after measuring rebuild cost.

## Acceptance check

Under synthetic pressure verify a cache miss recovers correctly and a rejected write is surfaced. Confirm a completed job cannot be repeated solely because its cache entry was evicted.

## Reference

[Redis • Key eviction](https://redis.io/docs/latest/develop/reference/eviction/)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
