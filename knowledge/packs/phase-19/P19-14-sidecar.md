# P19-14 · Place a telemetry sidecar beside a worker

Compare a library, a per-worker companion and a shared collector using failure isolation, deployment coupling and resource cost.

## Decision matrix

A mixed-language worker fleet needs consistent telemetry. Compare the same burst with one worker restarting mid-export.

| Placement | Deployment | Failure and resource cost |
|---|---|---|
| Library | Release with worker | Small footprint, language-specific updates |
| Sidecar | One companion per worker | Local buffering, repeated memory cost |
| Shared collector | Independent pool | Central upgrades, shared outage risk |

Choose the companion for per-worker translation when the memory allowance covers every replica. Route mandatory audit records separately if telemetry can be dropped.

## Acceptance check

Stop the companion under load. Check bounded buffering, visible loss counters and continued business operations. Multiply peak companion memory by planned replicas before accepting.

**Deliverable** — Telemetry placement record

## Reference

[Microsoft · Sidecar Pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/sidecar)
