# P17-03 · Bound queued work when generation outruns QC

**Suggested agent IDs** 03, 41, 49, 55

**Deliverable** Queue capacity and saturation trace

## Quick guidance

Bound the handoff queue between producers and validators. Apply backpressure before generating more large responses. Track queue age, item size and work in flight separately. A count limit alone cannot bound memory for uneven artifacts.

## How to apply it

Store large responses once and enqueue scoped references. Set capacity from measured validator throughput and a memory budget. Pause admission when full. Pair each get with one task completion acknowledgement after disposition. Persist retry or failure records before acknowledging a failed item.

## Worked example

Six producers finish while two validators are busy. With four pending slots the next producer waits. A large response already in memory still counts toward the resource budget.

## Acceptance check

Slow validation deliberately. Verify bounded pending references, no lost artifacts, visible queue delay and recovery when validators resume. A drained queue can still contain failed work in its receipts.

## Reference

[Python • asyncio queues](https://docs.python.org/3/library/asyncio-queue.html)

Original theFactory guidance prepared 2026-12-21. The fixture and decision criteria are local recommendations. See the [pack guide](README.md).
