# P22-04 · Exclude expired lots during order allocation

**Suggested agent IDs** 01, 44, 10

**Deliverable** Lot eligibility and rejection matrix

## Quick guidance

Select a batch for allocation by checking tenant, item, warehouse, expiration and available quantity before ranking lots. Compare eligible lots under a declared expiry policy. Record why each rejected batch could not satisfy the order.

## Decision matrix

For this synthetic policy, one lot must cover the entire request. Expiry applies through the printed date in warehouse local time. Choose the earliest expiry among eligible lots. Confirm these rules with the inventory owner before adoption.

## Worked example

Cedar’s approved target balance for A at East is 10, down from 12 in read-only B17. A clerk requests three units on 10 June.

| East lot | Physical units | Expiry | Decision |
|---|---:|---|---|
| L1 | 4 | 9 June | Exclude expired stock |
| L2 | 3 | 11 June | Exclude fully reserved stock |
| L3 | 3 | 15 June | Allocate three |

An earlier-expiring lot at West cannot satisfy this East-only request. Physical quantity alone would make all three East lots appear suitable.

## Acceptance check

Verify L3 is selected and capture rejection reasons for L1 and L2. Reserve one L3 unit elsewhere and rerun. The result must be a shortage under the single-lot rule.

## Reference

[ERPNext • Batch](https://docs.frappe.io/erpnext/user/manual/en/batch)
