# P22-01 · Route an inventory count discrepancy for approval

**Suggested agent IDs** 01, 44, 10

**Deliverable** Count discrepancy and approval worksheet

## Quick guidance

Reconcile a physical count against a dated read-only inventory snapshot. Record the quantity and valuation differences as a proposal. Require a confirmed recount, an unchanged target baseline and an independent approval before the new ledger posts a correction.

## Engineering template

| Field | Synthetic entry |
|---|---|
| Owner and scope | Inventory controller for tenant Cedar, East warehouse, item A |
| Source and cutoff | Read-only B17, 18:00 UTC on the count date |
| Unit and valuation | Each, USD 5 per unit, unchanged rate |
| Quantity | Baseline 12, physical count 10, proposed difference −2 |
| Value | USD 60 before, USD 50 after, proposed difference −10 |
| Decision | Pending independent approval of revision 1 |

## Worked example

A second observer reports 11. Hold the proposal and compare movements against the cutoff. A supervised recount confirms 10. Attach the count evidence and require the approver to review the current revision. If the target balance changed meanwhile, reopen reconciliation.

## Acceptance check

Rejecting the proposal leaves the target at 12. Approving it once posts a two-unit reduction to Cedar’s new ledger. Replaying the approval leaves 10. Preserve B17 and link the single posting to the approval receipt.

## Reference

[ERPNext • Stock Reconciliation](https://docs.frappe.io/erpnext/user/manual/en/stock-reconciliation)
