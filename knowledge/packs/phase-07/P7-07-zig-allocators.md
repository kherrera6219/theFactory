# P7-07 · Match Zig allocation and cleanup to the pinned release

**Suggested agent IDs** 23

**Deliverable** Allocator ownership table and error tests

## Quick guidance

Pin the Zig compiler release and consult the matching standard library. Define who supplies the allocator, who frees the returned slice and what the error union communicates. Use defer for unconditional scope cleanup and errdefer for cleanup on error returns during construction.

## How to apply it

Review the exact allocator and container interfaces for the target compiler. Assign cleanup immediately after successful acquisition. Keep scratch allocations local and transfer only successfully assembled results. Check allocator lifetime before returning a slice.

## Worked example

A loader allocates a result and then encounters an invalid header. Error cleanup releases the result. On success the caller takes ownership and releases it later. An arena destroyed before return cannot own that result.

## Acceptance check

Using release-matched test facilities, exercise success, malformed input and a simulated allocation failure. Confirm no leaked allocation, no double free and no returned view into released scratch storage.

## References

- [Zig • Language reference](https://ziglang.org/documentation/)
- [Focused reference](https://ziglang.org/documentation/0.13.0/)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
