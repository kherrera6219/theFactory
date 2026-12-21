# P8-04 · Check what an npm package actually ships

**Suggested agent IDs** 11, 15, 39

**Deliverable** Expected and actual package inventory

## A published archive lacks a local declaration

Compare the intended npm release inventory with the actual tarball. Inspect entry points, declarations, assets and exclusion rules. Validate a clean consumer using only the packaged artifact. Keep publication separate from this local inspection.

## How to apply it

1. For a local package in a controlled workspace, inspect the version-matched npm pack dry-run file list using the approved lifecycle-script policy. Review the package root, files allowlist, ignore patterns and generated output. A preview that skips generation may differ from the release build.
2. Inspect the final archive from the authorized build. Resolve every declared runtime and type entry from a clean consumer with no access to sibling source folders. Compare required and prohibited paths. Keep the archive digest with the evidence.

A declaration generated locally can be missing from the published archive even when the ignore file looks correct. Check whether the package allowlist includes declaration extensions and whether generation happened before packing.

**Will the release ship all required files?** A README can be present while a templates folder is omitted. Render one template from the unpacked package in a temporary consumer before deciding to publish.

## Worked example

A workspace package compiles because another project reads source directly. Its tarball includes dist/index.js but omits the declaration file promised by the types field. Correct the packaging selection and test the rebuilt archive.

When a declaration exists locally but is missing after installation, compare the packed file list with the published archive for that exact version. Install only that archive in an isolated consumer. Distinguish a missing file from a present file hidden by the export map.

## Acceptance check

A missing entry and an unintended local configuration file both fail review. A corrected package passes import and type checks in the clean consumer without uploading anything.

## Reference

[npm v11 • npm pack](https://docs.npmjs.com/cli/v11/commands/npm-pack/)

Original theFactory guidance prepared 2026-12-21. The example and review criteria are local recommendations. See the [pack guide](README.md).
