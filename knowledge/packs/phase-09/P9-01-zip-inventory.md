# P9-01 · Inventory ZIP members before unpacking

**Suggested agent IDs** 46, 39, 05

**Deliverable** Archive inventory and rejected member report

## Quick guidance

List ZIP entries before extraction. Preserve each member’s ordinal, raw name, sizes, compression method and file type. Reject unsafe paths and ambiguous collisions. Limit expanded bytes and member counts under the local intake policy. Keep the original archive read-only.

## How to apply it

1. Record an archive digest and a separate entry count. Inspect names without materializing files. Compare destination keys after the intended platform’s normalization. Treat duplicate names, links, absolute paths and paths outside the staging root as review blockers.
2. Record encrypted, unsupported and nested archives separately. Declared size totals only estimate resource use. Enforce limits during approved streaming as well. Never execute imported scripts or recursively unpack nested archives during discovery.

## Worked example

A ZIP contains two entries named src/config.ini. A dictionary keyed only by name would silently lose one. Preserve both ordinals, stop staging and request an authoritative source copy.

## Acceptance check

Two identically named members remain distinguishable in the report. An unsupported archive yields an explicit blocker and no promoted files.

## Reference

[Python • zipfile](https://docs.python.org/3/library/zipfile.html)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
