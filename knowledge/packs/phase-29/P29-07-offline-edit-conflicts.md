# P29-07 · Resolve competing offline edits after reconnecting

**Suggested agent IDs** 58, 47, 45

**Deliverable** Offline edit replay table with conflict choices and converged device revisions

## Quick guidance

Test competing offline edits with per-field merge rules, base revisions and stable operation IDs. Require explicit conflict resolution for contested values and deduplicate retried mutations.

## Acceptance criteria library

Two technicians synchronize a work order at revision ten, then disconnect. Define append-only notes as independently mergeable by note ID. Require operator resolution when both devices replace the same quantity. Queue each edit with its base revision and an operation ID retained across retries. Keep unresolved values visible until the server acknowledges a decision.

## Worked example

Device A sets quantity to eight and appends note A. Device B sets quantity to nine and appends note B. Reconnect A first, lose its acknowledgment and replay its queue. Reconnect B. Both notes must appear exactly once. Show the competing quantities and allow an authorized user to choose one.

## Acceptance check

Reverse the reconnection order and repeat with inaccurate device clocks. Capture operation IDs, revision changes, conflict presentation and final readbacks from both devices. Fail if a retry advances the revision twice or a timestamp silently chooses the quantity.

## Reference

[Android offline-first data layer](https://developer.android.com/topic/architecture/data-layer/offline-first)
