# P19-05 · Choose the aggregate root for stock reservations

Enforce a reservation invariant within one consistency boundary. Identify which concurrent changes must succeed or fail together.

## Implementation pattern

When orders can reserve units, group the balance and active holds for a single warehouse and SKU under one root. Require a version check at persistence. A reservation reads the balance, checks remaining quantity and records the hold in one atomic operation.

Two buyers each request seven of twelve units at version 4. One commits version 5. The other must reload, see five remaining and decline. Independent updates to two order objects could accept fourteen. Keep unrelated SKUs out of this boundary.

## Acceptance check

Synchronize two requests after their initial read. Assert one acceptance, one decline and five free units. Record both versions and confirm an unrelated SKU can progress.

**Deliverable** — Reservation invariant and race fixture

## Reference

[Martin Fowler · DDD Aggregate](https://martinfowler.com/bliki/DDD_Aggregate.html)
