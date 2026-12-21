# P22-02 · Prevent double allocation of reserved stock

**Suggested agent IDs** 44, 45, 10

**Deliverable** Concurrent reservation and cancellation fixture

## Two orders competing for the last unit and a repeated cancellation

Prevent double allocation by checking availability and recording a reservation in one atomic operation per tenant, warehouse and item. Release only the outstanding quantity owned by the canceled reservation. Keep physical stock and reserved stock distinct.

## Acceptance criteria library

Use a synthetic target ledger for Cedar, East, item A. Read-only B17 reports 12 units. The approved count adjustment brings the target to 10. Nine units already belong to active reservations. No shipment occurs in these cases.

## Worked example

- **Last unit.** Two order clerks submit separate one-unit requests simultaneously. Allow only one active reservation for the remaining unit. Show the other clerk a shortage.
- **Release.** The winning clerk cancels the reservation. Restore one unit of availability. Deliver the cancellation again and verify no further increase.
- **Wrong owner.** A different tenant submits the same reservation reference. Deny the request without disclosing the other tenant’s balance.

## Acceptance check

Capture order references, reservation transitions and balances after each action. Available quantity follows 1, 0, 1, 1 through the race and repeated cancellation. Physical quantity stays at 10. A negative balance or two winners fails the check.

## Reference

[ERPNext • Stock Reservation](https://docs.frappe.io/erpnext/user/manual/en/stock-reservation)
