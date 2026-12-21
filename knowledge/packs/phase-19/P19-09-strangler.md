# P19-09 · Move legacy reads behind a strangler facade

Replace one read route at a time. Keep one authoritative writer while comparing old and new results for identical inputs.

## Migration mapping

For a read-only legacy lookup, put the routing decision at one facade. Keep the original endpoint available and compare against a frozen batch before changing traffic.

| Legacy input or result | Replacement rule |
|---|---|
| Site 07, item 0012 | Keep both strings intact |
| Quantity 0 | Return a present row with zero |
| Missing item | Preserve the documented missing response |

Shadow reads only. Promote a single site after parity. A numeric conversion of 0012 can quietly select a different item. Keep writes routed to the original system.

## Acceptance check

Compare the three fixtures at the same cutoff. Force a mismatch, switch the site back and prove the next request uses the legacy response without a data restore.

**Deliverable** — Route map and rollback comparison

## Reference

[Microsoft · Strangler Fig Pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/strangler-fig)
