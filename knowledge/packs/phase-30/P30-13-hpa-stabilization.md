# P30-13 · Reduce horizontal scaling oscillation

**Suggested agent IDs** 49, 48, 55

**Deliverable** Autoscaler policy comparison with telemetry interruption

## Quick guidance

Select an autoscaling signal and scale-down window from repeated bursts. Compare latency, readiness and replica churn, including behavior when telemetry is missing.

## Decision matrix

Prefer CPU utilization when work tracks CPU and resource requests are defined. Consider an external backlog metric for workers that wait on I/O. A longer downscale stabilization window holds capacity between nearby bursts at the cost of more replica-minutes.

## Worked example

Use an isolated Kubernetes cluster with three four-core nodes and a deployment limited to two through twelve replicas. Replay ten cycles of 30 seconds at 200 requests per second and 60 seconds at 20. Compare CPU targeting with 0 and 120 seconds of downscale stabilization, then test backlog targeting with the longer window. Hold image, readiness probe and resource requests constant.

## Acceptance check

Compare replica changes, creation-to-ready delay, p99 latency, correct responses and replica-minutes. Interrupt the metric feed for one cycle and record conditions and scaling decisions. Treat missing readings as unknown. Prefer the lowest-cost policy meeting the latency target without repeated restarts of capacity. Flag sustained queues at twelve replicas for capacity review.

## Reference

[Kubernetes • Horizontal Pod Autoscaling](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)
