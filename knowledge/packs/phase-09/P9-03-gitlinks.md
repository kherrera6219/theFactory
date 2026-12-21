# P9-03 · Resolve missing Git submodule evidence

**Suggested agent IDs** 07, 39, 46

**Deliverable** Submodule dependency and missing snapshot map

## Quick guidance

Map each submodule declaration to its gitlink commit and the supplied directory inventory. The URL in .gitmodules describes a location. A gitlink in the parent tree records the expected commit. Neither proves that the child content is present.

## How to apply it

1. Read the supplied metadata as data. Record relative path, module name and declared source. If parent Git tree evidence is available, identify gitlink entries and expected object IDs. A standalone ZIP can omit this evidence.
2. Classify each child as verified, supplied without revision proof, absent or mismatched. Repeat only for nested child inventories that were actually supplied. Do not initialize submodules or follow repository URLs during offline discovery.

## Worked example

The application imports a codec from vendor/audio. The folder is empty, but the parent commit names a gitlink. Ask for the authorized child snapshot at that revision and identify the build targets affected.

## Acceptance check

An empty module is not mistaken for unused space. An unrelated checkout cannot satisfy a pinned gitlink. An archive with no tree evidence records the expected revision as unknown.

## Reference

[Git • Submodules](https://git-scm.com/docs/gitsubmodules)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
