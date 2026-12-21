# P30-03 · Measure recovery after an abrupt traffic spike

**Suggested agent IDs** 49, 55, 10

**Deliverable** Burst recovery scorecard and operation reconciliation

## Quick guidance

Score service recovery after a short demand spike. Measure dropped requests, delayed completions and time to regain normal latency. Reconcile every acknowledged operation before accepting the recovery result.

## Quality scorecard

The release owner selects the baseline, burst duration, latency limit and recovery window before testing. Exclude only explicitly labeled setup traffic. Keep timeouts, dropped arrivals and failed requests visible. Capture offered traffic, completion timestamps, queue depth and durable receipts.

## Worked example

On an isolated eight-vCPU Linux service with 16 GiB RAM, offer 20 operations per second for one minute, 100 for ten seconds and 20 for two minutes. That schedules 4,600 attempts. Require three consecutive ten-second windows with p95 under 300 ms within one minute after the spike. Allow zero missing acknowledged records.

## Acceptance check

Show scheduled, started, rejected and completed counts. Compare each accepted operation ID with the durable output. A return to normal latency with missing records fails. Record whether the generator itself reached saturation before interpreting server behavior.

## Reference

[Grafana k6 • Spike testing](https://grafana.com/docs/k6/latest/testing-guides/test-types/spike-testing/)
