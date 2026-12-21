# P21-02 · Enforce cross-row invariants with PostgreSQL constraints

**Suggested agent IDs** 45, 10

**Deliverable** Concurrent equipment reservation checks

## Quick guidance

When two concurrent requests claim the same equipment slot, enforce scoped uniqueness on the complete non-null reservation key in PostgreSQL. Use row checks for a valid interval. A row check alone cannot exclude competing claims in other rows. Use this approach only for fixed discrete slots.

## How to apply it

Decide whether time is partitioned into predefined slots. Use tenant, resource and normalized slot ID for uniqueness only when a slot ID fully expresses overlap. Preserve canceled history separately from live claims.

## Implementation pattern

| Condition | Rule |
|---|---|
| Precondition | Slot IDs come from one agreed schedule and cannot be null |
| Operation | Insert the active claim and record its identity in one transaction |
| Expected result | A conflicting committed claim prevents another claim for that key |
| Counterexample | Different start times can overlap for arbitrary intervals. Review a range exclusion design instead |

## Worked example

To prevent two concurrent requests reserving the same equipment slot, identify the shared business key before checking availability. Distinct HTTP request IDs can still refer to one occupied slot. A uniqueness rule on the request ID alone would accept both.

Two clerks claim printer 6 for slot 8 in the same tenant. Even if both screens previously showed availability, the second committed claim must not succeed. A different tenant can use its own printer 6.

## Acceptance check

In a disposable database coordinate two sessions. Confirm one winning committed claim, one conflict and no orphan side effects. Repeat with the first transaction rolled back.

## Reference

[PostgreSQL • Constraints](https://www.postgresql.org/docs/current/ddl-constraints.html)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
