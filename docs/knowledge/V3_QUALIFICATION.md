# V3 offline qualification · 500 playbooks

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Authoring complete, publication pending
Audience: Curators, Gemini and retrieval engineers

## Decision

All 33 manifests passed offline preview. The [catalog](README.md) contains 500 distinct IDs and library keys. All 250 V3 questions found the expected document in the first three within their own packs. Mixing all 500 documents exposed seven misses. A separate reviewer supplied eleven unfamiliar questions and ten found the intended document in the first three. The results support editorial review. They do not establish application behavior or cost savings.

| Query group in combined collection | Questions | First | Top three |
|---|---:|---:|---:|
| V1 and V2 | 250 | 215 | 244 |
| V3 | 250 | 226 | 249 |
| All known questions | 500 | 441 | 493 |

The [250-document baseline](V2_QUALIFICATION.md) found 249 of the older targets in the top three. Five additional older questions now miss. Inspect domain overlap before adding more content. A different top result can still be useful. These scores measure exact target ID retrieval.

## First pass and retest

The first combined run placed 487 of 500 known targets in the top three. Keep these as tuning questions. The original query text was retained. Seven guides gained descriptive subheadings, and P31-08 gained a negative control for a dropped constraint.

| Target | Initial rank | Final rank | Review focus |
|---|---:|---:|---|
| P22-02 | 4 | 3 | Last-unit reservation and duplicate cancellation |
| P24-18 | 4 | 1 | Offline patch coverage |
| P24-19 | 4 | 3 | Backup drive retention hold |
| P28-14 | 5 | 3 | Squad identity after loading an older save |
| P28-18 | 4 | 2 | Flanking and encirclement stacking |
| P31-08 | 4 | 1 | Compaction losing a decision |
| P32-01 | 21 | 7 | Who holds decision authority in a dispute |

The six remaining older misses retained their first-pass ranks. The following table lists all seven final misses, including P32-01. Have reviewers compare intent and returned content before changing relevance labels.

| Expected | Rank | Top three |
|---|---:|---|
| P1-03 | 8 | P17-13, P8-11, P17-07 |
| P10-05 | 5 | P28-18, P6-11, P17-08 |
| P12-10 | 7 | P25-18, P17-09, P21-15 |
| P14-04 | 8 | P14-08, P14-12, P29-01 |
| P16-06 | 5 | P22-13, P21-07, P16-05 |
| P17-09 | 5 | P17-10, P31-05, P15-09 |
| P32-01 | 7 | P1-02, P32-08, P24-05 |

## Independent wording check

A separate agent used the planning CSVs to write these questions without reading the selected pack drafts or acceptance fixtures. It authored Phase 23, so Phase 22 substituted for that phase. These are synthetic questions, not field observations. The earlier collection lacks the V3 target IDs. Its first result is included for comparison only. Do not infer a quality gain without reviewing the returned passages. The paused-task question moved from fifth to sixth during the authoring edits. Preserve this failure for future checks.

| Expected | Role | Question | V2 first result | V3 rank |
|---|---|---|---|---:|
| P22-03 | 44 | We shipped 40 units to another warehouse and only 37 arrived. Where should the other three show up? | P1-07 | 2 |
| P24-06 | 08 | The agency runs our app offline but wants optional vendor support. Which parts need a federal cloud review? | P1-09 | 1 |
| P25-07 | 64 | Our Python rewrite of a Fortran solver differs near zero. How do we decide whether the results are close enough? | P2-10 | 1 |
| P26-08 | 48 | One zone is full. Should replacement pods wait or run alongside replicas in the other zones? | P10-02 | 1 |
| P27-06 | 42 | Can we fit more rows on a tablet without staff selecting the wrong orders in bulk? | P10-12 | 2 |
| P28-07 | 57 | The shoreline shows a thin stripe where map chunks meet when I zoom out. How do we fix it without changing movement? | P4-03 | 1 |
| P29-08 | 58 | How can we check that someone using a screen reader or switch can complete checkout on an Android phone? | P18-06 | 1 |
| P30-06 | 14 | The Python profiler puts our main function first. How do we tell which nested call actually burns CPU? | P4-13 | 1 |
| P31-07 | 03 | Two agents paused for approval. What happens if I answer the second one first and click submit twice? | P13-14 | 6 |
| P32-08 | 01 | The customer wants another export format after signing off on scope. What changes if we accept or decline? | P8-02 | 3 |
| P33-06 | 51 | How do we catch a Python quickstart that still reads a response field removed in this release? | P5-13 | 3 |

## Boundary and revocation checks

| Probe | In-memory pack service | Legacy keyword path with simulated storage page |
|---|---|---|
| 1 · P1-01 | First | Present |
| 200 · P15-06 | First | Present |
| 201 · P15-07 | First | Absent |
| 500 · P33-10 | First | Absent |

The default owner saw 500 documents and an unrelated owner saw zero. A pinned test snapshot contained 500 documents. Revoking the Phase 1 revision in memory affected one snapshot. Current and pinned queries then each reported 488 eligible documents and zero Phase 1 results. This test used a disposable store. No live revision was revoked.

## Reproduction

1. Use the repository Python environment and the [catalog preview commands](README.md). Verify each manifest against its listed files, agent IDs, summaries and publisher URLs. Compare the 15 [V3 source registers](v3-sources/README.md) with their manifests.
2. Follow the [V2 test procedure](V2_QUALIFICATION.md) for Phases 01 through 33. Use the local [pack service](../../services/orchestrator/orchestrator/knowledge_pack_service.py) with InMemoryKnowledgePackStore, synthetic operators, expected generation zero and a separate approver. Confirm staged entries remain invisible. Use one question per ID and top_k 500 to capture full ranks. Record first and top-three counts separately.
3. Use title queries for the pack boundary probes. For the [legacy path](../../services/orchestrator/orchestrator/knowledge_lake.py), replace list_knowledge with a test double returning the requested prefix of the ordered inventory. Query by ID with language general. This demonstrates page truncation under the simulated ordering. Live ordering and deployed callers require verification.
4. Query the independent prompts using the listed role IDs against separate 18-pack and 33-pack stores. After ranking, create a snapshot and revoke the first revision in the disposable store only. Check both scopes again.
5. Rerun against the intended release. The local service was under concurrent development during this test. Results describe the working tree at test time.

## Phase detail

| Phase | Questions | First | Top three |
|---|---:|---:|---:|
| 1 | 12 | 9 | 11 |
| 2 | 12 | 11 | 12 |
| 3 | 8 | 8 | 8 |
| 4 | 17 | 14 | 17 |
| 5 | 15 | 12 | 15 |
| 6 | 19 | 18 | 19 |
| 7 | 13 | 13 | 13 |
| 8 | 14 | 14 | 14 |
| 9 | 14 | 13 | 14 |
| 10 | 14 | 9 | 13 |
| 11 | 14 | 10 | 14 |
| 12 | 14 | 12 | 13 |
| 13 | 14 | 13 | 14 |
| 14 | 14 | 11 | 13 |
| 15 | 14 | 12 | 14 |
| 16 | 14 | 13 | 13 |
| 17 | 14 | 10 | 13 |
| 18 | 14 | 13 | 14 |
| 19 | 20 | 19 | 20 |
| 20 | 25 | 25 | 25 |
| 21 | 20 | 19 | 20 |
| 22 | 20 | 18 | 20 |
| 23 | 20 | 20 | 20 |
| 24 | 20 | 18 | 20 |
| 25 | 20 | 20 | 20 |
| 26 | 15 | 12 | 15 |
| 27 | 15 | 15 | 15 |
| 28 | 20 | 14 | 20 |
| 29 | 10 | 10 | 10 |
| 30 | 15 | 13 | 15 |
| 31 | 10 | 7 | 10 |
| 32 | 10 | 6 | 9 |
| 33 | 10 | 10 | 10 |

## Release work still open

- Independently review the [Phase 24](../../knowledge/packs/phase-24/README.md) applicability decisions and the actual DISA distribution. The original two DISA pages were unavailable. NIST references support the methods only. Check the archived audio reference in Phase 29 against the target SDK and device.
- Verify the deployed reader, authorized scope, actual prompt contents and revocation through the live stores. Keep preview results separate from production receipts.
- Compare matched V2 and V3 missions only after authorized staging. Use the same source snapshot, acceptance tests, model configuration, cache conditions and budget. Record correctness, elapsed time, repair calls and billed spend for each. No provider-funded missions, publication, vector indexing or production changes were performed in this round.
