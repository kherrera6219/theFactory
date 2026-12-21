# P17-04 · Allocate concurrent provider slots fairly

**Suggested agent IDs** 03, 04, 49

**Deliverable** Slot allocation and wait-time report

## Quick guidance

Separate provider capacity from per-mission concurrency. Use bounded permits for in-flight calls, an explicit fairness policy for queued requests and shared accounting when several processes use the same provider.

## How to apply it

Start with a provider ceiling, mission cap and priority classes. Select a ready job before acquiring capacity. Release the permit on success, exception or cancellation. Avoid holding it while waiting for another permit or during cooldown. A local semaphore cannot coordinate independent processes.

## Worked example

Two missions share three slots. The larger mission has a two-call cap while both wait. The smaller mission gets a turn. Any policy for borrowing idle capacity must return slots at the next dispatch boundary.

## Acceptance check

Test a cancelled waiter, a failed request and a long queue. Capacity recovers without double release. Measure maximum wait by mission instead of relying on semaphore ordering.

## Reference

[Python • asyncio synchronization primitives](https://docs.python.org/3/library/asyncio-sync.html)

Original theFactory guidance prepared 2026-12-21. The fixture and decision criteria are local recommendations. See the [pack guide](README.md).
