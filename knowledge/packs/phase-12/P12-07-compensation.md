# P12-07 · Undo completed workflow steps without erasing later changes

**Suggested agent IDs** 44, 45, 59

**Deliverable** Compensation dependency and recovery table

## Quick guidance

When independent services have committed work, define compensating business actions for each reversible effect. Record the original operation identity, dependencies and current state. Avoid restoring a stale snapshot over another user’s later change.

## How to apply it

Map which steps can be retried, reversed or only reconciled manually. Define the order of compensation from dependencies. Persist progress and make each compensating action safe to repeat. If the original outcome is uncertain, establish whether the effect exists before undoing it.

## Worked example

A booking reserves two seats before a downstream service declines the order. Release only seats owned by that reservation. Another customer’s new booking must survive. If the release response is lost, check the reservation identity before continuing.

## Acceptance check

Interrupt compensation midway, then resume. A second attempt must not release additional seats. Route irreversible or ambiguous outcomes to a named operator.

## Reference

[Microsoft • Compensating Transaction](https://learn.microsoft.com/en-us/azure/architecture/patterns/compensating-transaction)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
