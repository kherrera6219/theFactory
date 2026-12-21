# P19-08 · Rebuild event sourced state without repeating effects

Separate replayable state changes from outbound actions and retain event ordering. Compare reconstruction from a snapshot with reconstruction from origin.

## Implementation pattern

Use event sourcing when the sequence of decisions is itself required. Define stable stream versions and deterministic transitions. Run replay with external dispatch disabled. Keep a separate record of effects emitted during live processing.

Start with receipt +12 at v1, hold 3 at v2 and release 1 at v3. A snapshot after v2 stores 12 physical and 3 held. Apply only v3 to that snapshot. Replaying v2 again understates available stock. If only current totals matter, compare the cost of maintaining history with a conventional record.

## Acceptance check

Both reconstruction paths must yield 12 physical, 2 held and 10 free. Require zero outbound messages during replay. A missing v2 in a full replay must halt reconstruction.

**Deliverable** — Replay ledger and effect count

## Reference

[Microsoft · Event Sourcing Pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/event-sourcing)
