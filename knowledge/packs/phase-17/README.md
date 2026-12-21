# Phase 17 · Agent coordination and resource budgets

These 14 playbooks address when to delegate, what evidence each worker needs, and how the coordinator manages spending, interruptions and backlogs. The [manifest](manifest.json) lists the ingestion candidates. The [test questions](acceptance.json) and this guide are supporting files.

## Offline scheduling rehearsal

Use a fake clock, provider and cost ledger. These are expected decisions for a proposed test, not claims about the running system.

1. Give two workers a shared 100-cent allowance and two independent 70-cent requests. Exactly one succeeds. Keep the rejected request queued without sending it.
2. Settle the winning request at 45 cents. Its 25-cent unused reservation returns to available funds. The second request still exceeds the 55-cent headroom.
3. Change the second estimate to 50 cents under a verified output limit. Simulate a 429 response with a delay longer than the remaining deadline. The coordinator reports the blocker and keeps the QC window intact.
4. Simulate an expired lease and late result. Accept one authorized publication. Reconcile both requests by their unique identities, independently of which result won.

## Playbooks

| ID | Topic | Agent IDs |
|---|---|---|
| [P17-01](P17-01-ready-work.md) | Schedule independent slices without a wave barrier | 02, 12, 18, 24, 30, 44 |
| [P17-02](P17-02-cancellation.md) | Cancel sibling tasks when a parallel mission stops | 03, 04, 41, 49 |
| [P17-03](P17-03-backpressure.md) | Bound queued work when generation outruns QC | 03, 41, 49, 55 |
| [P17-04](P17-04-permits.md) | Allocate concurrent provider slots fairly | 03, 04, 49 |
| [P17-05](P17-05-rate-limit.md) | Apply an HTTP 429 cooldown to the right queue | 03, 04, 55 |
| [P17-06](P17-06-deadline.md) | Budget wall time across planning, generation and QC | 02, 03, 04, 49 |
| [P17-07](P17-07-worker-lease.md) | Recover an abandoned task without accepting stale output | 03, 07, 55 |
| [P17-08](P17-08-spend-race.md) | Prevent two agents spending the same remaining budget | 04, 03, 02 |
| [P17-09](P17-09-request-fit.md) | Fit an assembled request inside model limits | 03, 04, 06 |
| [P17-10](P17-10-context-selection.md) | Choose which legacy repository files a specialist needs for a small change | 06, 44, 46 |
| [P17-11](P17-11-handoff-schema.md) | Validate a structured agent handoff before scheduling | 01, 02, 60 |
| [P17-12](P17-12-delegation.md) | Estimate when more parallel coding workers make a mission slower | 02, 12, 18, 24, 30 |
| [P17-13](P17-13-routing-eval.md) | Compare model routes on accepted mission outcomes | 02, 04, 60 |
| [P17-14](P17-14-search-depth.md) | Find older playbooks missing from a catalog beyond 200 documents | 06, 45, 60 |

## Offline preview

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-17 --check-acceptance knowledge/packs/phase-17/acceptance.json
```

A preview checks retrieval, not scheduling correctness or actual provider behavior.
