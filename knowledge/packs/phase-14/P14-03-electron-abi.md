# P14-03 · Match a native Node addon to the packaged Electron runtime

**Suggested agent IDs** 48, 15, 39

**Deliverable** Native module runtime compatibility ledger

## Quick guidance

Check the deployed Electron runtime, operating system and actual process architecture against every native addon. A successful import in system Node alone cannot qualify a desktop binary. Distinguish ABI mismatch, missing shared libraries and absent packaged files.

## How to apply it

1. Inventory each native module, version, binding interface and binary location. Identify whether a compatible prebuilt binary exists or an approved rebuild targeting the Electron version is required. Keep build outputs separated by target architecture.
2. After any Electron version change, recheck the binding in its intended process using the installed package. Exercise one representative operation without loosening renderer isolation. Record the loaded binary identity and dependency diagnostics.

## Worked example

An x64 development install supplies an addon that fails in the ARM64 release. Check the running process architecture before selecting a replacement. Repeat the operation on each supported target.

## Acceptance check

A known incompatible fixture yields an actionable diagnosis. The correct package runs the operation on a clean machine with no source-tree fallback.

## Reference

[Electron • Native Node modules](https://www.electronjs.org/docs/latest/tutorial/using-native-node-modules)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
