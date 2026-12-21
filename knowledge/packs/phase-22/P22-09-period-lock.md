# P22-09 · Enforce an accounting period close by document class

**Suggested agent IDs** 01, 08, 10

**Deliverable** Closed-period boundary and authority cases

## Quick guidance

For an ERPNext Accounting Period, verify the company, submitted lock, inclusive posting dates and selected document classes. Exercise backdated operations after the period ends. Govern reopening as a separate authorized configuration change.

## Acceptance criteria library

Use company A after June 30. Its submitted April–June period marks Sales Invoice closed. The designated period administrator owns approved reopening requests.

| Actor | Setup and action | Expected evidence |
|---|---|---|
| Clerk | Submit a June 30 Sales Invoice | Reject and retain unchanged balance |
| Clerk | Submit a July 1 Sales Invoice | This period lock allows further checks |
| Reviewer | Try an unlisted document class in June | Verify independent permissions and other controls |
| Clerk | Attempt to reopen the period | Deny and preserve the lock |

## Worked example

On July 3, a clerk imports an invoice with a June 29 posting date. Apply the same restriction as interactive entry. The import timestamp cannot determine the posting period.

## Acceptance check

Compare the closed-period balances and document identities before and after rejected creation, amendment and cancellation. Record the company, document class, posting date and lock revision for each outcome.

## Reference

[ERPNext • Accounting Period](https://docs.frappe.io/erpnext/user/manual/en/accounting-period)
