# P4-12 · Design Go interfaces around legacy behavior

**Suggested agent IDs** 36

**Deliverable** Go interface and error mapping

## Quick guidance

In Go, keep interfaces small and owned by the consumer. Define how absence, zero values, partial results and errors cross boundaries. Preserve output ordering explicitly and give each resource a clear owner before adding concurrency.

## How to apply it

1. Read the legacy caller contract. Identify which outputs are visible, whether partial output is permitted and which failures callers distinguish. Write a narrow adapter around source input and output so domain logic can use deterministic fixtures.
2. Return explicit presence or typed error information where a zero value is ambiguous. Check errors at the operation that can fail. Sort keys when the output contract requires it. Add concurrent workers only after a sequential reference matches.

## Worked example

For a Go port of a record lookup, distinguish an I/O error from missing records. A caller can use a value, a presence flag and an error. Check the error first, then presence, and only then interpret the zero value.

An account with a zero balance exists. A different key is absent. A third lookup fails because the file cannot be read. Returning only an integer would collapse all three outcomes into zero.

## Acceptance check

The three lookup cases remain distinguishable, output order is repeatable and a failed write cannot be reported as successful.

## References

- [Go • Effective Go](https://go.dev/doc/effective_go)

Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
