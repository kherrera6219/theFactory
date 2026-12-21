# P2-01 · Check the offline dependency set

**Suggested agent IDs** 39, 41, 15

**Deliverable** Dependency preflight report

## Quick guidance

Before an offline Node build, compare the manifest, lockfile, install settings and runner inventory. Resolve required packages from the actual workspace. Classify an unavailable locked dependency separately from an invalid import. Retry only when relevant evidence changes.

## How to apply it

1. Use an isolated disposable copy. Record Node and npm versions, platform, lockfile digest, workspace root, install flags and whether development dependencies are included. Never run a clean install against the only copy of a working dependency tree.
2. For npm projects, check for a matching package-lock.json or npm-shrinkwrap.json. A missing lock or a manifest mismatch needs a packaging decision. In an approved offline runner, use the locked install only when its cache is provisioned. Preserve the runner’s script and network restrictions.
3. If installation succeeds, check runtime resolution and TypeScript resolution separately. Inspect package exports, declaration paths and module settings before changing source. Group repeated diagnostics by cause. Resume from the best validated candidate after correcting the prerequisite.

## Worked example

The lock lists Phaser but the offline environment lacks its archive. Mark dependency provisioning blocked and retain unrelated verified fixes. If Phaser resolves at runtime but TypeScript still reports TS2307, investigate declarations and compiler settings.

## Acceptance check

Test a mismatched lock, a missing cached package and a valid install. Record three distinct outcomes. Only the successful install can advance to the import and launch tests.

## References

- [npm v11 • npm ci](https://docs.npmjs.com/cli/v11/commands/npm-ci/)

Original theFactory guidance reviewed 2026-12-20. Check the target version before applying these recommendations. See the [pack index](README.md).
