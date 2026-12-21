# Knowledge Lake playbook build plan

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Gemini, AGENT-06-IS, authors and reviewers

## Start here

Use the [96-source checklist](theFactory-Knowledge-Phases.csv) to choose work. Each row gives the planned phase, order, source, suggested agents, content objective, URL and review trigger. The [catalog](README.md) links to the authored documents. The [ingestion design](../../knowledge/INGESTION_DESIGN.md) covers the separate publication system.

**Ownership.** Codex authors playbooks, manifests, retrieval fixtures and the catalog. Gemini builds the ingestion and retrieval system using those packs. The overlapping untracked drafts were removed at the operator’s request. Phase 5 follows the original checklist. Language coverage remains in Phase 7.

## Original priority sequence

| Phase | Planned topics | Count | Completion evidence |
|---|---|---:|---|
| 1 | Discovery, stories, architecture, acceptance and review | 12 | A worked SOW with traceable checks |
| 2 | Dependency preflight, implementation, runtime QC and recovery | 12 | A blocked build routed to the correct owner |
| 3 | Knowledge retrieval, provenance, model caching and cost | 8 | Search examples and provider usage reconciliation |
| 4 | Legacy discovery, modernization and data parity | 17 | Baseline comparison, rejected records and restart examples |
| 5 | Enterprise engineering, privacy, identity, APIs, supply chain, reliability and documentation | 15 | A release evidence checklist linking requirements, owners and tests |
| 6 | Product design, UI, accessibility, graphics, game systems and audio | 19 | A user journey with visual, interaction and accessibility checks |
| 7 | Additional specialist languages | 13 | Version-specific boundary cases and expected results per language |

The first five packs contain 64 draft entries matching the first 64 checklist rows. Next are 19 product design and entertainment entries, followed by 13 language entries. Confirm the three IBM references in Phase 4 against the relevant full manuals before approval.

## Authoring and review

1. Verify the publisher reference and applicable version. Preserve source links and record inaccessible or partially checked references. Write original guidance. Keep project data and private lessons out of shared examples.
2. Follow the [Phase 4 manifest](../../knowledge/packs/phase-04/manifest.json) and [example playbook](../../knowledge/packs/phase-04/P4-03-postgres-types.md). Assign a unique ID and library key, relevant agent IDs, a concise summary, concrete instructions, a synthetic example, deliverable and observable acceptance check. Keep the complete Markdown locally.
3. Include a pack README and one realistic retrieval question per document using the [Phase 4 fixture format](../../knowledge/packs/phase-04/acceptance.json). Exclude supporting files from the ingestion manifest. Set the pack to draft_for_review.
4. Run the offline preview from the repository root. Substitute the pack being reviewed. Verify the eligible file count, unique IDs, local links, source and summary consistency, and top-three retrieval. Repeat against the combined corpus when possible. Record misses separately from live application results.

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-04 --check-acceptance knowledge/packs/phase-04/acceptance.json
```

5. Update the catalog and handoff with coverage, unresolved sources and validation results. Keep the original checklist stable for comparison. Record the actual mapping when a physical pack differs from a planned phase.
6. Track authoring, review, approval and live retrieval separately. Require a publication receipt and an authorized read-back before describing a playbook as live. Revisit sources at the listed review trigger and retain prior revisions.
