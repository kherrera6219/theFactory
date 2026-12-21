# P12-01 · Isolate legacy status codes behind a new service adapter

**Suggested agent IDs** 44, 46, 59

**Deliverable** Domain translation table

## Quick guidance

Use an anti-corruption layer when a legacy system and its replacement give the same concept different meanings. Translate values and errors at one boundary. Record any loss of meaning, the mapping owner and the conditions for retiring the adapter.

## How to apply it

Compare one complete business operation on both sides, including validation, units and missing values. Keep a table from source value and context to target value or explicit rejection. Route unknown codes for review. Require approval before collapsing distinct business states.

## Worked example

A batch interface uses H for both a fraud hold and a missing receipt. The reason field resolves the distinction. If the reason is absent, retain an unresolved result instead of permitting settlement.

## Acceptance check

Test both meanings of H and an unfamiliar code. Demonstrate that downstream logic sees only the target states and that an unresolved record cannot settle.

## Reference

[Microsoft • Anti-Corruption Layer](https://learn.microsoft.com/en-us/azure/architecture/patterns/anti-corruption-layer)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
