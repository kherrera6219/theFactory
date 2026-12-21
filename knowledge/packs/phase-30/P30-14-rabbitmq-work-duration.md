# P30-14 · Scale RabbitMQ workers using queue demand

**Suggested agent IDs** 49, 55, 48

**Deliverable** RabbitMQ scaling trace and completion reconciliation

## Quick guidance

Choose a KEDA RabbitMQ scaling signal by comparing equal-sized queues with different job durations. Capture acknowledgements, outstanding work and actual completion time.

## Implementation pattern

Use this pattern for independently retryable jobs with a durable completion record. In KEDA 2.18, evaluate QueueLength for accumulated demand and MessageRate for sustained arrivals. Specify the protocol, polling interval, target per replica, prefetch limit and whether the selected metric includes unacknowledged deliveries. An empty ready queue can coexist with busy workers.

## Worked example

On an isolated cluster with three four-core nodes, run one job at a time per worker with a ten-replica ceiling. Inject 600 synthetic jobs over one minute. Repeat with processing time increased from 100 ms to two seconds. At ten arrivals per second the slow workload needs about twenty continuously busy workers to keep up. A fixed arrival-rate target misses this change.

## Acceptance check

Plot ready and unacknowledged counts, desired and ready replicas, and time to final durable completion for both policies. Confirm 600 distinct completed IDs per trial. If the ceiling prevents timely completion, report the capacity gap.

## Reference

[KEDA • RabbitMQ Queue scaler 2.18](https://keda.sh/docs/2.18/scalers/rabbitmq-queue/)
