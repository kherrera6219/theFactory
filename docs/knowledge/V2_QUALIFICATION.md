# V2 offline qualification · 250 playbooks

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Offline evidence only
Audience: Knowledge curators, Gemini and retrieval engineers

## Decision

All 18 draft packs pass local preview. The nine packs added in this round contribute 126 unique documents with 126 passing pack-local search questions. The catalog contains 250 unique IDs and 250 unique library keys. Proceed to editorial review. Live approval, publication and vector retrieval remain unverified.

## Mixed collection

The in-memory pack service returned the intended document first on **228 of 250** known questions and within the first three on **249 of 250**. The one expected document outside the top three was P1-03, ranked seventh for “Calculate spend per accepted output including blocked attempts”. P17-13 and P8-11 led the results. P17-13 also covers spending per accepted outcome. Review whether both guides should count as relevant before changing the original target.

| Phase | Cases | First | Top three |
|---|---:|---:|---:|
| 1 | 12 | 9 | 11 |
| 2 | 12 | 11 | 12 |
| 3 | 8 | 8 | 8 |
| 4 | 17 | 17 | 17 |
| 5 | 15 | 14 | 15 |
| 6 | 19 | 19 | 19 |
| 7 | 13 | 13 | 13 |
| 8 | 14 | 14 | 14 |
| 9 | 14 | 14 | 14 |
| 10 | 14 | 9 | 14 |
| 11 | 14 | 12 | 14 |
| 12 | 14 | 13 | 14 |
| 13 | 14 | 13 | 14 |
| 14 | 14 | 12 | 14 |
| 15 | 14 | 13 | 14 |
| 16 | 14 | 13 | 14 |
| 17 | 14 | 10 | 14 |
| 18 | 14 | 14 | 14 |

These questions were used during editing. They demonstrate routing consistency on familiar questions. They do not measure generalization to real customer requests. See the earlier [independent wording results](V2_RETRIEVAL_CHECKS.md) for the distinction.

## Method

1. Start a fresh Python process with the orchestrator package available. Create KnowledgePackService with InMemoryKnowledgePackStore. Do not supply production storage or provider credentials.
2. Stage phase-01 through phase-18 in order. Before each simulated approval, assert that the default query still sees only previously activated documents. Use synthetic reviewer identities and the candidate digest to simulate approval and publication in process memory only.
3. Count the eligible documents in the default scope, a new mission snapshot and an unrelated owner. Observed counts were 250, 250 and zero. This limited check is not a full access-control assessment.
4. Query the default scope with the first acceptance question per playbook using its fixture agent. Use the top-level Phase 1 fixture, the Phase 2 and 3 README question tables, and each remaining pack’s acceptance.json. Exclude the extra Phase 8 symptom set to avoid counting one topic twice. Record the one-based position of the intended document.
5. Discard the in-memory service. No real draft status, persistent approval, database or deployed application state changes.

## Legacy fallback boundary check

This is a separate simulated adapter test. The older keyword helper requests up to 200 recent rows from the legacy store before scoring them. Supply the same 250 Markdown bodies in manifest order to a mock that honors the requested limit. Use the document ID as the lookup term and check whether the record is even reachable. Separately use a full title query with the new in-memory pack service. The two probes test reachability, not comparative ranking quality.

| Fixture position | Document | Legacy fallback includes record | In-memory pack title rank |
|---|---|---|---:|
| 1 | P1-01 | Yes | 1 |
| 200 | P15-06 | Yes | 1 |
| 201 | P15-07 | No | 1 |
| 250 | P18-14 | No | 1 |

**Gemini follow-up.** Trace each deployed caller to determine whether the [legacy query](../../services/orchestrator/orchestrator/knowledge_lake.py) or [pack service](../../services/orchestrator/orchestrator/knowledge_pack_service.py) supplies the result. The fixture order does not predict which live records the database returns. If the legacy path is required, evaluate scope and language filtering plus ranking before limiting the result page. Retest with multiple scopes, an older authorized document and a revoked revision. Verify the actual prompt received the intended evidence.
