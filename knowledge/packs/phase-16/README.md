# Phase 16 · Operations and service recovery

These 14 playbooks cover capacity tests, incident coordination, recovery evidence and follow-up. The [manifest](manifest.json) lists ingestion candidates. This guide and the [retrieval fixtures](acceptance.json) stay outside the indexed corpus.

## Recovery rehearsal

Use synthetic event records and an isolated recovery environment. Keep production endpoints, real customer data, actual notifications and provider calls outside the exercise. No playbook grants authority for service changes. Platform examples apply only when the deployment supports the documented behavior.

1. Simulate an export backlog. Compare arrival and completion rates with worker memory and latency. Distinguish unfinished work from dropped requests.
2. Rehearse a primary storage interruption and an unrelated alert. Assign incident command, record impact, preserve alternative explanations and transfer ownership explicitly.
3. On authorized test copies, check database, queue and object evidence against one synthetic release receipt. Keep consumers paused while reconciling completed effects and missing records.
4. Measure time to a successful user workflow and age of the last consistent event. Record each objective separately. Identify at least one recovery gap and assign an owner and repeatable verification test.

For each decision retain the source revision, platform version, synthetic workload, measurement window, expected and observed outcomes, responsible reviewer and follow-up. Distinguish simulated evidence from observed recovery in an approved deployment.

## Playbooks

| ID | Topic | Agent IDs |
|---|---|---|
| [P16-01](P16-01-arrival-rate.md) | Measure sustainable arrival rates without hiding saturation | 49, 55, 09 |
| [P16-02](P16-02-tail-latency.md) | Compute fleet latency percentiles from compatible measurements | 49, 55 |
| [P16-03](P16-03-memory-headroom.md) | Distinguish a container memory limit from host pressure | 09, 49, 55 |
| [P16-04](P16-04-queue-drain.md) | Estimate backlog drain time from net throughput | 55, 49, 03 |
| [P16-05](P16-05-probe-states.md) | Prevent pods restarting during a database outage | 48, 55, 11 |
| [P16-06](P16-06-alert-storm.md) | Group alert storms without suppressing unrelated incidents | 55, 48 |
| [P16-07](P16-07-incident-command.md) | Transfer incident command without losing decisions | 55, 02, 51 |
| [P16-08](P16-08-incident-timeline.md) | Distinguish a deployment regression from an upstream outage | 55, 49, 60 |
| [P16-09](P16-09-canary-decision.md) | Decide whether to pause a canary rollout | 11, 55, 49 |
| [P16-10](P16-10-pg-backup.md) | Verify a PostgreSQL physical base backup before restore | 45, 55, 11 |
| [P16-11](P16-11-redis-recovery.md) | Classify Redis recovery data before resuming workers | 55, 48, 03 |
| [P16-12](P16-12-object-restore.md) | Recover an exact version of a stored artifact | 55, 11, 07 |
| [P16-13](P16-13-restore-drill.md) | Measure recovery time and recovered data age independently | 55, 45, 60 |
| [P16-14](P16-14-postmortem.md) | Close incident actions with a repeatable prevention test | 55, 02, 51, 60 |

## Offline preview

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-16 --check-acceptance knowledge/packs/phase-16/acceptance.json
```

The preview checks document structure and lexical retrieval only. No recovery actions are executed.
