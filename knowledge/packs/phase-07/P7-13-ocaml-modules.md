# P7-13 · Protect OCaml module boundaries with variant tests

**Suggested agent IDs** 38

**Deliverable** Public signature and variant coverage report

## Quick guidance

Define OCaml module contracts in .mli interfaces where appropriate. Keep representation details private. Use variants and exhaustive pattern matching to distinguish normal absence from failure. Pin the compiler, package switch, Dune language version and dependency constraints.

## How to apply it

List the operations clients need and expose only those. Choose option for expected absence and result for recoverable errors when callers need a reason. Compile external consumer fixtures against the public signature. Check the effective warning configuration.

## Worked example

A parser exposes an abstract record type and a result carrying either a record or a structured error. Adding a new error variant requires updating formatters that handle every case. Clients should never construct a record through a private representation.

## Acceptance check

Build the library and tests in a clean switch. Verify valid, absent and malformed cases. A client that relies on private fields should fail to compile against the public interface.

## References

- [OCaml • Documentation](https://ocaml.org/docs)
- [Focused reference](https://ocaml.org/docs/basic-data-types)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
