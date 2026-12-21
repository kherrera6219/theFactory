# P22-05 · Trace serialized assets through returns

**Suggested agent IDs** 47, 59, 60

**Deliverable** Serialized custody and return worksheet

## Quick guidance

Trace each serialized asset through custody, shipment and return using its item, tenant and transaction references. Require a matching outstanding sale before accepting a return. Reject duplicate receipts even when they arrive under different request identifiers.

## Engineering template

| Field | Synthetic return record |
|---|---|
| Owner | Cedar returns supervisor |
| Inventory identity | East, item A, serial A-004 |
| Original issue | Sale S7 to customer C3 |
| Requested transition | Customer custody to East inspection hold |
| Evidence | Original delivery line, serial scan and receipt R8 |
| Review trigger | Missing sale, customer mismatch or prior return |

## Worked example

Read-only B17 records 12 units. A separate approved count establishes 10 in the target. The example adds a verified serial register because aggregate counts cannot prove individual identity. Shipping A-004 reduces on-hand stock to nine. Receiving it into inspection restores ten on hand, including one held unit.

## Acceptance check

Replay R8, then submit a new receipt for the same already returned serial. Neither action increases stock. Verify the custody history shows one issue and one return. Only an authorized inspection release may restore the unit to saleable inventory.

## Reference

[ERPNext • Serial Number](https://docs.frappe.io/erpnext/user/manual/en/serial-no)
