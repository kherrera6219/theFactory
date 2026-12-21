# P17-08 · Prevent two agents spending the same remaining budget

**Suggested agent IDs** 04, 03, 02

**Deliverable** Concurrent reservation and settlement ledger

## Quick guidance

Reserve the estimated maximum spend before dispatch using one transactional conditional update and a unique request identity. Count unsettled reservations in available funds. Settle once against actual usage and keep uncertain calls visible.

## How to apply it

Use integer billing units or exact decimal amounts. Store the reservation and mission update in the same transaction. Check the affected row or RETURNING result. A duplicate request retrieves its existing disposition. Enforce output limits matching the quote. Handle actual overruns explicitly and stop further admission.

## Worked example

Two workers request 70 cents each with one dollar available. Only one reservation succeeds. If its final cost is 45 cents, the remaining capacity is 55 cents. A duplicate receipt changes nothing.

## Acceptance check

Test concurrent admission, duplicate settlement and a lost provider response. No unconfirmed request is automatically refunded. Track spend and outstanding commitments separately.

## Reference

[PostgreSQL • UPDATE and RETURNING](https://www.postgresql.org/docs/current/sql-update.html)

Original theFactory guidance prepared 2026-12-21. The fixture and decision criteria are local recommendations. See the [pack guide](README.md).
