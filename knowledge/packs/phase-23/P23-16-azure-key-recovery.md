# P23-16 · Rehearse recovery of a soft-deleted managed key

**Suggested agent IDs** 05, 55, 11

**Deliverable** Azure Key Vault recovery decision and operator handoff

## Quick guidance

Distinguish Azure Key Vault soft-deleted keys from missing privileges and document the recovery window without touching live keys.

## Troubleshooting tree

Start when a key lookup fails. Confirm subscription, vault URI, object name and version with the application owner. A denied lookup goes to access review. For a missing object, an authorized vault operator checks the deleted key inventory and recorded purge date. If the entire vault is missing, route to vault recovery and review dependent integrations separately.

## Worked example

A synthetic vault retains deleted objects for 30 days with purge protection enabled. Key K9 appears in the deleted inventory with 12 days remaining. The operator can request recovery within the window. Purge protection prevents early permanent removal and still allows recovery. The application identity has no recovery authority.

## Acceptance check

Rehearse the operator and application paths against simulated records. Require a recovery receipt and successful synthetic read by the restored service, plus denial for the application. Stop if the deadline has passed or ownership is unclear. Record the escalation contact.

## Reference

[Microsoft Learn Azure Key Vault soft-delete](https://learn.microsoft.com/en-us/azure/key-vault/general/soft-delete-overview)
