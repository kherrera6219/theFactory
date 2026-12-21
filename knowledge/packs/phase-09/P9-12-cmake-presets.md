# P9-12 · Identify the complete CMake toolchain profile

**Suggested agent IDs** 20, 21, 09, 48

**Deliverable** Preset inheritance and SDK prerequisite table

## Quick guidance

Read CMakePresets.json and any authorized CMakeUserPresets.json as configuration data. Resolve include and inheritance relationships, configure preset references, generator, toolchain file and target platform. Preserve missing user-specific settings as prerequisites.

## How to apply it

1. Record preset schema version and supported CMake release. Identify hidden base presets, host conditions and inherited settings. Detect missing include files and cycles before selecting a concrete target. Keep environment variable names separate from private values.
2. Map selected build and test presets back to configure settings. Distinguish build host architecture from output target. Verify that referenced toolchain files and SDK identifiers are present in the supplied inventory. Never run a project configure script as part of discovery.

## Worked example

A release preset inherits an embedded toolchain path from a developer-only preset. The source archive includes generic compiler settings but lacks the target SDK. Report the gap rather than silently selecting the host compiler.

## Acceptance check

Identify a valid host profile and an unresolved cross-build profile. Missing or unsupported preset definitions remain visible without creating build directories.

## Reference

[CMake • Presets manual](https://cmake.org/cmake/help/latest/manual/cmake-presets.7.html)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
