# Phase 11 · Data conversion and cutover

Fourteen draft playbooks extend the [legacy discovery pack](../phase-09/README.md) and [legacy migration foundations](../phase-04/README.md). The [manifest](manifest.json) lists the only ingestion candidates. This guide and the [retrieval fixtures](acceptance.json) are supporting material.

## Operating boundary

Use an authorized read-only source copy and synthetic or appropriately protected fixtures. Keep converted records, rejected records and rehearsal outputs in isolated staging. Preserve original bytes, source identity, transformation version and evidence locators. No playbook authorizes changing a production system, initiating a cutover or executing imported jobs.

PostgreSQL and AWS examples apply to the named products. Check the installed release, deployment settings and source dialect before applying product-specific rules. Do not assume the same behavior across engines.

## Rehearsal for an interrupted migration

| Stage | Synthetic condition | Expected evidence |
|---|---|---|
| Conversion | Two accounts share a local ID across tenants. One input contains a quoted empty field. | Tenant-scoped crosswalk and preserved empty value |
| Restart | A batch commit succeeds but the acknowledgment is lost. | Replaying the same input leaves the destination unchanged |
| Reconciliation | One copy of A becomes an extra copy of B with the same amount. | Both discrepancies detected despite unchanged counts and totals |
| Readiness | A subscription is quiet and one generator still points at a copied ID. | No handoff until stream coverage and first-write checks succeed |
| Recovery | The new writer accepts order 901 before a fault. | Return decision accounts for order 901 and prevents duplicate effects |

Record the rehearsal owner, source snapshot, target revision, checkpoints, last committed change per stream, outstanding discrepancies and fallback decision. State the measured recovery time and data gap independently. Never claim that a successful offline preview qualifies a real migration.

## Playbooks

| ID | Topic | Agent IDs |
|---|---|---|
| [P11-01](P11-01-csv-nulls.md) | Preserve the distinction between blank text and missing fields | 47, 45, 40 |
| [P11-02](P11-02-unicode-keys.md) | Detect identity collisions during Unicode conversion | 47, 53, 45 |
| [P11-03](P11-03-clock-fold.md) | Resolve repeated local times without changing event order | 47, 14, 45 |
| [P11-04](P11-04-foreign-keys.md) | Reconcile parent and child keys after remapping | 47, 45, 10 |
| [P11-05](P11-05-batch-cursor.md) | Resume chunked extraction at the last committed boundary | 47, 45, 55 |
| [P11-06](P11-06-replay-identity.md) | Separate duplicate delivery from conflicting updates | 47, 45, 59 |
| [P11-07](P11-07-bag-difference.md) | Find duplicated records hidden by matching totals | 47, 45, 10 |
| [P11-08](P11-08-nullable-diff.md) | Compare NULL and zero with a null-aware SQL filter | 47, 45, 10 |
| [P11-09](P11-09-cdc-identity.md) | Verify update and delete coverage in change capture | 45, 47, 55 |
| [P11-10](P11-10-sequences.md) | Prevent duplicate IDs on the first insert after replication | 45, 47, 55 |
| [P11-11](P11-11-replication-readiness.md) | Prove replication catch-up at a cutover watermark | 55, 47, 45 |
| [P11-12](P11-12-validation-exceptions.md) | Decide whether migration validation is actually complete | 47, 10, 60 |
| [P11-13](P11-13-write-handoff.md) | Rehearse transfer of write authority and return decisions | 55, 47, 02, 11 |
| [P11-14](P11-14-restore-drill.md) | Measure recovery from a base backup and archived changes | 55, 45, 47 |

## Offline preview

From the repository root in the project Python environment, run the following command.

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-11 --check-acceptance knowledge/packs/phase-11/acceptance.json
```

The preview checks pack structure and retrieval. No live database connection or provider call is required.
