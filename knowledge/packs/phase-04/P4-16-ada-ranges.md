# P4-16 · Preserve Ada constraints and exception behavior

**Suggested agent IDs** 69, 46

**Deliverable** Constraint and exception mapping

## Quick guidance

For Ada modernization, distinguish constrained subtypes, signed integers and modular types. Record representation clauses, range checks, exceptions and task boundaries. A wider target integer must still enforce the original constraint where the source checks it.

## How to apply it

1. Record the Ada edition, compiler configuration, suppressed checks and explicit representation assumptions. Inventory declarations, conversion sites, array bounds and exception handlers. Consult the target implementation for representation-specific behavior.
2. Map each checked assignment and conversion to an observable outcome. Keep modular arithmetic separate from checked ranges. For concurrent components record rendezvous or protected-operation expectations and test those separately from numeric translation.

## Worked example

A checked subtype of Integer constrained to 0 through 99 rejects a runtime assignment of 100 with Constraint_Error. A modular type with modulus 100 yields zero when 1 is added to 99. These rules need distinct target tests.

## Acceptance check

Check both endpoints, out-of-range assignments and wraparound. Verify the same handler or external error outcome. If original check settings are unavailable, flag the result as provisional.

## References

- [Ada • Reference Manual](https://www.adaic.org/resources/add_content/standards/22rm/html/RM-TTL.html)
- [Ada • Integer types](https://www.adaic.org/resources/add_content/standards/22rm/html/RM-3-5-4.html)

Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
