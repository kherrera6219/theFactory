# Phase 30 · Performance and scalability

Draft for review. Examples use synthetic data and illustrative thresholds. Confirm versions, policies and operating constraints for the target deployment.

[Source register](../../../docs/knowledge/v3-sources/phase-30.csv) · [Manifest](manifest.json) · [Retrieval questions](acceptance.json)

## Review exercise

Keep the P30-01 workload and correctness checks fixed. Contrast steady load with P30-03 recovery and separate completion rate from request volume using P30-05. Capture hardware, versions, sample size, latency distribution and resource limits before comparing configurations.

## Decisions

- [P30-01 · Define a representative workload before capacity sizing](P30-01-workload-sizing.md)
- [P30-02 · Detect gradual resource growth under sustained traffic](P30-02-soak-growth.md)
- [P30-03 · Measure recovery after an abrupt traffic spike](P30-03-burst-recovery.md)
- [P30-04 · Separate slow request classes in latency reports](P30-04-class-percentiles.md)
- [P30-05 · Measure completed business throughput separately from HTTP traffic](P30-05-business-throughput.md)
- [P30-06 · Identify Python CPU hotspots with deterministic profiling](P30-06-python-cpu.md)
- [P30-07 · Locate retained Python allocations between requests](P30-07-python-retention.md)
- [P30-08 · Distinguish Node event loop delay from remote latency](P30-08-node-event-loop.md)
- [P30-09 · Validate a Go CPU profile against an end-to-end benchmark](P30-09-go-cpu-profile.md)
- [P30-10 · Set an I/O budget for storage-sensitive workloads](P30-10-storage-io-budget.md)
- [P30-11 · Measure the effect of Redis pipeline depth](P30-11-redis-pipeline-depth.md)
- [P30-12 · Bound Redis pipeline batches by latency and memory](P30-12-redis-reply-memory.md)
- [P30-13 · Reduce horizontal scaling oscillation](P30-13-hpa-stabilization.md)
- [P30-14 · Scale RabbitMQ workers using queue demand](P30-14-rabbitmq-work-duration.md)
- [P30-15 · Quantify the cost of prewarmed compute capacity](P30-15-warm-pool-cost.md)
