# P13-13 · Gate a workload on latency and failures together

**Suggested agent IDs** 49, 55, 41

**Deliverable** Performance criteria, workload and result receipt

## Quick guidance

Specify workload, duration, sample sufficiency and explicit k6 threshold expressions before the run. Pair latency percentiles with failure rate and business outcome checks. Treat an underloaded or incomplete run as insufficient evidence.

## How to apply it

Use an authorized isolated target with bounded synthetic traffic. Define the population for each metric and tag critical operations separately. Record achieved throughput, dropped iterations and warm-up policy. Ensure required assertions feed a threshold or independent gate.

## Worked example

An illustrative gate requires p95 below 500 ms and a failure fraction below 0.01. Twenty failures in 1,000 requests violate the error threshold even if fast error responses pull latency down. Review successful response times separately.

## Acceptance check

Check a limit violation, a low-sample run and a workload with quick failures. Require evidence of sufficient load and correct business outcomes before accepting a favorable percentile.

## Reference

[Grafana k6 • Thresholds](https://grafana.com/docs/k6/latest/using-k6/thresholds/)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
