# P12-09 · Probe a recovering dependency without flooding it

**Suggested agent IDs** 55, 59, 49

**Deliverable** Circuit transition table

## Quick guidance

Use a bounded failure window to open a circuit, reject new calls promptly while open and limit half-open probes during recovery. Scope the breaker to the failing dependency or operation.

## How to apply it

Define dependency health failures separately from caller validation errors. Choose threshold, cooldown, probe concurrency and close criteria from measured behavior. Document which operations may return stale results and which must fail visibly.

## Worked example

A thumbnail service fails while metadata reads remain healthy. Open the thumbnail circuit only. Show previews as unavailable and allow one probe after the cooldown.

## Acceptance check

Invalid requests leave the circuit closed. An outage opens it. A failed probe reopens it. Successful recovery restores traffic without a surge.

## Reference

[Microsoft • Circuit Breaker](https://learn.microsoft.com/en-us/azure/architecture/patterns/circuit-breaker)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
