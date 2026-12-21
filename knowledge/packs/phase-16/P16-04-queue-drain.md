# P16-04 · Estimate backlog drain time from net throughput

**Suggested agent IDs** 55, 49, 03

**Deliverable** Backlog projection and limiting resource

## Quick guidance

Measure ready backlog, oldest job age, effective worker count, continuing arrivals and successful completions in common units. Estimate queue drain time using net throughput only while completions exceed arrivals. Treat an unbounded or growing backlog as a separate operating state.

## How to apply it

1. Count logical jobs once. Track retries, leased jobs, delayed work and dead letters separately. Split the estimate by service class when jobs have very different durations. Confirm the observation window represents sustained conditions.
2. For a stable pool and fixed job mix, divide ready backlog by the excess completion rate over incoming work. State assumptions about in-flight work. Recompute after a provider quota or downstream constraint changes. The estimate is a planning aid, not an individual ETA.

## Worked example

A queue holds 120 jobs. Workers finish 30 per minute while 20 arrive. Estimated drain time is 12 minutes. If completions fall to 18 per minute, backlog grows by two per minute.

## Acceptance check

Replay decreasing, flat and growing queues. A flat queue must not produce a finite drain prediction. Verify that oldest job age improves so starvation is visible.

## Reference

[AWS • Scaling policy based on Amazon SQS](https://docs.aws.amazon.com/autoscaling/ec2/userguide/as-using-sqs-queue.html)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
