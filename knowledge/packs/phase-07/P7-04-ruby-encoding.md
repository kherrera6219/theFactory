# P7-04 · Keep Ruby text decoding and I/O failures explicit

**Suggested agent IDs** 16

**Deliverable** Encoding and collection behavior matrix

## Quick guidance

Match Ruby documentation to the locked interpreter. Distinguish external bytes, declared encoding and transcoded text. Validate the source encoding before transformation. Keep I/O failures distinct from invalid text and preserve the collection’s missing-value semantics.

## How to apply it

Record the file encoding, newline policy and expected output. Changing an encoding label with force_encoding leaves the bytes unchanged. Use encode for conversion after establishing the actual source encoding. Use block-scoped file access and handle specific failures. Check hash key presence when nil is a valid value.

## Worked example

A Latin-1 source represents é as a single byte. Labeling that byte as UTF-8 does not create the required UTF-8 sequence. Decode using the declared source and verify the exported text round-trips under the target encoding.

## Acceptance check

Test valid accented text, malformed bytes, a missing file and a present key holding nil. Record any explicitly approved replacement of invalid characters.

## References

- [Ruby • API docs](https://docs.ruby-lang.org/en/)
- [Focused reference](https://docs.ruby-lang.org/en/master/Encoding.html)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
