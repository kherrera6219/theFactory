# P30-05 · Measure completed business throughput separately from HTTP traffic

**Suggested agent IDs** 49, 04, 10

**Deliverable** Unique completion throughput scorecard

## Quick guidance

Measure unique successful business outcomes per second separately from HTTP request throughput. Reconcile submissions, retries and status polls against operation identities. Count one result only after its output passes the business check.

## Quality scorecard

The product owner sets a minimum correct completion rate, deadline and duplicate tolerance. Define the measured interval before submitting work. Keep failures and retries in the traffic totals. Exclude status polls from the business numerator and report work still pending at the deadline.

## Worked example

A six-vCPU Linux worker pool with 12 GiB RAM receives 600 order requests, 60 repeat submissions and 1,200 polls in 60 seconds. That is 31 HTTP requests per second. If 570 distinct orders complete correctly within the interval, the business rate is 9.5 orders per second.

## Acceptance check

Compare deduplicated receipts and approved order totals against the fixture. An illustrative target of ten correct orders per second fails. Record the remaining 30 outcomes and any duplicate side effects before authorizing a capacity change.

## Reference

[Grafana k6 • Custom metrics](https://grafana.com/docs/k6/latest/using-k6/metrics/create-custom-metrics/)
