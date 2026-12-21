# P15-03 · Preserve project scope through search and queue processing

**Suggested agent IDs** 05, 06, 45

**Deliverable** Cross-scope search and worker review

## Quick guidance

Derive organization and project scope from authenticated membership. Carry verified context into jobs, storage queries, search filters and cache keys. Recheck eligibility before returning content. Project display names cannot identify a tenant.

## How to apply it

1. Build a fixture with two distinct owners using the same document title, local ID and search phrase. Mark each result with an independent synthetic marker. Require isolation in suggestions, counts, logs and result bodies.
2. Verify the background worker receives a scoped job identity and honors current access rules. Test an unavailable scoped index without relaxing filters. Treat missing tenant context as an unresolved permission decision.

## Worked example

Both organizations call their workspace Pilot. After the first search warms a cache, the second organization requests the same term. Only its own document can appear. If membership ends before a queued export runs, reassess that export.

## Acceptance check

Repeat the queries in reverse order. No foreign snippets, object IDs or counts appear. A worker lacking valid context produces no export.

## Reference

[OWASP • Multi-tenant security](https://cheatsheetseries.owasp.org/cheatsheets/Multi_Tenant_Security_Cheat_Sheet.html)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
