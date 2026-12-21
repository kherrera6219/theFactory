# P9-14 · Audit missing localized resources in .NET deliveries

**Suggested agent IDs** 27, 53, 48

**Deliverable** Culture coverage and missing resource map

## Quick guidance

Inventory .NET neutral resources, culture-specific resource files and satellite assemblies. Map source resources to expected delivery paths and fallback behavior. A working default language can conceal a missing translation assembly.

## How to apply it

1. List promised cultures and inspect supplied .resx files, project settings and output manifests. Identify resource base names and neutral language settings. Distinguish a source-only checkout from an assembled deployment. Do not require built binaries inside every source archive.
2. Compare expected culture folders and satellite assembly identities with the provided package. Label absent, fallback-only and unverified translations separately. Check whether intentionally shared parent-culture resources satisfy the agreed coverage.

## Worked example

The main application and default labels are present. The package lacks the promised French resources assembly. A startup screenshot in the default language cannot demonstrate French coverage.

## Acceptance check

Inventory neutral, parent and regional variants. Identify an intentionally inherited label separately from an accidental fallback. Require an approved localized launch test before asserting coverage.

## Reference

[.NET • Packaging and deploying resources](https://learn.microsoft.com/en-us/dotnet/core/extensions/package-and-deploy-resources)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
