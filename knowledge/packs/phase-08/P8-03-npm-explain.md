# P8-03 · Find why two dependency versions are installed

**Suggested agent IDs** 39, 15, 08

**Deliverable** Dependency ancestry and change proposal

## Quick guidance

Use npm explain to trace an installed package back to its dependents. For duplicate versions, inspect each installed path and its version constraints. Distinguish a valid transitive requirement from an unintended direct dependency or workspace mismatch.

## How to apply it

1. Use a disposable replica with the same npm version, lockfile and install policy. Capture the dependency chain by package name. For multiple copies, request the particular installed directory and identify which parent owns each constraint.
2. Check peer requirements, optional dependencies and platform selection. Decide whether the owning direct package can change. Preserve the original lockfile for comparison. Require a new clean installation and behavior checks for any proposed resolution change.

Two copies of one dependency can also appear when the same version has different peer environments. Compare the full installed tree with the locked graph before proposing deduplication. An apparent duplicate is not sufficient evidence of a broken installation.

## Worked example

The editor accepts parser version 3 while an older exporter still requests version 2. Both copies are explainable. A forced override might make the export path fail even though startup succeeds.

## Acceptance check

Identify both parent chains. Show that editor and export fixtures still work after an approved upgrade. If the local tree is unavailable, record that limitation rather than inferring an installed layout.

## Reference

[npm v11 • npm explain](https://docs.npmjs.com/cli/v11/commands/npm-explain/)

Original theFactory guidance prepared 2026-12-21. The example and review criteria are local recommendations. See the [pack guide](README.md).
