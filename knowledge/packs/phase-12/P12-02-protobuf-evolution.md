# P12-02 · Preserve Protocol Buffers field identity across versions

**Suggested agent IDs** 44, 59, 10

**Deliverable** Reader and writer compatibility grid

## Quick guidance

For proto3 wire compatibility, preserve field numbers across renames and reserve deleted field numbers and names. Compare old and new readers against both writer versions. Review JSON and generated source compatibility separately from binary decoding.

## How to apply it

Record the deployed schemas, wire types, presence expectations and language runtimes. Define how an old consumer handles a newly introduced field. Where absence differs from a default value, verify presence tracking. Check any intermediate process that decodes and reserializes the message.

## Worked example

Revision one stores an account label in field 7. Revision two removes the label. Reusing 7 for an approval note could reinterpret stored data. Reserve 7 and its old name, and allocate a fresh tag for the note.

## Acceptance check

Read a stored legacy fixture with the new reader. Verify the retired text never becomes an approval note. Exercise both directions of the rolling upgrade and a JSON round trip if used.

## Reference

[Protocol Buffers • Proto3 language guide](https://protobuf.dev/programming-guides/proto3/)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
