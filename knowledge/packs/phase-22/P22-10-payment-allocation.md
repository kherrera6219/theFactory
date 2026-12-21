# P22-10 · Allocate partial payments across outstanding invoices

**Suggested agent IDs** 45, 47, 60

**Deliverable** Partial-payment allocation matrix

## Quick guidance

Match an existing payment to eligible invoices for the same party, account, company and currency. Choose explicit references or an approved allocation order. Keep unused credit visible and reconcile invoice balances separately from bank import identity.

## Decision matrix

| Choice | Use when | Tradeoff |
|---|---|---|
| Explicit references | Remittance identifies invoices and amounts | Preserves instructions but needs reliable references |
| Approved oldest-first rule | No instructions and ordering is authorized | Repeatable with a tie rule but may conflict with disputed invoices |
| Hold unapplied | Identity or instructions remain ambiguous | Avoids guessing but requires review |

## Worked example

Invoices A and B have outstanding balances of 60 and 50 units. Payment P-7 supplies 80. Instructions allocate 40 to A and 30 to B. Both balances become 20, and 10 remains unapplied. Oldest-first would instead allocate 60 and 20 if A were first. Use the explicit instructions in this fixture.

## Acceptance check

Verify 70 allocated plus 10 unapplied equals 80. Reject over-allocation. Reimporting the same bank event must leave one payment, unchanged balances and no additional allocation.

## Reference

[ERPNext • Payment Reconciliation](https://docs.frappe.io/erpnext/user/manual/en/payment-reconciliation)
