# P22-15 · Keep lead qualification linked to existing accounts

**Suggested agent IDs** 01, 59, 10

**Deliverable** Lead qualification relationship and retry ledger

## Quick guidance

Map Dynamics 365 lead qualification to the configured account, contact and opportunity creation choices. Reuse confirmed relationships when appropriate. Under a one-opportunity policy, reconcile prior qualification results before retrying a submission.

## Acceptance criteria library

Use a synthetic sales environment configured for one opportunity per qualification. Record which objects the system creates automatically and which the seller selects. Keep any intentionally supported multiple-opportunity workflow separate.

| Seller action | Expected result |
|---|---|
| Qualify a verified lead with existing relationships | Reuse the selected account and contact |
| Retry after an uncertain response | Reconcile lead status and existing opportunity before creating another |
| Disqualify an unsuitable lead | Record the reason without creating a sales opportunity |

## Worked example

A buyer at Cedar East requests a quote. The seller verifies the existing contact and account before qualification. The client times out after the opportunity is created. An independent lookup finds the original opportunity and returns its reference.

## Acceptance check

Compare relationship IDs and opportunity counts before and after the retry. Require one linked opportunity, no duplicate contact and no opportunity for the disqualified fixture. Escalate ambiguous matches for review.

## Reference

[Dynamics 365 Sales • Lead qualification](https://learn.microsoft.com/en-us/dynamics365/sales/qualify-lead-convert-opportunity-sales)
