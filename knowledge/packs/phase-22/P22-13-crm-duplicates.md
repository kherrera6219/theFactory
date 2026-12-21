# P22-13 · Review CRM duplicates without merging unrelated contacts

**Suggested agent IDs** 01, 47, 56

**Deliverable** Duplicate detection triage tree and reviewer record

## Quick guidance

Treat Dataverse duplicate detection as a review signal. Check the active rule, field completeness and independent identity evidence before combining contacts. Preserve separate records when a shared address or missing value cannot establish that two people are the same.

## Troubleshooting tree

1. **Unexpected match.** The CRM administrator checks the published comparison fields, normalization and whether blank fields participate in this detection mode.
2. **Shared identifier.** The data steward compares independent, authorized evidence. A household email alone cannot confirm identity. Stop if evidence conflicts.
3. **Probable duplicate.** An authorized reviewer chooses a survivor and records which consent preferences, activities and relationships need reconciliation. Pause unresolved conflicts before merging.

## Worked example

Two customers share a family inbox but have different verified customer IDs. Keep both. A separately imported copy of the first customer has the same verified source key and matching history. Queue that pair for review. A fourth contact with no email provides no email evidence.

## Acceptance check

Run all three fixtures against the actual detection mode. Capture candidate IDs, matched fields, reviewer decision and resulting relationships. Verify the original contacts remain intact until an authorized merge decision is recorded.

## Reference

[Dataverse • Duplicate detection rules](https://learn.microsoft.com/en-us/power-platform/admin/set-up-duplicate-detection-rules-keep-data-clean)
