# P20-23 · Separate TanStack Query caches by request identity

**Suggested agent IDs** 15, 59

**Deliverable** Implementation pattern for TanStack Query keys

## Quick guidance

For TanStack Query v5, include every changing request dependency that affects returned data in a serializable query key. Isolate account and warehouse scope, page and filters. Keep credentials out of cache identifiers.

## Implementation pattern

Define TanStack Query v5 keys for tenant, page and filters and verify independent cache hits after switching scope.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Define a consistent key factory. Use the same canonical values in the key and query function. Record when scope changes require clearing private cached data. Enforce authorization independently on the server. |
| Counterexample | Sharing one inventory key while the request closes over the selected warehouse lets different results compete for one slot. Mutating a filter object after key construction obscures the actual data identity. |

## Worked example

Request active items on page one in warehouses A and B. A delayed A response arrives after B is selected. Each result belongs only to its own cache entry.

## Acceptance check

Switch scopes and filters with a delayed request. Inspect keys and rendered item IDs. Verify returning to A follows freshness policy and unauthorized data is never displayed.

## Reference

[TanStack Query keys](https://tanstack.com/query/v5/docs/framework/react/guides/query-keys)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
