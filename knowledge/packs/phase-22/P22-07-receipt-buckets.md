# P22-07 · Separate accepted and rejected purchase quantities

**Suggested agent IDs** 44, 47, 10

**Deliverable** Receipt quantity reconciliation pattern

## Quick guidance

For a short purchase shipment, record physical receipt, accepted quantity, rejected quantity and undelivered balance separately. Keep rejected items out of available stock. Distinguish a missing unit from a received unit awaiting return or replacement.

## Implementation pattern

| Condition | Rule |
|---|---|
| Precondition | Match order line, item, unit of measure and receipt ID. Confirm required inspection evidence. |
| Physical receipt | Reconcile delivered units to accepted plus rejected units in this two-bucket fixture. |
| Destination | Send accepted units to available stock and rejected units to a separate restricted location. |
| Counterexample | Posting every delivered unit as available overstates usable inventory. |

## Worked example

Order PO-41 requests ten units. Nine arrive, eight pass and one fails. Record eight available, one rejected and one undelivered. If the supplier must replace the reject, track that obligation separately. Two usable units are still needed to reach ten.

## Acceptance check

Trace the receipt to both inventory movements. Confirm the unavailable unit cannot be picked, replaying the receipt adds no stock and completion requires an explicit resolution of the shortage and rejection.

## Reference

[ERPNext • Purchase Receipt](https://docs.frappe.io/erpnext/user/manual/en/purchase-receipt)
