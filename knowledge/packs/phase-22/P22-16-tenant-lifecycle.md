# P22-16 · Distinguish tenant suspension from permanent offboarding

**Suggested agent IDs** 44, 56, 55

**Deliverable** Tenant state diagram and restoration evidence

## Quick guidance

Use separate transitions for temporary tenant suspension and approved offboarding. A lifecycle record controls interactive access, scheduled exports and restoration. A failed cleanup must remain visible to the operator.

## Reference architecture

Cedar and Birch share a job queue and storage service. The control plane owns tenant state and a monotonically increasing revision. Provision the tenant namespace and entitlements before enabling requests. The gateway and workers consult that state before starting work. Workers also check the revision before publishing an export.

| Transition | Access and jobs | Data and evidence |
|---|---|---|
| Active to suspended | Deny requests and pause scheduled work | Preserve authorized holdings and record the reason |
| Suspended to active | Recheck entitlements and schedule future jobs | Record the new revision and reconcile skipped runs |
| Approved exit | Disable access and retire credentials | Apply the approved retention and hold decisions, then verify each cleanup outcome |

Never infer disposal authority from a missed payment. If storage cleanup fails, leave the exit pending and retry only the outstanding step.

## Acceptance check

Pause a Cedar export at revision 7, suspend Cedar and restore it at revision 9. The old job must not publish. A new job may publish once. Confirm Birch ran throughout. Rehearse an approved exit separately with synthetic records and retain the cleanup checklist.

## Reference

[Azure Architecture Center • Tenant lifecycle](https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenant-life-cycle)
