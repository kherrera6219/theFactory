# P7-05 · Control Kotlin nullability and coroutine lifetimes

**Suggested agent IDs** 29

**Deliverable** Interop and cancellation scenarios

## Quick guidance

Treat Java platform types as potentially nullable until the boundary is checked. Use structured concurrency so work belongs to the requesting scope. Propagate cancellation, release resources on exit and prevent an obsolete result from replacing current UI state.

## How to apply it

Map absent values separately from failed lookups. Avoid unchecked non-null assertions at Java boundaries. Launch related work in the appropriate lifecycle scope. Keep long CPU loops cooperative and rethrow cancellation exceptions caught by broad error handlers.

## Worked example

A Java lookup returns null for an unknown record. The Kotlin screen shows an empty result. If the user switches projects during a second lookup, cancel it and check request ownership before committing a late callback.

## Acceptance check

Simulate null, a thrown I/O error, cancellation and a late success. No stale screen update or erroneous failure banner appears. Verify child jobs finish or cancel with their owner.

## References

- [Kotlin • Documentation](https://kotlinlang.org/docs/home.html)
- [Focused reference](https://kotlinlang.org/docs/cancellation-and-timeouts.html)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
