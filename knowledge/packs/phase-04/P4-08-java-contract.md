# P4-08 · Preserve Java application behavior during refactoring

**Suggested agent IDs** 26

**Deliverable** Public behavior inventory and comparison fixtures

## Quick guidance

For Java modernization, inventory public methods, collection ordering, equality, exceptions, resource lifetimes and serialized formats. Capture observable behavior on the supported baseline before introducing newer APIs or changing target runtimes.

## How to apply it

1. Record the toolchain, build wrapper, dependency versions, file encoding, locale and time zone. Identify behavior consumed outside the application such as exported records, sort order, error messages or exit status.
2. Separate contractual behavior from accidental iteration order. Define equality and duplicate handling for key types. Use explicit resource ownership. Compare protocol and file output before changing data structures or exception mapping.

## Worked example

A monthly export groups entries by account. Replacing an insertion-ordered collection with an unordered map changes report order. Decide whether the report requires first-seen order, sorted order or an order-insensitive comparison.

## Acceptance check

Use duplicate keys, empty input, non-ASCII text and a simulated read failure. Check the specified order, exception category and resource cleanup against the baseline.

## References

- [Java • Dev.java Learn](https://dev.java/learn/)

Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
