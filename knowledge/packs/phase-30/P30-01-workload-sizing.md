# P30-01 · Define a representative workload before capacity sizing

**Suggested agent IDs** 49, 01, 10

**Deliverable** Workload profile and sizing evidence

## Quick guidance

Build a representative workload before sizing capacity. Include operation frequencies, payload distributions, concurrency, cache conditions and a correctness oracle. Count completed correct work separately from attempted traffic.

## Engineering template

The performance owner records the business period sampled, operation weights, request sizes, user concurrency, arrival schedule, data seed, hardware, runtime versions, warmup, test duration and exclusion rules. Revisit the profile when a new client or seasonal workload changes demand.

## Worked example

Use an isolated Linux target with four virtual CPUs and 8 GiB RAM. Replay 10,000 synthetic operations split into 7,000 lookups, 2,500 previews and 500 exports. Compare ten and forty concurrent users on identical fixtures. Include both small and large reports. Verify each result against expected record counts and totals.

## Acceptance check

Report correct completions per elapsed second, errors and observed operation mix for each run. If slow exports silently reduce their share of completed work, report that shift before recommending capacity. A run made only of inexpensive lookups cannot represent this service.

## Reference

[Grafana k6 • Load test types](https://grafana.com/docs/k6/latest/testing-guides/test-types/)
