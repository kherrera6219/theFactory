# P26-14 · Inventory every outbound dependency for disconnected operation

**Suggested agent IDs** 54, 48, 06, 55

**Deliverable** Disconnected dependency and ownership register

## Quick guidance

Inventory every outbound dependency before declaring a private installation ready for disconnected use. Record each destination, trigger, local replacement or unavailable capability, responsible owner and proof from a network-isolated rehearsal.

## Engineering template

Required fields include workload, destination, purpose, data class, trigger, local alternative, outage behavior, owner and last verified build. Maintain one row per destination, including periodic tasks. Reopen review when the deployment profile, provider or software version changes.

## Worked example

| Synthetic dependency | Disconnected decision | Owner |
|---|---|---|
| Sign-in and certificate validation | Local identity and trust services | Identity team |
| Time and DNS | Site clock and resolver | Network team |
| Model and embedding APIs | Approved local inference or visibly unavailable | AI operator |
| Registries and updates | Reviewed offline repository | Release owner |
| License checks and telemetry | Confirm offline entitlement and retain local records | Operations |

## Acceptance check

Repeat cold start, daily work, restart and scheduled maintenance with public access disabled. Match observed attempts to the inventory without collecting private payloads. Investigate every unexplained destination and require an explicit decision for each unsupported service.

## Reference

[Azure Local • Disconnected operations](https://learn.microsoft.com/en-us/azure/azure-local/manage/disconnected-operations-overview)
