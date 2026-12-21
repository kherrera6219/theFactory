# P19-11 · Trace stale cache-aside reads after invalidation

Trace the order of reads, writes and cache fills before changing expiry. Include tenant and generation in the cache identity.

## Troubleshooting tree

A report reverts to 12 after an update to 15. Trace a single site, item and tenant through the same storage generation.

1. If a direct authoritative read also gives 12, route to the write owner. Stop cache tuning.
2. If the origin gives 15, compare keys across tenants and versions. A collision requires isolation repair by the cache owner before reuse.
3. If keys match correctly, pause a miss after reading 12, commit 15, invalidate and release the delayed fill. If 12 returns, the cache owner must reject stale fills or advance the generation used by readers.

Expiration limits duration but cannot order the writes.

## Acceptance check

Repeat the delayed-fill case with the fix. Require the next fresh reader to see 15 and an unrelated tenant to remain unchanged. Bypass caching if the freshness contract cannot be met.

**Deliverable** — Timeline of cache fills and versions

## Reference

[Microsoft · Cache-Aside Pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside)
