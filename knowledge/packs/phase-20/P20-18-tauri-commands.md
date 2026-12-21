# P20-18 · Define a Tauri command bridge with typed results

**Suggested agent IDs** 48, 22, 15

**Deliverable** Implementation pattern for Tauri calling Rust

## Quick guidance

For Tauri 2, define the frontend invocation name, serialized arguments, Rust command signature and success or rejection payload as one contract. Register the command with the application builder and verify it under the intended window policy.

## Implementation pattern

Bind Tauri 2 commands and verify serialization, rejection and unavailable command behavior.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Pin the frontend API and Rust crate versions. Match argument naming rules and supported serialization. Return a structured application error when the operation fails and check it separately from a missing command or access denial. |
| Counterexample | A Rust function that compiles but is absent from the invocation handler cannot satisfy the frontend. Matching names alone will not fix an incompatible argument type. |

## Worked example

The frontend requests a preview using a numeric row limit. A valid request returns a count. Sending text instead of a number fails decoding. A separate fixture with the binding removed exercises the unavailable-command path.

## Acceptance check

Verify the registered application handles valid input once. Distinguish validation and unavailable-command outcomes without exposing internal filesystem paths.

## Reference

[Tauri calling Rust](https://v2.tauri.app/develop/calling-rust/)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
