# Phase 21 · Database engineering and optimization

The [manifest](manifest.json) lists 20 draft resources covering PostgreSQL, SQL Server, MySQL, SQLite, Redis, Qdrant, Milvus and Neo4j. This guide and the [retrieval fixtures](acceptance.json) support review. The examples are synthetic and the thresholds illustrate local decisions.

## Pack review conditions

- Use an isolated, authorized fixture. Preserve the source data, engine edition, statistics, schema, index definitions, configuration, workload parameters and dataset identity. Never apply a schema or runtime change from a playbook automatically.
- Check product documentation for the deployed release before adopting any query plan syntax, runtime option or consistency behavior. A moving documentation URL is not a version guarantee.
- Compare a single change against the same workload. Keep cold and warm observations separate. Record failed queries and excluded samples. Check result identity before accepting speed gains. An estimated execution plan cannot establish elapsed time.
- Separate authorization, visibility, correctness and speed. A fast retrieval can still contain an unauthorized or stale record. Missing evidence leaves that decision unverified.

## Example review sheet

A synthetic queue serves both dispatchers and auditors. A partial index improves the median dispatcher time. The team reviews the slowest responses and a second workload before approving a deployment.

| Question | Before | Candidate | Decision owner |
|---|---|---|---|
| Same result on a fixed snapshot | 80 ordered keys | Same 80 ordered keys | Tester accepts this fixture |
| Dispatch p95 over 100 runs | 70 ms | 96 ms | Performance owner rejects against the example 80 ms ceiling |
| Dispatch median over 100 runs | 32 ms | 18 ms | Performance owner retains as a separate measurement |
| Audit query and status updates | No samples | No samples | Database owner requires a controlled run |

The example demonstrates an inconclusive workload and a failed tail-latency gate. Preserve both plans, the sample distributions and a reversal option. Do not infer that a particular index causes this outcome on other datasets.

## Resource index

| ID | Topic | Format | Suggested agents |
|---|---|---|---|
| [P21-01](P21-01-supplier-history.md) | Normalize supplier facts without rewriting invoice history | Decision matrix | 45, 44 |
| [P21-02](P21-02-reservation-key.md) | Enforce cross-row invariants with PostgreSQL constraints | Implementation pattern | 45, 10 |
| [P21-03](P21-03-plan-scorecard.md) | Read PostgreSQL execution plans before changing a query | Quality scorecard | 45, 49 |
| [P21-04](P21-04-correlated-filters.md) | Correct correlated-column selectivity estimates | Troubleshooting tree | 45, 49 |
| [P21-05](P21-05-partial-index.md) | Choose a partial index for active work only | Decision matrix | 45, 49 |
| [P21-06](P21-06-range-pruning.md) | Prove range partition pruning at month boundaries | Acceptance criteria library | 45, 55 |
| [P21-07](P21-07-subscriber-conflicts.md) | Reconcile PostgreSQL logical replication conflicts | Troubleshooting tree | 45, 55, 47 |
| [P21-08](P21-08-query-store.md) | Isolate SQL Server plan regressions with Query Store | Troubleshooting tree | 45, 49, 55 |
| [P21-09](P21-09-included-columns.md) | Select included columns for a SQL Server covering index | Decision matrix | 45, 49 |
| [P21-10](P21-10-sqlserver-snapshots.md) | Choose statement or transaction snapshots in SQL Server | Acceptance criteria library | 45, 44, 10 |
| [P21-11](P21-11-mysql-key-order.md) | Order MySQL composite index columns for mixed queries | Decision matrix | 45, 49 |
| [P21-12](P21-12-innodb-deadlock.md) | Recover an InnoDB deadlock without double posting | Troubleshooting tree | 45, 59, 10 |
| [P21-13](P21-13-gtid-read.md) | Gate MySQL replica reads on an executed GTID | Implementation pattern | 45, 55, 59 |
| [P21-14](P21-14-sqlite-sort.md) | Diagnose SQLite temporary sorting in desktop lists | Troubleshooting tree | 45, 48, 49 |
| [P21-15](P21-15-sqlite-fk.md) | Verify SQLite foreign keys on every connection | Acceptance criteria library | 45, 48, 10 |
| [P21-16](P21-16-sqlite-snapshot.md) | Recover a stale SQLite WAL reader before writing | Troubleshooting tree | 45, 48, 41 |
| [P21-17](P21-17-redis-eviction.md) | Choose Redis eviction behavior for disposable caches | Decision matrix | 55, 45, 44 |
| [P21-18](P21-18-qdrant-filters.md) | Index Qdrant payload filters by field type | Quality scorecard | 06, 45, 49 |
| [P21-19](P21-19-milvus-visibility.md) | Choose Milvus consistency for newly inserted documents | Decision matrix | 06, 45, 60 |
| [P21-20](P21-20-neo4j-profile.md) | Find Neo4j traversal fan-out with PROFILE | Troubleshooting tree | 45, 46, 49 |

## Offline preview

From the repository root using the project Python environment, run the following command.

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-21 --check-acceptance knowledge/packs/phase-21/acceptance.json
```

The preview tests pack structure and lexical results, without exercising database behavior or publishing the pack.
