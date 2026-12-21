# P20-15 · Respect Node writable stream backpressure

**Suggested agent IDs** 15, 49

**Deliverable** Implementation pattern for Node.js streams

## Quick guidance

For Node.js 22 writable streams, a false return from write means the producer should pause until drain or termination. The chunk has already been accepted. Prefer a managed stream pipeline when its cancellation and cleanup semantics fit.

## Implementation pattern

Pause a Node 22 stream producer when a consumer falls behind and verify bounded buffering and exact output.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Use a controlled slow writable and sequence-numbered chunks. Honor backpressure at the actual producer. Record pending bytes, completion, errors and cancellation. Treat the high-water mark as a threshold rather than a hard memory cap. |
| Counterexample | Retrying the same chunk after drain duplicates it. Continuing to enqueue regardless of the return value creates avoidable buffering. Waiting only for drain can hang after an error. |

## Worked example

An export pushes 1,000 numbered rows into a delayed destination. Pause at the threshold and resume with the next row. Inject an early failure on a second run.

## Acceptance check

Verify all rows arrive in order once, producer progress slows under pressure and a failed destination ends the operation without a false success.

## Reference

[Node.js streams](https://nodejs.org/api/stream.html)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
