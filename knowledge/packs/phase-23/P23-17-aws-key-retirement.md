# P23-17 · Require dependency evidence before managed key deletion

**Suggested agent IDs** 05, 08, 55

**Deliverable** AWS KMS retirement scorecard and cancellation rehearsal

## Quick guidance

Score a proposed AWS KMS key retirement against dependency coverage, cancellation ownership and a documented deadline.

## Quality scorecard

The key custodian owns the retirement decision for a single-Region customer managed AWS KMS symmetric encryption key. Score three gates individually. Every dependent service and retained backup needs an owner disposition. Unresolved reads must total zero. A named cancellation operator must acknowledge the waiting period deadline. One missed gate holds retirement. Assess multi-Region keys and external key stores separately.

## Worked example

A tabletop inventory shows four active services migrated and one archived export still requiring key K4. The synthetic schedule places K4 in PendingDeletion with a 14-day waiting period. Cryptographic operations would already be unavailable. The archive dependency blocks approval even though recent application telemetry shows no reads.

## Acceptance check

Rehearse cancellation before the recorded deadline and assign restoration of usable key state to the custodian. Confirm an authorized archive read in the simulation. Attach the inventory, modeled state transitions, cancellation acknowledgement and read result. Never schedule an actual deletion for this exercise.

## Reference

[AWS KMS Deleting AWS KMS keys](https://docs.aws.amazon.com/kms/latest/developerguide/deleting-keys.html)
