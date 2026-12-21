# V2 playbook plan · Production engineering

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Maintainers, operators and AI coding agents

## Scope

V1 supplied [96 foundation documents](PLAYBOOK_BUILD_PLAN.md). The proposed V2 target is 250 total, including V1. Eleven new packs of 14 would add 154. Pack numbers continue from V1 to keep IDs unique. Each independent pack starts at version 1.0.0. V2 denotes the collection roadmap, not a software release or a publication state.

**Current checkpoint** · [Phase 8](../../knowledge/packs/phase-08/README.md) and [Phase 9](../../knowledge/packs/phase-09/README.md) add 28 drafts for 124 total. Next is Phase 10, paired behavior checks for ports. Adjust priority based on measured mission failures and avoid filling a quota with duplicates.

| Phase | Proposed focus | Distinct evidence to produce | Cumulative target |
|---|---|---|---:|
| 08 | Build diagnosis and repair | Blocked dependency, retained patch and unchanged-resume rehearsal | 110 |
| 09 | Legacy repository discovery | ZIP inventory, dialect confidence, build prerequisites and missing asset report | 124 |
| 10 | Porting and behavioral equivalence | Paired source and target fixtures, golden outputs, approved deviations | 138 |
| 11 | Data conversion and cutover | Record-level reconciliation, interrupted migration and rollback rehearsal | 152 |
| 12 | Architecture and integration | Interface version matrix, dependency boundaries, failure isolation | 166 |
| 13 | Test strategy and release gates | Independent oracles, test coverage gaps, environment parity | 180 |
| 14 | Desktop packaging and offline operation | Clean install, upgrade, data retention and recovery matrix | 194 |
| 15 | Secure delivery and privacy | Trust boundaries, permission reviews, data destination controls | 208 |
| 16 | Operations and service recovery | Capacity measurements, incident exercises and restore evidence | 222 |
| 17 | Agent coordination and resource budgets | Scheduling, context selection, cost controls and delegation evidence | 236 |
| 18 | Production readiness and handover | End-to-end qualification, operator training and release decisions | 250 |

## How to expand the collection

1. Start from an observed failure or a missing decision in a planned product workflow. Compare the proposed objective with the [catalog](README.md). Revise an existing entry if it already answers the question.
2. Verify the relevant publisher documentation and identify the applicable version. Separate documented tool behavior from local workflow recommendations. Use synthetic examples only.
3. Assign roles, one stable ID and one library key per decision. Keep the full procedure and a short summary. Include an observable check that can disprove the proposed fix.
4. Add a manifest, guide and realistic retrieval fixtures. Check local links, file inventory, summary fidelity, unique keys and role IDs. Run offline preview and mixed-pack retrieval. Preserve weak matches as regression cases.
5. Keep authoring with Codex and ingestion with Gemini. Store draft content under the existing pack directory. Never treat a draft, successful preview or keyword match as evidence of live publication.

## Phase 8 verification scope

See the [independent wording checks](V2_RETRIEVAL_CHECKS.md) for a separate evaluation and open content gaps.

The [main questions](../../knowledge/packs/phase-08/acceptance.json) use tool-specific terminology. The [symptom questions](../../knowledge/packs/phase-08/symptoms.json) describe the same failures in ordinary language. Both sets informed editing. In a local run using all 110 Markdown bodies under a common language key, 25 of 28 intended documents ranked first and all 28 ranked within three. This checks lexical ranking on familiar questions only.

For independent evaluation, reserve unseen operator reports. Compare V1 and V2 on identical inputs, recording correct routing, repeat repair calls, retained valid edits, accepted outputs, time and spend. Record blocked runs separately. Any improvement claim requires measured results.

Before the collection exceeds 200 documents, retest the baseline fallback search for older records outside the first 200 returned rows. Verify the actual retrieval path used by each agent, including authorization, document version and capacity. The mixed-pack check substitutes an in-memory list and cannot detect a database page limit.
