# P20-20 · Regenerate React Native TurboModule bindings

**Suggested agent IDs** 58, 15

**Deliverable** Implementation pattern for React Native Turbo Native Modules

## Quick guidance

For the React Native 0.82 New Architecture, keep the TurboModule specification, Codegen configuration and host implementations aligned. Regenerate bindings and rebuild each affected native application after changing the native interface.

## Implementation pattern

Match a React Native New Architecture specification to generated platform bindings and verify a clean native rebuild.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Identify the typed specification, module name, generation inputs and resulting Android and iOS declarations. Match generated signatures to registered implementations. Verify against the exact pinned release because supported schema types can differ. |
| Counterexample | Reloading JavaScript cannot replace compiled native code. A matching TypeScript declaration alone can conceal stale generated files or an unregistered implementation. |

## Worked example

A module adds an optional label to a status result. Rebuild both hosts from clean generated output. One stale implementation returns the original shape and must be corrected or explicitly supported.

## Acceptance check

Exercise the exported method on both native builds. Record generated signatures and observed results for a present label, an absent label and an unavailable module.

## Reference

[React Native Turbo Native Modules](https://reactnative.dev/docs/turbo-native-modules-introduction)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
