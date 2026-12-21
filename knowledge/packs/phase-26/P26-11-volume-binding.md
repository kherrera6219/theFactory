# P26-11 · Bind persistent storage in the correct zone

**Suggested agent IDs** 48, 45, 55

**Deliverable** Volume topology diagnosis and persistence receipt

## Quick guidance

Diagnose a pending Kubernetes workload by matching storage topology, claim binding and scheduler eligibility. Delayed binding can align new volumes with consumer placement when the driver supports it. Existing data requires a separate movement decision.

## Troubleshooting tree

Inspect claim events, storage class, volume node affinity and pod scheduling constraints. If a claim waits for a consumer, confirm a schedulable workload references it. If the volume is bound outside every permitted zone, escalate to the storage owner. If compatible nodes lack resources, the capacity owner must act.

## Worked example

Immediate provisioning created a test disk in East, while the worker requires West. Compare a fresh disposable claim under WaitForFirstConsumer with the same worker constraints. Confirm the provisioner and scheduler choose an eligible topology. Never discard an existing claim to mask the conflict.

## Acceptance check

Record the selected node and volume zone. Write a synthetic marker and verify it after permitted rescheduling within that zone. Stop when placement and persistence both pass. Cross-zone recovery requires independent evidence.

## Reference

[Kubernetes • Storage Classes](https://kubernetes.io/docs/concepts/storage/storage-classes/)
