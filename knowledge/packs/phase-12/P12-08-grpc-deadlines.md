# P12-08 · Stop downstream RPCs when the client times out

**Suggested agent IDs** 59, 49, 55

**Deliverable** Per-hop cancellation trace

## Quick guidance

Set a realistic gRPC deadline and propagate remaining time to downstream calls. Reserve time for cleanup. A caller timeout cannot prove the server stopped performing work or that a committed effect was reversed.

## How to apply it

Verify deadline propagation for the selected runtime. Subtract queueing and validation time. Stop work owned by a cancelled request, except separately accepted durable operations. Reconcile uncertain outcomes before repeating a write.

## Worked example

An operation has 300 ms left. Reserve 50 ms for returning the result. Allow at most 250 ms for its child and decline to start when the remaining time cannot support useful work.

## Acceptance check

Delay the parent. Verify a shorter child deadline, no orphan worker and a discoverable receipt for any committed effect.

## Reference

[gRPC • Deadlines](https://grpc.io/docs/guides/deadlines/)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
