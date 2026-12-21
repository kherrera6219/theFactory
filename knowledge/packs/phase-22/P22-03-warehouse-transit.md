# P22-03 · Account for goods in transit between warehouses

**Suggested agent IDs** 44, 47, 60

**Deliverable** Interwarehouse transfer and partial receipt ledger

## Quick guidance

Account for goods in transit by separating warehouse dispatch and receipt. Move quantities through an explicit transit location, track the unreceived remainder and bind each receipt to a shipment line. Repeated delivery of a receipt must not create extra stock.

## Implementation pattern

Start from Cedar’s approved target count of 10 units of A at East. Keep the original B17 quantity of 12 read-only. Assume no other stock movements or reservations. The dispatch owner records a transfer to transit. The receiving warehouse records each accepted portion against the same shipment.

## Worked example

| Event | East | Transit | West |
|---|---:|---:|---:|
| Starting balance | 10 | 0 | 0 |
| Dispatch four | 6 | 4 | 0 |
| Receipt R1 accepts three | 6 | 1 | 3 |
| R1 replayed | 6 | 1 | 3 |
| Receipt R2 accepts one | 6 | 0 | 4 |

Crediting West at dispatch and again at receipt would overstate inventory. Keep outstanding goods unavailable for a second dispatch.

## Acceptance check

Confirm each row totals 10. Reject a receipt exceeding the outstanding quantity. Retain both receipt references and the remaining balance before closing the shipment.

## Reference

[ERPNext • Stock Entry](https://docs.frappe.io/erpnext/user/manual/en/stock-entry)
