# P11-04 · Reconcile parent and child keys after remapping

**Suggested agent IDs** 47, 45, 10

**Deliverable** Relationship crosswalk and orphan report

## Quick guidance

Build an explicit source-to-target key crosswalk for each entity and scope. Resolve foreign keys using all identity components. Check both referential integrity and intended ownership, since a valid target key can still point to the wrong parent.

## How to apply it

Load an isolated staging graph. Classify optional links, required links, cycles and unresolved references. For cyclic relationships, choose a reviewed loading strategy compatible with the actual database constraints. Validate constraints before accepting the candidate.

## Worked example

Both tenant A and tenant B have customer 42. A crosswalk keyed only by customer number could attach B’s invoices to A while satisfying the database constraint. Include tenant and source system in the lookup.

## Acceptance check

Exercise a missing parent, a valid optional null and repeated local IDs across tenants. Compare parent-child membership by original identities as well as counts.

## Reference

[PostgreSQL • Constraints](https://www.postgresql.org/docs/current/ddl-constraints.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
