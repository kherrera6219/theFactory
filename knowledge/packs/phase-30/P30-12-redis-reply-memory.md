# P30-12 · Bound Redis pipeline batches by latency and memory

**Suggested agent IDs** 45, 49, 59

**Deliverable** Redis batch limits and buffer measurements

## Quick guidance

Bound queued Redis replies by bytes and time as well as command count. Check reply order and separate commands that depend on an earlier result.

## Decision matrix

Choose individual requests for dependent reads, fixed batches for predictable small replies and a byte limit plus a flush deadline for variable replies. Reserve space for concurrent connections. A command count alone cannot bound memory when values vary widely.

## Worked example

Use two isolated Linux VMs with 4 GiB RAM each. Replay 40,000 independent reads on eight connections at round-trip delays of 1 and 20 ms. Compare single reads, batches of 64 and batches capped at 64 commands, 256 KiB estimated replies or 3 ms, whichever comes first. With 32 KiB payloads, eight replies already fill the payload allowance. Account separately for protocol and client overhead.

## Acceptance check

Track peak client memory, Redis output buffers and p99 enqueue-to-result delay. Verify response order against the ordered key list. Reject any configuration above the agreed memory or latency budget. If a second key depends on the first reply, wait for that reply before issuing the lookup.

## Reference

[Redis • Pipelining](https://redis.io/docs/latest/develop/using-commands/pipelining/)
