# P9-09 · Locate the source of generated Protobuf clients

**Suggested agent IDs** 44, 59, 39

**Deliverable** Schema-to-generated-output map

## Quick guidance

Map generated Protocol Buffers classes to their .proto schemas, imported definitions, compiler version and language plugins. Separate checked-in generated output from editable source. Identify the schema owners and unresolved imports before parallel changes begin.

## How to apply it

1. Inspect generated headers, package names, import declarations and build records. Resolve paths using declared include roots. Record which definitions are supplied externally and which are owned by the repository. Do not invoke imported code generators during discovery.
2. Inventory the available schema revision, generator options, target language and runtime dependency. Preserve field numbers and reserved identifiers as evidence. A generated client may compile even when the original build inputs are unavailable.

## Worked example

A checked-in client references shared/money.proto but only orders.proto is present. Existing files may support an inspection build. Regeneration remains blocked on the exact shared schema and generator profile.

## Acceptance check

Resolve a local import, flag a missing shared import and distinguish generated-only content from an authoritative schema. Every missing input names the affected target.

## Reference

[Protocol Buffers • proto3 language guide](https://protobuf.dev/programming-guides/proto3/)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
