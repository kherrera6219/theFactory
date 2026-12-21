# Phase 19 · Architecture and design patterns

Draft for review. Begin with the first three decisions for a read-only inventory pilot. Later scenarios are independent extensions. Examples and thresholds are synthetic. Verify each against the target runtime and operating agreement.

[Source register](../../../docs/knowledge/v3-sources/phase-19.csv) · [Manifest](manifest.json) · [Retrieval questions](acceptance.json)

- [P19-01 · Choose a modular monolith or services for a legacy inventory export](P19-01-modular.md)
- [P19-02 · Invert dependencies with inventory ports and adapters](P19-02-ports.md)
- [P19-03 · Diagnose a stale CQRS read model after import](P19-03-cqrs.md)
- [P19-04 · Separate bounded contexts for warehouse and sales](P19-04-contexts.md)
- [P19-05 · Choose the aggregate root for stock reservations](P19-05-aggregate.md)
- [P19-06 · Scope .NET dependency injection for a singleton worker with a scoped database context](P19-06-lifetimes.md)
- [P19-07 · Enforce Java layer dependencies with ArchUnit](P19-07-archunit.md)
- [P19-08 · Rebuild event sourced state without repeating effects](P19-08-replay.md)
- [P19-09 · Move legacy reads behind a strangler facade](P19-09-strangler.md)
- [P19-10 · Refresh a materialized view without partial totals](P19-10-view.md)
- [P19-11 · Trace stale cache-aside reads after invalidation](P19-11-cache.md)
- [P19-12 · Decide when clients need separate backends](P19-12-bff.md)
- [P19-13 · Handle partial gateway aggregation failures](P19-13-gateway.md)
- [P19-14 · Place a telemetry sidecar beside a worker](P19-14-sidecar.md)
- [P19-15 · Transfer oversized payloads with a claim check](P19-15-claims.md)
- [P19-16 · Restart pipes and filters at a safe boundary](P19-16-filters.md)
- [P19-17 · Prevent starvation in priority queues](P19-17-priority.md)
- [P19-18 · Scale competing consumers without reordering records](P19-18-consumers.md)
- [P19-19 · Fence a former leader after lease expiry](P19-19-election.md)
- [P19-20 · Select a shard key for uneven tenants](P19-20-shards.md)
