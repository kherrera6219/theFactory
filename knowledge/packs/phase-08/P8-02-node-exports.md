# P8-02 · Resolve a Node package that exists but cannot load

**Suggested agent IDs** 15, 39, 48

**Deliverable** Public entry and module-format matrix

## Quick guidance

When Node reports ERR_PACKAGE_PATH_NOT_EXPORTED, check the public package exports and selected import or require condition. File presence alone cannot establish an allowed subpath. Verify the actual runtime entry and module format independently from TypeScript.

## How to apply it

1. Capture Node version, package version, nearest package.json, module type and exact specifier. Read the resolved package metadata from the approved workspace. Check the public entry points and condition order used by the target environment.
2. Compare the development bundler with the delivery runtime. Prefer a documented public entry. If the required API is absent, review a compatible package version or adapter. Do not patch private dependency files or rely on absolute paths into an installation.

**Visible file, failed load.** If Node refuses to require a file under node_modules, distinguish a missing file from a package path that exists but is private. Check whether the caller is using a documented path before reinstalling anything.

## Worked example

A renderer imports an internal file that existed in a previous release. A maintained public entry exposes the same capability. Change the import, verify its export shape and record compatibility with each supported host.

## Acceptance check

Exercise the shipped module format in a clean runner. If both import and require are supported, test each. Report an excluded subpath separately from an absent package.

## Reference

[Node.js • Packages](https://nodejs.org/api/packages.html)

Original theFactory guidance prepared 2026-12-21. The example and review criteria are local recommendations. See the [pack guide](README.md).
