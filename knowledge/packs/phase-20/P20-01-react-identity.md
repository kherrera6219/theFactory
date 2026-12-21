# P20-01 · Reset a React editor when record identity changes

**Suggested agent IDs** 15, 42

**Deliverable** Implementation pattern for React component state identity

## Quick guidance

In React 18 and 19, component state belongs to a position in the rendered tree. Use stable record IDs for sibling keys. Change the key of the editor subtree when switching records should intentionally reset local state.

## Implementation pattern

Choose a stable key boundary for React 18+ forms and verify drafts survive sorting without crossing records.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Identify the owner of unsaved work. Keep the same component type, parent and key for a continuing edit. Confirm whether switching records must save, discard or retain drafts before choosing a reset. |
| Counterexample | An array index ties local state to a slot during sorting. A randomly generated key remounts the field every render. Neither expresses record identity. |

## Worked example

Type a draft into row A and sort it below B. A keeps the draft. A separate detail editor keyed by the selected ID starts fresh on B after the approved discard decision.

## Acceptance check

Capture field values and focus before and after sorting and switching. For drafts that must survive unmount, store them above the keyed editor.

## Reference

[React component state identity](https://react.dev/learn/preserving-and-resetting-state)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
