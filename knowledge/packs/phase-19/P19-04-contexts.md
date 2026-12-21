# P19-04 · Separate bounded contexts for warehouse and sales

Record which team defines each quantity before sharing models. A field called available may carry different business promises.

## Engineering template

Fill in term, authority, unit, timestamp, translation and review trigger for each integration. Ask both owners to interpret a sample before defining a shared record.

| Context and owner | Term and value at noon | Translation |
|---|---|---|
| Warehouse lead | 12 usable units at East | Physical count after damage exclusions |
| Sales lead | 9 available to promise | Deduct three active holds once |

Publish usable quantity and holds separately with matching cutoffs. If the holds feed is missing, mark the promise unknown. Review the agreement when backorders become eligible.

## Acceptance check

Have each owner sign off on the noon example. Test expired holds and a missing feed. Reject any mapping that silently treats unknown as zero.

**Deliverable** — Context map and translation examples

## Reference

[Martin Fowler · Bounded Context](https://martinfowler.com/bliki/BoundedContext.html)
