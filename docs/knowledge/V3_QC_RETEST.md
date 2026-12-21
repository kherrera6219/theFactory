# Playbook corrections and fallback checks

Document version: 2026.12.21
Last updated: 2026-12-21
Status: 30 drafts revised, runtime fixes tested locally, deployment pending
Audience: Editors, Gemini and ingestion reviewers

## What changed

The [original QC report](V3_QC_REVIEW.md) and [original results](V3_QC_RESULTS.csv) remain the baseline. Filter the [retest sheet](V3_QC_RETEST.csv) by original_flag to see all 30 changes. The 20 affected packs are version 1.0.1. No publication, model calls or live database writes were part of this retest.

- Thirteen guides now explain the operator's symptom and how to distinguish it from adjacent problems. P1-03 separates the acceptance-rate denominator from cost per accepted output. P17-09 explicitly permits dropping optional guidance before trimming required scope.
- Six guides now cite accessible primary material in place of the unavailable links. The IBM references give background and examples. Confirm installed versions and local operating rules before applying them. P25-19 and P25-20 now cite both database vendors. P29-05 uses current Apple documentation and retains a physical-device test.
- P10-11 tests a repeated Los Angeles hour. P11-03 quarantines a nonexistent New York time. P13-12 tests a London scheduler at the second occurrence. Python zoneinfo confirmed the UTC pairs 08:30 and 09:30, no valid instant, and 00:30 and 01:30 respectively on the fixture dates.
- P19-17 measures queue age at dispatch and at the end of the trial. P30-11 separates fixed-rate latency from throughput under backlog. P31-09 counts abstention separately from rejection. Arithmetic checks confirmed the capacity intervals and the 21 deferrals.
- P24-10 and P24-11 distinguish missing official releases from a failed control. Both original DISA pages still returned unreadable shells. Continue the inventory and synthetic exercises, but **leave release-specific verification pending** until the authorized distribution is available.

## In-memory retrieval

| Query set | Before in top three | After in top three |
|---|---:|---:|
| Standard, [all 33 packs](README.md) | 493/500 | 500/500 |
| [Phase 8 symptoms](../../knowledge/packs/phase-08/symptoms.json) | 11/14 | 14/14 |
| [Additional role questions](V3_QC_REVIEW.md) | 6/8 | 8/8 |
| [Earlier independent wording](V3_QUALIFICATION.md) | 10/11 | 11/11 |

The first result matched 444 of 500 standard targets, up from 441. The same questions and expected IDs were retained. This is tuning and regression evidence. These examples have now been seen during editing. Collect new operator questions before estimating field performance.

Use the V3 qualification procedure with the in-memory pack service. Replay the original questions, agent IDs and expected IDs with top_k 500. Include the three supplemental sets above. The retest memoized tokenization in the test process only. The original combined attempt after editing missed P1-03, and two role probes remained below third. During summary refinement P32-08 temporarily fell to fourth for the export change question. Keep that probe to catch future collisions with P1-09.

## Optional lookup fixes and local verification

The [regression tests](../../services/orchestrator/tests/test_optional_knowledge_fallback.py) cover the previously observed failures below. The PM still calls its model with the original request after a timeout or null response. Planning skips malformed results and preserves usable siblings. A summary alone is labeled as a summary. Missing optional knowledge does not itself authorize a network request.

Explicit offline mode overrides the legacy web flag and disables Gemini search grounding. Invalid nonempty modes also disable these two paths. Blank mode preserves the legacy defaults. See [configuration](../engineering-drafts/CONFIGURATION.md) for the distinction between research and model API access.

In-memory search returned no matches for the original unrelated query across all 70 roles. The 500 standard questions retained their target within the first three results. Preview and runtime lexical ranking both require text relevance before applying metadata bonuses. Verify the deployed database and vector paths separately after rollout.

## Historical observations before the runtime fixes

**Expected behavior.** Continue from the approved scope, local project files and model knowledge when optional guidance is unavailable or irrelevant. Record the reason once. Treat uncertain facts as assumptions. When current facts are necessary and the operator permits retrieval, use the existing research policy and approved public sources. Keep private project text, credentials and records out of external queries. If a source cannot be verified, continue independent tasks and leave only the dependent assertion or approval open. Preserve required QC, access restrictions and source evidence gates.

**Observed behavior.** These are isolated tests of local functions with synthetic inputs and mocks. They do not establish end-to-end mission behavior.

| Test | Observation | Required follow-up |
|---|---|---|
| [Planning context](../../services/orchestrator/orchestrator/knowledge_pack_planning.py) with a timeout or an empty results array | Empty prompt block and zero tokens | Preserve this behavior |
| Same function with a null service response | AttributeError while reading results | Validate response shape and skip malformed optional results before formatting |
| [Support and language context](../../services/orchestrator/orchestrator/knowledge_lake.py) with storage errors | Empty string and None respectively | Exercise representative agent calls with these values |
| [Standards research](../../services/orchestrator/orchestrator/standards_research.py) with explicit offline mode and legacy web flag false | No fetch attempted | Preserve |
| Explicit offline mode with legacy web flag true | Mock fetch called once | Make explicit offline authoritative. Retain the legacy default only when mode is absent. Test all setting combinations |
| Restricted mode with an empty mock fetch | Internal catalog fallback | Verify actual allowed domains and source attribution independently |
| [Role-only matches](V3_QC_REVIEW.md) | Previously all 70 roles received irrelevant results on an unmatched query | Require evidence of relevance before applying ranking bonuses. An empty result is valid |

For reproduction, pass a test service to assemble_planning_knowledge_context with query returning an empty results list, raising TimeoutError or returning None. Replace the support documentation lookup and bootstrap listing with exceptions. Patch the optional fetch helper in generate_standards_dossier with an asynchronous mock returning an empty list and disable model calls. Count fetch attempts for each mode. Never use an automatic web request as a substitute for inaccessible private material.

The model can proceed without a playbook. A live web lookup is a separate capability and was not automatically triggered by the planning miss. Runtime changes, release-specific checks, live ingestion and matched mission trials remain separate from these content changes.
