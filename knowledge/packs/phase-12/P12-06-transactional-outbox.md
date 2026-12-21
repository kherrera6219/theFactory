# P12-06 · Recover a committed change when event publication fails

**Suggested agent IDs** 45, 59, 55

**Deliverable** Dual-write failure rehearsal

## Quick guidance

Use a transactional outbox when a database change and its notification must stay consistent. Commit the business change and a durable event record together. Relay committed records separately. Expect duplicate delivery after an interrupted acknowledgement and make consumers idempotent.

## How to apply it

Store event identity, entity key, sequence where needed and schema version in the same transaction as the business update. Define relay ownership, retry scheduling, delivery confirmation and backlog age monitoring. Preserve ordering per entity when the contract requires it.

## Worked example

An invoice becomes approved while the broker is unavailable. The committed outbox row remains pending. A relay later publishes it and crashes before recording success. A repeated delivery must not issue a second notification effect.

## Acceptance check

Abort before commit, interrupt after commit and interrupt after broker acknowledgement. Verify no event for the abort, eventual delivery for both committed runs and one downstream effect per identity.

## Reference

[AWS • Transactional outbox](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
