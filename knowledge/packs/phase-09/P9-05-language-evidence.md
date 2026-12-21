# P9-05 · Classify mixed-language repositories by build target

**Suggested agent IDs** 61, 62, 46

**Deliverable** Target-to-language confidence matrix

## Which projects actually ship from a mixed-language archive?

To identify which projects ship in a mixed-language archive, trace release manifests, executable targets and scheduled jobs to their source files. Language percentages can hide a small batch program. Separate samples, third-party code and generated outputs. Preserve uncertainty where deployment evidence is missing.

## How to apply it

1. Record filename patterns, content markers, shebangs, repository attributes and build references. Avoid using extension counts alone. Rank evidence from the actual build configuration above a mixed repository’s aggregate language share.
2. For each target distinguish confirmed, likely and unresolved language or dialect. Explain exclusions and manually inspect ambiguous or extensionless files referenced by jobs. Record generated outputs separately so their volume cannot hide the maintained inputs.

## Worked example

A JavaScript dashboard dominates the source archive. A short COBOL job produces its daily balances. Inventory both targets and the data handoff before deciding which specialist owns the requested change.

An archive containing three languages may ship only one application and a small batch job. Trace release scripts, manifests and startup commands back to each executable. List sample projects and build tools separately. If release instructions are absent, report candidate targets and confidence rather than guessing from file counts.

## Acceptance check

Find the small batch producer despite a large vendor tree. Ambiguous files remain labeled with evidence and next questions. Percentages alone never trigger a port.

## Reference

[GitHub Linguist • Language detection](https://github.com/github-linguist/linguist/blob/main/docs/how-linguist-works.md)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
