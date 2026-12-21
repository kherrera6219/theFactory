# P22-14 · Prevent external CRM sync from creating duplicate records

**Suggested agent IDs** 59, 45, 10

**Deliverable** Scoped alternate-key replay and isolation report

## Quick guidance

Use a scoped Dataverse alternate key for repeatable CRM upserts. Derive the authorized tenant from trusted context and combine it with source system and stable external ID. Reconcile target record identity separately from any downstream side effects.

## Implementation pattern

Use this pattern for standard Dataverse tables when a source delivers the same record repeatedly. Confirm the composite alternate key is active and all identifying components are present. Check tenant access independently of the key.

Address the upsert using the key and send mutable attributes in the body. Capture the resulting target identity. Do not use an external ID alone when different tenants can issue the same number.

## Worked example

Tenant Cedar sends ERP customer 417 twice after a network interruption. Both requests resolve to one Cedar contact. A separately authorized Birch import also sends ERP customer 417. Its contact must receive a different target identity.

## Acceptance check

Replay the initial update, then change one mutable attribute. Verify one Cedar record with the intended final value and an unchanged Birch record. Reject a tenant mismatch before writing. Check notifications separately because repeated updates may trigger them again.

## Reference

[Dataverse • Upsert](https://learn.microsoft.com/en-us/power-apps/developer/data-platform/use-upsert-insert-update-record)
