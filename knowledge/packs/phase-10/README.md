# Phase 10 · Porting and behavioral equivalence

Use these 14 playbooks after [repository discovery](../phase-09/README.md). The [manifest](manifest.json) lists eligible documents. This guide and the [retrieval questions](acceptance.json) are supporting material.

## Paired comparison rehearsal

Use approved synthetic inputs and read-only source copies. Route any execution through authorized isolated runners. Never run imported artifacts on the host or against live destinations.

1. Freeze a legacy report with a quoted multiline field, a duplicate line and two distinct instants in a repeated local hour. Pin the fixture, runtime, locale and output contract.
2. Run both implementations in separate scratch spaces. Pair by case ID, compare logical CSV records, count duplicates and check both timestamp offsets. Compare files after a rejected input as well.
3. Remove one duplicate in a candidate fixture. The multiset check must fail even when distinct row names match. A missing source run is unverified. An intentional behavior change requires a scoped decision and a new assertion.
4. Record total planned cases, exact matches, approved changes, unexplained differences and unverified cases separately. These categories must add up to the planned count. Report evidence only for the tested inputs.

## Playbooks

| ID | Topic | Agent IDs |
|---|---|---|
| [P10-01](P10-01-golden-baseline.md) | Freeze a trustworthy golden output before porting | 46, 10, 41 |
| [P10-02](P10-02-case-pairs.md) | Pair source and target runs by immutable case ID | 40, 10, 46 |
| [P10-03](P10-03-side-effects.md) | Compare filesystem side effects outside standard output | 41, 46, 10 |
| [P10-04](P10-04-virtual-clock.md) | Compare timeouts at exact virtual clock boundaries | 10, 15, 46 |
| [P10-05](P10-05-random-replay.md) | Replay random choices across language runtimes | 46, 57, 40 |
| [P10-06](P10-06-unicode-parity.md) | Compare visually identical accented names after porting | 53, 46, 10 |
| [P10-07](P10-07-json-parity.md) | Compare JSON payloads without erasing contract differences | 59, 10, 46 |
| [P10-08](P10-08-xml-parity.md) | Compare XML serialization with an explicit canonicalization policy | 59, 46, 10 |
| [P10-09](P10-09-csv-records.md) | Compare logical CSV records across quoting conventions | 47, 46, 40 |
| [P10-10](P10-10-numeric-budget.md) | Choose an error budget for floating-point comparisons | 31, 46, 10 |
| [P10-11](P10-11-dst-fold.md) | Disambiguate a repeated local time when daylight saving ends | 53, 46, 47 |
| [P10-12](P10-12-stable-order.md) | Distinguish unordered rows from missing duplicates | 45, 46, 10 |
| [P10-13](P10-13-state-sequences.md) | Find the first divergent state transition | 40, 10, 46 |
| [P10-14](P10-14-approved-deviation.md) | Separate intended behavior changes from unexplained drift | 46, 01, 60 |

## Offline preview

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-10 --check-acceptance knowledge/packs/phase-10/acceptance.json
```

Retrieval checks do not establish runtime parity.
