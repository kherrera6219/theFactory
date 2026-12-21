# P19-15 · Transfer oversized payloads with a claim check

Move large payloads outside the queue and define reference lifetime, authorized access and cleanup before dispatch.

## Implementation pattern

Use a claim check when an export exceeds the broker payload limit and consumers can access an authorized object store. Save an immutable object before enqueueing its opaque reference, length and version. Resolve with the consumer's scoped identity.

For a two-day redelivery window, a one-hour object lifetime makes normal recovery impossible. Retain through the agreed retry and replay window, subject to retention policy. Track orphaned uploads when enqueueing fails. Acknowledging delivery before verifying the object risks losing the job.

## Acceptance check

Replay near expiry, simulate a missing object and attempt access as another tenant. Require one accepted import, a clear recovery status on absence and denied cross-tenant reads. Confirm cleanup after the window.

**Deliverable** — Reference lifecycle contract

## Reference

[Microsoft · Claim Check pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/claim-check)
