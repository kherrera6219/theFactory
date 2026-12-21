# P20-17 · Register Electron custom protocols on the correct session

**Suggested agent IDs** 48, 15

**Deliverable** Implementation pattern for Electron protocol

## Quick guidance

For Electron 42, register a protocol handler on the session used by the target window. Distinguish scheme privilege registration before application readiness from installing the actual handler on an available session. Grant only the required behavior.

## Implementation pattern

Match an Electron 42 protocol handler to an isolated session and prove a separate partition cannot resolve it.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Record the intended partition, session creation order and scheme owner. Register the resource handler before the window first navigates. Restrict resource names to an approved map and keep the same mapping policy on reload. |
| Counterexample | Using only the default protocol registration leaves a window created with another partition without that handler. Broadening renderer permissions cannot correct the wrong registration target. |

## Worked example

A desktop viewer in an isolated partition opens a known report icon through an application scheme. An unrelated test partition has no handler and must not resolve the same URL.

## Acceptance check

Run fresh launch and reload in both partitions. Check successful content in the intended window, rejection of an unknown asset and no accidental cross-session exposure.

## Reference

[Electron protocol](https://www.electronjs.org/docs/latest/api/protocol)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
