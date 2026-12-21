# P22-08 · Reverse a financial posting without erasing history

**Suggested agent IDs** 45, 08, 60

**Deliverable** Linked reversal engineering template

## Quick guidance

Model a posting reversal as a separate, linked corrective event. Verify operator authority, original entry eligibility and prior reversal state before proceeding. Preserve the source entry and prevent a second reversal even when requests arrive concurrently.

## Engineering template

Use a synthetic Business Central general journal fixture in local currency without an additional reporting currency. Confirm eligibility for the deployed product and route unsupported cases to the designated reviewer.

| Required field | Completed example |
|---|---|
| Original entry and source | J-31, general journal, posted once |
| Review owner and authority | Journal supervisor, approved test operator |
| Reason and prior state | Duplicate entry, no previous reversal |
| Corrective reference | R-31 links to J-31 |
| Evidence | Original, opposite movements, approval and retry result |

## Worked example

J-31 records signed movements of +125 and −125 on two synthetic accounts. R-31 records −125 and +125 on the corresponding accounts. Preserve both records and their relationship.

## Acceptance check

Verify each account’s paired change nets to zero. Reject an unauthorized attempt and a second reversal. Simultaneous requests must leave exactly one corrective event and an unchanged original.

## Reference

[Business Central • Reversing entries](https://learn.microsoft.com/en-us/dynamics365/business-central/finance-how-reverse-journal-posting)
