# P1-07 · Define system boundaries and interface ownership

**Suggested agent IDs**  02, 44, 59  
**Deliverable**  Context diagram and interface inventory

## Quick guidance

For architecture planning, show people, external systems and trust boundaries first. Add applications and data stores where useful. Label each relationship with purpose, direction, data and owner. Freeze the shared interface before assigning independent work.

## How to apply it

1. Draw a context view around the system under review. Mark external dependencies and prohibited flows. Treat each independently running application or data store as a potential container in a lower-level view.
2. For each boundary record inputs, outputs, units, version, failure behavior and owner. Keep code modules inside their host application unless a separate process is justified.
3. Identify contract tests and a representative fixture. Assign a single writer per shared file. Parallelize consumers only after the contract is available and each can be tested independently.

## Worked example

The analyst opens a local desktop previewer. It reads an export and writes a separate report. The parser supplies currency and integer cents to the renderer. A malformed record returns a row error. No connection to the live ledger is required.

## Acceptance check

Walk a valid record and a rejected record through all boundaries. Every transfer has an owner and no path writes to the original export.

## Reference

[C4 model](https://c4model.com/)

Original theFactory guidance, reviewed 2026-12-20. The example is fictional. See the [pack index](README.md) for review and scope.
