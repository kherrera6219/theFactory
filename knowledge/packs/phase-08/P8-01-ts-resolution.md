# P8-01 · Diagnose TS2307 for an installed TypeScript dependency

**Suggested agent IDs** 15, 39, 41

**Deliverable** Module resolution decision record

## Quick guidance

For TS2307, capture the importing file, literal specifier, effective TypeScript configuration and first failed lookup. Trace resolution inside the failing workspace with its pinned compiler. Establish whether the runtime package, declaration entry or local path is missing before assigning a repair.

## How to apply it

1. Record the compiler version, project root, selected tsconfig, target platform and lockfile digest. In a disposable runner, use the project configuration with traceResolution enabled. Avoid passing only an individual source path, which can change the configuration being tested.
2. Follow the lookup for the exact failing specifier. Compare the searched directories and selected conditions with the installed package. If no package exists, route to dependency provisioning. If runtime loading works but declaration resolution fails, inspect types and configuration. Retain only relevant, redacted trace lines.

If the library loads and the compiler still cannot find its declarations, diagnose which type entry was actually selected. Compare a successful runtime lookup with the compiler trace for the already installed version. Capture the first divergence rather than the last cascade of downstream errors.

## Worked example

A Phaser scene fails with TS2307. The runner can load Phaser but the compiler searches a different workspace. Correct the project selection and rerun type checking before touching the scene. A declaration stub alone cannot prove launch readiness.

## Acceptance check

Run one missing-package fixture and one installed-package fixture with a misdirected config. The diagnoses must differ. Require a successful real import and a separate packaged launch check.

## Reference

[TypeScript • traceResolution](https://www.typescriptlang.org/tsconfig/traceResolution.html)

Original theFactory guidance prepared 2026-12-21. The example and review criteria are local recommendations. See the [pack guide](README.md).
