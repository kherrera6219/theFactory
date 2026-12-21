# P7-02 · Make C++ resource ownership visible in interfaces

**Suggested agent IDs** 21, 19

**Deliverable** Resource ownership and exception guarantees

## Quick guidance

Use C++ RAII to bind each owned resource to an object with deterministic cleanup. Choose value semantics or unique ownership by default. Document borrowed lifetime, ownership transfers and exception guarantees. Retain shared ownership only where multiple owners genuinely need it.

## How to apply it

Identify acquire and release pairs, including non-memory handles. Construct each owner before the next fallible action. Check whether a returned view survives a move or container reallocation. Record what state callers can rely on if an operation throws.

## Worked example

An exporter opens an input handle and then fails to open its output. A completed input owner is destroyed when unwinding. A raw handle kept for a later manual cleanup statement could remain open.

## Acceptance check

Simulate failure after each acquisition. Count release events, verify no double release after moving ownership and check the promised state of the destination on failure.

## References

- [C++ Core Guidelines](https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
