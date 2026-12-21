# P19-17 · Prevent starvation in priority queues

Measure both urgent latency and oldest ordinary work under sustained priority traffic. Reserve progress for lower classes.

## Quality scorecard

The service owner approves a synthetic ten-minute surge test. Keep ordinary jobs queued while injecting urgent work. Compare strict priority with one reserved ordinary slot per ten dispatches.

| Measure | Example gate | Evidence |
|---|---|---|
| Urgent queue wait | p95 at most 2 seconds | Enqueue and start times |
| Oldest waiting ordinary job | At most 60 seconds throughout | Enqueue-to-dispatch intervals and unfinished ages at test end |
| Ordinary dispatches | At least one per complete block of ten while backlogged | Ordered dispatch log |

Exclude canceled jobs and report counts. An empty ordinary queue cannot demonstrate fairness.

Use a monotonic clock. Count a waiting job at the start with its actual original enqueue time. A job waiting 59.8 seconds at one poll and dispatched 0.5 seconds later waited 60.3 seconds. The next poll misses this breach.

## Acceptance check

Reject a configuration that clears urgent work while ordinary age keeps climbing. If neither policy passes, report offered load and capacity limits to the service owner before changing targets.

**Deliverable** — Priority queue fairness scorecard

## Reference

[Microsoft · Priority Queue Pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/priority-queue)
