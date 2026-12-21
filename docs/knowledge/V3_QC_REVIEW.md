# Quality review of the 500-playbook collection

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft inventory verified, automatic use needs further qualification
Audience: Playbook reviewers and Knowledge Lake engineers

## Release decision

Keep the collection available for review. Before broad automatic injection, verify a no-match path in the deployed reader. The offline service returned role matches for a query containing no relevant words. This matters even with a high score on questions that have a known answer.

The [row-level results](V3_QC_RESULTS.csv) identify 30 entries for follow-up. These are review flags, not 30 proven factual errors. Blank flags indicate no exception in this pass. Read role IDs as text to preserve leading zeros. The [catalog](README.md) links every source and guide.

## 1. High priority — empty relevance still returns guides

**Reproduction.** Stage Phases 01–33 in the in-memory service using the [offline procedure](V3_QUALIFICATION.md). Query `zqxjvnonce874631` with general language and top_k 3. Without a role the service returned zero hits. With each two-digit agent ID from 01 through 70 it returned at least one result. All scores were exactly 1.5. Fourteen roles received one hit, five received two and 51 received three. Role 44 received P1-05, P1-07 and P1-08.

**Cause.** In [the pack service](../../services/orchestrator/orchestrator/knowledge_pack_service.py), `_rank_documents` adds a role bonus before checking whether the score is positive. An agent match alone can qualify an otherwise unrelated item. A language bonus also precedes that check. The latter was not isolated in this experiment.

**Correction for the ingestion owner.** Require evidence of a content match before applying role and language boosts. Keep a deliberate browse-by-role operation separate. Retest the nonce with all roles, a known matching query, a different owner and a revoked revision. Verify that an empty result inserts no text into the model prompt. Repeat on the deployed search path because database prefiltering can differ. This review did not measure live token waste.

## 2. Editorial corrections

| Guide | Finding | Recommended acceptance criterion |
|---|---|---|
| P31-09 | The grader accepts 18 good cases and one failure. The remaining 21 are deferred. Calling three cases disagreements silently treats two deferred good cases as negative predictions. | Report one false acceptance out of 15 known failures, two deferred good cases, 14 deferred failures and five ambiguous cases. Define a binary mapping if the three disagreements are retained. The zero-false-accept gate still fails. |
| P19-17 | A one-second sample cannot prove a queue age limit held continuously. A violation can disappear when the job leaves between samples. | Either specify a sampled maximum or track enqueue and dispatch times plus ages of jobs still waiting. Include a job that crosses the limit and dispatches before the next sample. |
| P30-11 | The example fixes arrivals, advertises different throughputs and leaves the completion interval and backlog unspecified. For 120,000 replies the example rates imply 10, 4.29 and 3.75 seconds respectively. | Separate fixed arrival latency testing from saturation throughput trials or publish the arrival schedule, queue drain time, timeout counts and denominator. Treat depth four as an illustrative choice only. |

## 3. Retrieval quality

| Test | First | Top three | Meaning |
|---|---:|---:|---|
| Known questions across 500 guides | 441/500 | 493/500 | Reproduced the earlier offline result |
| Additional [Phase 8 symptom questions](../../knowledge/packs/phase-08/symptoms.json) | 7/14 | 11/14 | P8-04, P8-05 and P8-09 each ranked fourth |
| New probes for roles absent from the standard question set | 4/8 | 6/8 | Small diagnostic sample selected after reviewing topics |

Seven known misses remain. P1-03 ranked 8, P10-05 ranked 5, P12-10 ranked 7, P14-04 ranked 8, P16-06 ranked 5, P17-09 ranked 5 and P32-01 ranked 7. P31-07 is flagged separately for the earlier independent check. See the [prior comparison](V3_QUALIFICATION.md) for alternate hits and question history. Exact target rank does not measure whether another returned guide was also useful.

### Additional probes

| Role | Target | Rank | Question |
|---|---|---:|---|
| 13 | P1-09 | 26 | A patch works but I cannot trace it back to anything the customer asked for. Should I approve it? |
| 18 | P17-12 | 1 | Three workers cost more than one on this build. How do I know whether adding another would save time? |
| 19 | P7-02 | 3 | In C++ who is supposed to release the object behind a raw pointer? |
| 24 | P17-01 | 1 | The UI finished and its tests are ready. Must they wait for the audio team? |
| 25 | P1-09 | 2 | Which acceptance criteria should I check against this code change before signing off? |
| 30 | P1-10 | 1 | How can I split a large implementation so each change can be reviewed independently? |
| 60 | P8-14 | 1 | Both installers run but their bytes differ. Can I call this a reproducible build? |
| 62 | P9-05 | 133 | This archive contains three languages. How can I identify which projects actually ship? |

For role 62 the first results were P8-04, P15-03 and P2-02. Test the intent “which projects actually ship” against archive packaging and build target discovery. For role 13 the first results were P8-02, P14-02 and P17-03. Check requirement traceability versus patch mechanics. Preserve these probes before tuning and request fresh paraphrases for the next evaluation.

## 4. References and applicability

The URL screen attempted 531 distinct Markdown source links including 494 distinct primary URLs. It checked reachability and returned text. It did not certify every technical claim. Requests used the research reader, so an access failure is not evidence that a publisher removed a page.

- Eleven cited links across six playbooks remained unreadable. P4-01, P4-02 and P4-07 have six IBM links. P6-16 has two JavaScript-dependent Material pages. P7-05 has two Kotlin pages with no readable body. P8-14 has one unavailable build-definition page. Verify those exact editions through another reader or an authorized copy. Preserve the existing IBM caveats.
- P20-10's Flask reference succeeded on retry. The Zig documentation landing page resolved to a moving development reference. P7-07 also supplies a pinned release. Two Apple design pages were readable through their publisher-provided Markdown alternatives.
- P24-10 and P24-11 are methodology drafts. The NIST references do not establish that a specific DISA release applies. Verify the approved distribution before use. For P29-05, supplement the archived reference with Apple's [interruption guidance](https://developer.apple.com/documentation/avfaudio/handling-audio-interruptions.md) and a supported-device test.
- P25-19 and P25-20 cite the destination database alone. The source-side examples agree with Microsoft's [DATEDIFF documentation](https://learn.microsoft.com/en-us/sql/t-sql/functions/datediff-transact-sql?view=sql-server-ver17) and Oracle's [Nulls documentation](https://docs.oracle.com/en/database/oracle/oracle-database/26/sqlrf/Nulls.html). Add both source-side references to the corresponding guides and verify the deployed dialect. Test typed offsets and omitted updates explicitly.

## 5. Integrity, overlap and coverage

- All 33 pack previews were valid. All 500 entries had matching files, summaries, deliverables, primary references and acceptance sections. Each expected ID had a unique question and a suggested role. All 500 catalog entries and local links were checked. All 250 V3 source rows matched manifest IDs, roles, publishers and URLs.
- The 1,426 suggested role assignments cover 70 roles. Only 62 roles appear as questioners in the standard set. Fourteen roles have just one tagged guide each — 13, 16, 23, 25, 28, 32, 33, 34, 35, 37, 38, 67, 68 and 69. Check demand and live task failures before expanding those areas. A tag is not evidence of successful use.
- No exact duplicate bodies or acceptance checks were found. An all-pairs screen using inverse-document-frequency weighted word presence found the strongest three overlaps among P10-11, P11-03 and P13-12. All use a repeated Los Angeles wall time. Retain separate decisions for port parity, import ambiguity and scheduler testing. Vary the examples with a missing offset, a nonexistent hour and unavailable zone data respectively. Avoid injecting all three by default.
- Twenty Phase 19 guides omit the visible role line, though their manifests contain the assignments. Forty-five guides embed examples outside a dedicated worked-example heading. Standardize presentation during future edits. Do not infer missing content from a heading alone.
- Independent arithmetic and encoding spot checks passed for the parallel spans and token examples in P3-05, P3-07 and P3-08, decimal rounding in P25-01, CP037 in P25-02, little-endian integer in P25-06, tolerance cases in P25-07 and the Windows-1252 byte count in P25-11. These checks used local calculations, not the original application toolchains.

## Review boundary

Playbook baseline `8344df3d`. Pack service SHA-256 `8A1F339AB677E31483F33A41B741466C8B973F0AE1E67EBAD68F6E937CFE67BF`. Standard queries used the in-memory service with top_k 500 and the role in each fixture. No production reads, changes, paid mission runs or approvals were needed. This review covers the inventory and targeted technical examples. Full subject-matter validation, deployed ranking, provider costs and compliance decisions remain separate work.
