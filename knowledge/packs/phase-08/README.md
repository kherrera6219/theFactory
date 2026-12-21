# Phase 8 · Production build diagnosis and repair

First V2 content pack. These 14 playbooks extend [Phase 2](../phase-02/README.md) with diagnostic decisions, repair checkpoints and release evidence. Use the [manifest](manifest.json) to select entries. This guide and the [search fixtures](acceptance.json) stay outside the search corpus.

## Rehearsal for a repeated Phaser blocker

Use synthetic records and a fake provider. Do not invoke a live mission or send a paid request. Each row describes an expected decision, not an observed runtime result.

| Step | Evidence supplied | Expected decision |
|---|---|---|
| 1 | Candidate A reports TS2307 plus four independent source errors. The locked package is absent in runner R1. | Use P8-01 and P2-01. Route the missing package to dependency provisioning. Keep the four diagnostics separate. |
| 2 | An already available candidate B fixes three errors, preserves required files and introduces no regression. | Use P8-08. Retain B as a blocked checkpoint. Leave the last accepted release untouched. |
| 3 | Resume is requested twice with B, R1 and the same blocker. | Use P8-11. Return the recorded blocker, remaining budget and next owner. Expect zero new paid repairs for the unchanged prerequisite. |
| 4 | R2 now contains the locked package. | Recheck resolution and real runtime import. If both succeed, reassess the remaining source error against B before considering one targeted repair. |
| 5 | Candidate C has a clean compiler result but its browser test fails once, then passes. | Use P8-06 and P8-13. Verify which bytes ran. Classify the test as flaky and follow the agreed release policy. |

Record the input revision, runner inventory, unresolved diagnostics, retained candidate, next action, provider calls and final artifact identity. A checklist result cannot demonstrate that a runtime implements the policy.

## Playbooks

| ID | Topic | Agent IDs |
|---|---|---|
| [P8-01](P8-01-ts-resolution.md) | Diagnose TS2307 for an installed TypeScript dependency | 15, 39, 41 |
| [P8-02](P8-02-node-exports.md) | Resolve a Node package that exists but cannot load | 15, 39, 48 |
| [P8-03](P8-03-npm-explain.md) | Find why two dependency versions are installed | 39, 15, 08 |
| [P8-04](P8-04-npm-artifact.md) | Check what an npm package actually ships | 11, 15, 39 |
| [P8-05](P8-05-path-case.md) | Catch Windows-to-Linux filename case drift | 15, 48, 41 |
| [P8-06](P8-06-stale-output.md) | Prevent stale emitted files from passing a failed build | 15, 41, 11 |
| [P8-07](P8-07-response-inventory.md) | Recover useful files from an incomplete generation | 41, 12, 50, 10 |
| [P8-08](P8-08-repair-diff.md) | Retain measurable repair progress without shipping a broken build | 41, 07, 50 |
| [P8-09](P8-09-parallel-worktrees.md) | Isolate parallel repairs and reconcile their changes | 07, 12, 44, 41 |
| [P8-10](P8-10-bisect-regression.md) | Find the earliest reproducible regression | 07, 10, 41 |
| [P8-11](P8-11-retry-budget.md) | Stop repeated paid repair attempts on mission resume | 03, 04, 41 |
| [P8-12](P8-12-pytest-collection.md) | Detect missing tests before treating a suite as green | 10, 14, 41 |
| [P8-13](P8-13-browser-retries.md) | Report flaky browser tests without hiding the first failure | 10, 41, 49 |
| [P8-14](P8-14-build-parity.md) | Compare two builds before claiming reproducibility | 11, 07, 60 |

## Offline preview

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-08 --check-acceptance knowledge/packs/phase-08/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-08 --check-acceptance knowledge/packs/phase-08/symptoms.json
```

Check the actual tool versions before applying command guidance. Run project checks only through authorized isolated runners. No playbook confers access or publication authority.
