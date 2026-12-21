# P22-11 · Invalidate stale approval after an adjustment changes

**Suggested agent IDs** 01, 05, 10

**Deliverable** Revision-bound authorization and posting evidence

## Quick guidance

Bind approval to the exact adjustment revision, amount and eligible role. Recalculate the approval route after a material edit. Preserve superseded decisions as history and separate the requester from the approver under the selected policy.

## Acceptance criteria library

For this synthetic policy, an independent supervisor may approve absolute adjustments below $100. A manager must approve $100 or more. Enforce the transition against the stored revision when accepting a decision.

| Actor and action | Expected outcome |
|---|---|
| Supervisor approves an unchanged $80 adjustment | Record the approved revision and actor |
| Requester changes valuation before posting | Supersede approval and recompute the route |
| Requester tries to approve the revised amount | Deny even if the requester also has the manager role |

## Worked example

Cedar East recorded 12 units of item A and counted 10. Two missing units at $40 each produce an $80 reduction. Revising the unit valuation to $50 raises the absolute amount to $100. The original approval cannot authorize posting.

## Acceptance check

Replay the old approval and verify stock remains 12. A different authorized manager approves the new revision. Verify one posting to 10 and retain both decisions, policy version and posting reference.

## Reference

[ERPNext • Workflows](https://docs.frappe.io/erpnext/user/manual/en/workflows)
