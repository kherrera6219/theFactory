# Phase 12 · Architecture and integration

These 14 draft playbooks cover service contracts, version coexistence, event delivery and failure isolation. Select patterns according to the actual system. Vendor examples do not require adding services to theFactory.

## Integration review rehearsal

Use a synthetic report operation and local test doubles. Record the intended outcome, observed result, component version and evidence owner for each case.

1. Compare proposed and deployed consumer and provider versions including intermediate deployment states and rollback combinations.
2. Trace a request from acceptance through event delivery to an authorized result. Distinguish operation, event and correlation IDs.
3. Simulate broker interruption after a business commit and worker interruption before acknowledgement. Check for lost work and duplicate effects.
4. Introduce a slow dependency with a busy report queue. Verify bounded queueing, surviving interactive capacity and a controlled recovery probe.
5. Inspect the final status after a client reconnects. A broker confirm alone cannot close the exercise.

## Playbooks

| ID | Topic | Agent IDs |
|---|---|---|
| [P12-01](P12-01-translation-adapter.md) | Isolate legacy status codes behind a new service adapter | 44, 46, 59 |
| [P12-02](P12-02-protobuf-evolution.md) | Preserve Protocol Buffers field identity across versions | 44, 59, 10 |
| [P12-03](P12-03-pact-matrix.md) | Check deployed consumer and provider combinations | 59, 10, 11 |
| [P12-04](P12-04-asyncapi-channels.md) | Define message contracts from each application’s perspective | 44, 59, 10 |
| [P12-05](P12-05-event-identity.md) | Separate event identity from workflow correlation | 59, 44, 55 |
| [P12-06](P12-06-transactional-outbox.md) | Recover a committed change when event publication fails | 45, 59, 55 |
| [P12-07](P12-07-compensation.md) | Undo completed workflow steps without erasing later changes | 44, 45, 59 |
| [P12-08](P12-08-grpc-deadlines.md) | Stop downstream RPCs when the client times out | 59, 49, 55 |
| [P12-09](P12-09-circuit-breaker.md) | Probe a recovering dependency without flooding it | 55, 59, 49 |
| [P12-10](P12-10-bulkhead.md) | Protect critical traffic from slow background work | 49, 55, 44 |
| [P12-11](P12-11-rabbitmq-confirms.md) | Distinguish broker confirmation from consumer completion | 59, 55, 10 |
| [P12-12](P12-12-dead-letter.md) | Quarantine poison messages and control redrive | 55, 59, 10 |
| [P12-13](P12-13-pagination.md) | Traverse a collection without dropping short pages | 59, 45, 10 |
| [P12-14](P12-14-async-job.md) | Track accepted background jobs to a terminal outcome | 59, 44, 42 |

## Offline preview

The [manifest](manifest.json) lists eligible playbooks. This guide and [query fixtures](acceptance.json) are supporting files.

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-12 --check-acceptance knowledge/packs/phase-12/acceptance.json
```

A lexical match establishes retrieval only. Production behavior requires separate evidence.
