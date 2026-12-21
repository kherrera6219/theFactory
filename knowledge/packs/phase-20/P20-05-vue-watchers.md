# P20-05 · Cancel stale Vue watcher work

**Suggested agent IDs** 15, 42

**Deliverable** Implementation pattern for Vue watchers

## Quick guidance

For Vue 3.5 and later, register onWatcherCleanup synchronously before awaiting work. Cancel a stale request when the watched source changes and guard completion using the current request identity. Treat expected cancellation separately from genuine errors.

## Implementation pattern

Register cleanup in Vue 3.5+ and verify delayed results cannot replace the latest selection.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Use an explicit watched source for the selected record. Register cleanup as soon as the request owner exists. Make all success, error and final loading-state updates conditional on current ownership. |
| Counterexample | Registering onWatcherCleanup after the first await is too late. A stale finally block can clear the active spinner even if the old data update was suppressed. |

## Worked example

A slow request for item A starts before a fast request for B. Switching records invalidates A. Force A to resolve after B with a fixture that ignores cancellation. B must remain visible.

## Acceptance check

Observe cleanup registration, visible record, pending indicator and error banner under both completion orders. Unmount the component and verify stale callbacks cannot change the current view.

## Reference

[Vue watchers](https://vuejs.org/guide/essentials/watchers.html)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
