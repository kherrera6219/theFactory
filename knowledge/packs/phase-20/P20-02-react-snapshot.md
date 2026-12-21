# P20-02 · Read a React external store without unstable snapshots

**Suggested agent IDs** 15, 49

**Deliverable** Implementation pattern for React useSyncExternalStore

## Quick guidance

For React 18 and 19 useSyncExternalStore, provide a stable subscription function, an unsubscribe action and a consistent snapshot. Return the same snapshot identity when store data is unchanged. Publish a new immutable value after a meaningful change.

## Implementation pattern

Define React 18+ subscription and snapshot invariants and prove unchanged reads keep identity while updates reach the view.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Use this hook for state owned outside React. Cache the last immutable view of mutable data by revision. Provide a matching initial server snapshot when server rendering is required. |
| Counterexample | Returning a fresh object on every read signals perpetual change. Mutating one object in place can hide a real update. A subscription recreated each render also causes avoidable resubscription. |

## Worked example

An external mission monitor receives duplicate heartbeats. Revision 47 produces one stable status snapshot until revision 48 changes the count. The view unsubscribes when closed.

## Acceptance check

Compare two unchanged reads by identity. Publish one update and verify the new count. After unmount, verify no active listener remains, accounting for development lifecycle checks.

## Reference

[React useSyncExternalStore](https://react.dev/reference/react/useSyncExternalStore)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
