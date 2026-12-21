# P19-20 · Select a shard key for uneven tenants

Compare concentration, query fan-out and migration cost using the busiest tenant. Reject distribution assumptions based on averages alone.

## Decision matrix

Tenant A produces 80 of 100 requests. Its traffic is evenly split across four sites. Most requests ask for one site.

| Key | Busiest logical key | Query cost |
|---|---|---|
| Tenant | 80 requests | One destination per tenant |
| Tenant and site | 20 for each A site | Tenant reports merge four site results |
| Random row | Potentially dispersed | Site queries may visit every partition |

Prefer tenant and site for this workload if routing places hot sites on distinct shards. Record the mapping version and cost of moving a site. A single busy site would weaken the case.

## Acceptance check

Replay the distribution against actual placement. Compare maximum load, query fan-out and totals before and after moving a site. Reject the choice if one physical shard still receives all four hot keys.

**Deliverable** — Shard distribution and routing matrix

## Reference

[Microsoft · Sharding Pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/sharding)
