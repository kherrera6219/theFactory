# P9-11 · Recover inherited MSBuild configuration

**Suggested agent IDs** 27, 48, 46

**Deliverable** Project import chain and missing property inventory

## Quick guidance

Inventory MSBuild project imports and ancestor Directory.Build.props and Directory.Build.targets files. Preserve directory relationships. Identify missing shared defaults, conditional imports and toolchain assumptions before treating a copied project folder as a complete solution.

## How to apply it

1. Start from each project’s actual directory. Trace the ancestor search and explicit imports for the supplied root. Record property overrides and configuration or platform conditions. Do not assume the solution location controls every project’s import scope.
2. Separate early property defaults from late targets. Check whether nested files explicitly chain to outer ones. Record where a parent directory falls outside the approved snapshot. Use static inspection only, since project evaluation may depend on external build logic.

## Worked example

A .csproj copied without its repository root lacks a common framework setting. Compare the original folder layout and request the missing properties file rather than selecting a new framework by guesswork.

## Acceptance check

Two nested projects can have different nearest defaults. An unresolved ancestor remains an explicit blocker. A local machine’s unrelated parent file must never silently supply the missing setting.

## Reference

[Microsoft • Customize the build by folder](https://learn.microsoft.com/en-us/visualstudio/msbuild/customize-by-directory)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
