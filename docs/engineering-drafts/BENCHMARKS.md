# How to evaluate a theFactory release

Document version: 2026.12.20
Last updated: 2026-12-20
Status: Draft
Audience: Technical evaluators, operators and QA reviewers

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) · Reviewed snapshot `24ea79b0`

## Latest observed scorecard

The [report generated at 06:46:48 UTC on 21 December](../evidence/brownfield_benchmark_2026-12-21.json) corresponds to 20 December at 10:46 PM Pacific. At that timestamp the live scorer credited **4 of 7 tasks**. C, C#, JavaScript and Python recorded COMPLETE, PASS and PRESERVED. JavaScript had been blocked on 18 December.

Java, PHP and the Python-to-Go port showed VERIFIED with blank runtime QC status, verification scope and preservation verdict. They received no credit. These fields alone cannot distinguish unfinished checks, a reporting delay or an execution problem. Do not infer a cause or a regression from the total.

The report does not record the tested source revision, elapsed time or total spend. Treat it as a timestamped observation. If a same-day rerun replaces the file, check the generation time before comparing results.

## What the earlier runs establish

The [18 December scorecard](../evidence/brownfield_benchmark_2026-12-18.json) records **six passes across seven live tasks** on existing projects. The Python-to-Go port passed its recorded checks. The JavaScript change was blocked after its tests failed and the preservation verdict was `REGRESSED`. Keeping that case in the denominator is essential.

| Dated report | Effective mode | Recorded passes | What to inspect |
|---|---|---:|---|
| [14 December](../evidence/brownfield_benchmark_2026-12-14.json) | Live | 0/7 | Three fallback outcomes |
| [17 December](../evidence/brownfield_benchmark_2026-12-17.json) | Live | 3/7 | Compare each task with the later run |
| [18 December](../evidence/brownfield_benchmark_2026-12-18.json) | Live | 6/7 | Six preserved, one regressed |

These are historical scorecards. They do not identify the current benchmark candidate or demonstrate a controlled change in performance. The [November offline report](../evidence/brownfield_benchmark_2026-11-16.json) belongs in a separate corpus check. A fixture can be valid even when no model executes a mission.

## Reconcile the score with delivery

The [scorer](../../scripts/run_brownfield_benchmark.py) evaluates `compute_honest_pass`. It requires a valid fixture and passing runtime QC, rejects disallowed sources and statuses, and checks flags for degradation, skipped work, fallback and missing provenance. It rejects syntax-only scope and explicit preservation failures. It accepts `PASS`, `VERIFIED` or `COMPLETE` when its other conditions hold.

For a customer-facing evaluation, report **delivery** separately. A mission can remain at VERIFIED awaiting another gate. Check the final state, outstanding blockers, exported files and the revision covered by the tests. If preservation evidence is absent, report it as unknown. A benchmark pass alone does not show that the operator received a usable export.

| Question | Evidence to retain |
|---|---|
| Did the harness run? | Requested and effective mode, fixture identifier and corpus validity |
| Did the work pass its checks? | Runtime verdict, executed test scope, preservation verdict and fallback flags |
| Could the user take delivery? | Final state, release gate, export inventory and artifact digest |
| Did the replacement preserve behavior? | Matched original and target inputs, outputs, exit codes and approved differences |

## Keep the three Sovereigns records separate

1. The [v2.1.0 baseline](../evidence/sovereigns_benchmark_baseline.md) documents mission `dda61970`. It took 3 h 20 min 17 s, recorded 47 model calls and estimated $2.9271 in spend. Runtime QC blocked delivery. This is time to a block.
2. The [61de505c fixture](../../tests/fixtures/sovereigns_61de505c/README.md) captures a different mission for regression testing. Running a fixture test does not rerun generation.
3. A fresh end-to-end repeat requires its own revision, [input specification](../benchmarks/sovereigns_of_the_arcane_prompt.txt), environment, mission ID and result. The brownfield suite above does not measure this game workload.

## Record the next evaluation

Before starting a comparison, agree on the same tasks, operator decisions, dependency availability, model routing, concurrency limit and cap. Record differences before interpreting a speedup. Preserve a dated report for each run. Keep the harness's generated files under the benchmark owner's control.

| Field | Reviewer entry |
|---|---|
| Identity | Date and timezone, commit, installed version, task and input digest |
| Environment | OS, runner images, available dependencies, provider and effective model per role |
| Timing | Approval, first execution, blocked intervals, retries, export and acceptance timestamps |
| Cost | Spend for every attempt including failed work, cached usage, estimated or billed basis |
| Outcome | Scorer verdict, final state, export result, independent checks, outstanding blocker |

For the proposed 30-minute goal, start the clock at SOW acceptance and stop when the checked export is available. Report planning time and operator wait separately. Keep retries on the same clock. Report blocked tasks as unsuccessful attempts with elapsed time to block. Divide total spend across all attempts by accepted deliveries for cost per accepted delivery. If there are none, report the total spend and leave the ratio undefined.

The proposed sustained threshold is 19 accepted deliveries within 30 minutes out of 20 comparable attempts, with zero false passes. This is an evaluation target. No qualification result is claimed.
