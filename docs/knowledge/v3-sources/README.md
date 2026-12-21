# V3 research register

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Research and draft review
Audience: Authors, reviewers and ingestion engineers

The [V3 plan](../V3_BUILD_PLAN.md) covers 250 decisions. Each CSV row assigns a stable playbook ID, proposed title, suggested agent IDs, resource format, primary reference, source check and evidence objective. Import agent IDs as text to preserve leading zeros. The [catalog](../README.md) lists only authored documents.

| Phase | Decisions | Source register | Drafts |
|---|---:|---|---|
| 19. Architecture and design patterns | 20 | [phase-19.csv](phase-19.csv) | [Review pack](../../../knowledge/packs/phase-19/README.md) |
| 20. Frameworks, libraries and SDKs | 25 | [phase-20.csv](phase-20.csv) | [Review pack](../../../knowledge/packs/phase-20/README.md) |
| 21. Database engineering | 20 | [phase-21.csv](phase-21.csv) | [Review pack](../../../knowledge/packs/phase-21/README.md) |
| 22. Enterprise applications | 20 | [phase-22.csv](phase-22.csv) | [Review pack](../../../knowledge/packs/phase-22/README.md) |
| 23. Defensive security and cryptography | 20 | [phase-23.csv](phase-23.csv) | [Review pack](../../../knowledge/packs/phase-23/README.md) |
| 24. Government and regulated systems | 20 | [phase-24.csv](phase-24.csv) | [Review pack](../../../knowledge/packs/phase-24/README.md) |
| 25. Legacy modernization | 20 | [phase-25.csv](phase-25.csv) | [Review pack](../../../knowledge/packs/phase-25/README.md) |
| 26. Infrastructure and networking | 15 | [phase-26.csv](phase-26.csv) | [Review pack](../../../knowledge/packs/phase-26/README.md) |
| 27. UI/UX and graphics | 15 | [phase-27.csv](phase-27.csv) | [Review pack](../../../knowledge/packs/phase-27/README.md) |
| 28. Game development | 20 | [phase-28.csv](phase-28.csv) | [Review pack](../../../knowledge/packs/phase-28/README.md) |
| 29. Mobile apps | 10 | [phase-29.csv](phase-29.csv) | [Review pack](../../../knowledge/packs/phase-29/README.md) |
| 30. Performance and scalability | 15 | [phase-30.csv](phase-30.csv) | [Review pack](../../../knowledge/packs/phase-30/README.md) |
| 31. Agent orchestration | 10 | [phase-31.csv](phase-31.csv) | [Review pack](../../../knowledge/packs/phase-31/README.md) |
| 32. Product and business analysis | 10 | [phase-32.csv](phase-32.csv) | [Review pack](../../../knowledge/packs/phase-32/README.md) |
| 33. Engineering documentation | 10 | [phase-33.csv](phase-33.csv) | [Review pack](../../../knowledge/packs/phase-33/README.md) |

## How to use the research

- All 250 titles and URLs are distinct within V3. Two overlapping proposals were replaced with VBA fixed-point migration and Redis pipeline measurement. Check each proposed decision against previously drafted examples before authoring.
- Researchers opened all 250 listed references. P24-10 and P24-11 use NIST checklist and SCAP methods because the original DISA pages returned no readable content. See the [Phase 24 caveat](../../../knowledge/packs/phase-24/README.md). Verify the exact DISA release before operational use.
- An opened reference establishes access. Reviewers still need to check the applicable edition, scope, reuse terms and each claim. Write original guidance and synthetic fixtures. Keep quotations, copied manuals and private mission data out of the source register.
- Codex owns content. Gemini owns ingestion. Only the manifest selects Markdown for preview. Keep CSVs, test questions and planning documents outside the indexed material.

## Phase 33 offline checkpoint

All 250 V3 decisions have drafts. See the [500-document qualification report](../V3_QUALIFICATION.md) for final results and open review items. The following checkpoints are historical.

## Phase 22 offline checkpoint on 2026-12-21

All 20 enterprise questions passed the pack preview. Across 335 documents the in-memory pack service ranked 18 of the new targets first and all 20 within the top three. Overall, 305 of 335 ranked first and 331 ranked within the top three. These are known authoring questions. The walkthrough still needs an independent implementation trial.

The same four older questions remain outside the top three. P1-03 stayed eighth and P12-10 stayed fourth. P14-04 and P16-06 fell from fourth to fifth. The CRM duplicate review (P22-13) now outranks the alert grouping guide for the duplicate paging question. Check domain and operator intent before changing the ranking. Keep the original questions for comparison.

Repeat the procedure below through Phase 22 with 335 results per query. The isolated snapshot included 335 entries and the unrelated owner saw zero. The pack service found the title probes at 1, 200, 201 and 335 first. The simulated legacy page again omitted the latter two. No live stores were used.

## Phase 21 offline checkpoint on 2026-12-21

The three architecture pilot questions each ranked first in a three-document preview. The common example uses a nightly read-only inventory export. Compare the PM freshness requirement, the CEO deployment decision and the architect's publication boundary against the same rejected batch. This was a desk review and retrieval test. Agent execution still needs a mission trial.

All 21 manifests passed preview with 315 unique document IDs and library keys. The 65 new questions passed within their respective packs. In the mixed collection, P19-06 initially ranked fourth among 295 records and P21-02 ranked ninth among 315. The former gained a more specific title and the latter a clearer summary and example. Keep these questions in the tuning set.

| In-memory scope | Questions | First | Top three |
|---|---:|---:|---:|
| Original questions after expansion | 250 | 225 | 246 |
| Phase 19 | 20 | 20 | 20 |
| Phase 20 | 25 | 25 | 25 |
| Phase 21 | 20 | 19 | 20 |
| Total | 315 | 289 | 311 |

Repeat the [V2 in-memory procedure](../V2_QUALIFICATION.md) through Phase 21 with 315 results per query. Use one original question per ID, the same role and the same order. The in-memory store used synthetic review identities. The scoped snapshot held 315 entries and an unrelated owner saw zero. Title probes at positions 1, 200, 201 and 315 ranked first. The legacy keyword path with a simulated 200-record page could see only the first two probes.

**Before release**, investigate the following older targets against the V2 baseline of 249/250 in the top three. Preserve the original questions. Have independent operators supply unseen paraphrases and review whether differently ranked results answer the same decision.

| Target | New rank | Review question |
|---|---:|---|
| P1-03 | 8 | Does the cost answer count blocked attempts? Previously seventh. |
| P12-10 | 4 | Does the result isolate interactive traffic from export connection demand? |
| P14-04 | 4 | Does the answer locate preferences after a desktop app rename? |
| P16-06 | 4 | Can the operator group duplicate alerts without hiding unrelated incidents? |

No live publication, vector search, provider calls for retrieval, or matched mission benchmarks were performed. Review the four misses before claiming a quality improvement.
