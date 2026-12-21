# Phase 13 · Test strategy and release gates

Use this draft pack to review what a passing test actually demonstrates. The [manifest](manifest.json) contains the 14 ingestion candidates. This guide and the [retrieval fixtures](acceptance.json) support evaluation only.

## Release review rehearsal

1. Establish an approved expected result and a negative control before accepting generated tests. Select boundaries and interactions explicitly.
2. For a synthetic release, simulate full line coverage with one untested branch, a passing matrix with one missing mandatory platform and a waived failure that now passes unexpectedly.
3. Record each required decision against the tested artifact, environment, expected behavior, observed behavior and reviewer. Keep failures, unavailable evidence and approved exclusions distinct. A missing required platform remains unverified.
4. Add the missing platform evidence and correct the tests in a separate candidate. Reassess affected results. A prior approval does not transfer to a different artifact.

Use authorized isolated runners for actual execution. These examples do not authorize production traffic or deployments.

## Index

| ID | Decision | Agent IDs |
|---|---|---|
| [P13-01](P13-01-independent-oracle.md) | Detect a generated test that accepts a wrong production answer | 10, 60, 41 |
| [P13-02](P13-02-boundary-table.md) | Turn adjacent boundary values into explicit test cases | 10, 40, 14 |
| [P13-03](P13-03-interaction-coverage.md) | Reduce a test matrix with pairwise coverage and targeted interactions | 10, 40, 60 |
| [P13-04](P13-04-branch-evidence.md) | Find untested decisions behind high line coverage | 10, 50, 14 |
| [P13-05](P13-05-coverage-scope.md) | Explain a coverage jump when an untested package disappears | 10, 50, 41 |
| [P13-06](P13-06-mutation-survivors.md) | Distinguish a surviving mutant from missing test coverage | 10, 60, 15 |
| [P13-07](P13-07-expected-failures.md) | Separate skipped tests from expected and unexpected outcomes | 10, 41, 14 |
| [P13-08](P13-08-fixture-cleanup.md) | Verify fixture cleanup when setup fails halfway | 10, 40, 14 |
| [P13-09](P13-09-matrix-completeness.md) | Require evidence for every supported CI configuration | 10, 48, 60 |
| [P13-10](P13-10-browser-parity.md) | Check what a WebKit pass proves about Safari on an iPhone | 10, 48, 58 |
| [P13-11](P13-11-native-architecture.md) | Qualify native and emulated CPU targets separately | 09, 48, 49 |
| [P13-12](P13-12-timezone-parity.md) | Test repeated local clock times at daylight saving fallback | 14, 53, 10 |
| [P13-13](P13-13-performance-thresholds.md) | Gate a workload on latency and failures together | 49, 55, 41 |
| [P13-14](P13-14-deployment-review.md) | Prevent deployment approval reuse across different builds | 11, 08, 60 |

## Offline preview

From the repository root with the project Python environment active, run the lexical checks.

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-13 --check-acceptance knowledge/packs/phase-13/acceptance.json
```

Passing these queries only verifies retrieval of the intended documents. It does not demonstrate a passing release.
