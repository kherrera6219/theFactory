# P2-02 · Build referenced TypeScript projects in dependency order

**Suggested agent IDs** 15, 41

**Deliverable** Build graph and first failing dependency

## Quick guidance

For TypeScript project references, locate the solution configuration, inspect the dependency graph and verify composite projects before compiling. Distinguish missing declarations, excluded files and stale outputs from source errors. Recheck the dependent project after a producer changes.

## How to apply it

1. Start at the configuration used by the delivery build. Collect referenced paths, source roots, output directories and the local compiler version. Detect cycles and nonexistent configuration files before assigning repairs.
2. For a referenced build, check composite settings and input coverage. Use the project’s pinned compiler in build mode with verbose diagnostics in a disposable workspace. For a single project, use its existing typecheck command. Avoid introducing references just for this check.
3. Compare the first failed producer with downstream diagnostics. Confirm that its declaration outputs exist where consumers expect them. Validate from a clean build and again incrementally after one public signature changes.

## Worked example

The UI consumes the simulation package. A missing simulation declaration produces several UI errors. Build the simulation first and recheck. If the generated declaration lacks a required export, assign the repair to the contract owner.

## Acceptance check

A clean build succeeds, an incompatible exported signature fails a consumer check and restoring it clears the failure. A missing compiler is recorded as an environment blocker.

## References

- [TypeScript • Project references](https://www.typescriptlang.org/docs/handbook/project-references.html)

Original theFactory guidance reviewed 2026-12-20. Check the target version before applying these recommendations. See the [pack index](README.md).
