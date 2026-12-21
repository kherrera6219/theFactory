# P19-18 · Scale competing consumers without reordering records

Choose a unit of ordering before adding workers. Parallelize independent keys and serialize dependent changes per key.

## Implementation pattern

For a shared work queue, identify dependent updates by site and SKU. Use keyed routing with a single active handler per key and check the expected sequence on persistence. Independent keys can run concurrently. A queue alone cannot guarantee completion order.

East/A starts at sequence 6. Delay update 7 and deliver 8 to another worker. Hold 8 until 7 commits. West/A can complete meanwhile. If a gap persists, reconcile the missing update before proceeding.

## Acceptance check

Replay 7 after 8 commits. Require no repeated effect and an ordered East history of 6, 7, 8. Retain start and finish times showing West made progress during the delay.

**Deliverable** — Ordering keys and concurrency trace

## Reference

[Microsoft · Competing Consumers Pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/competing-consumers)
