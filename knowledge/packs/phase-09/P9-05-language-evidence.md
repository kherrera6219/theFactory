# P9-05 · Classify mixed-language repositories by build target

**Suggested agent IDs** 61, 62, 46

**Deliverable** Target-to-language confidence matrix

## Quick guidance

Use language detection as a discovery hint. Classify source, generated files, vendor trees, documentation and data separately. Tie language claims to an executable target or workflow. Preserve uncertain file types and conflicting evidence instead of forcing one repository-wide language.

## How to apply it

1. Record filename patterns, content markers, shebangs, repository attributes and build references. Avoid using extension counts alone. Rank evidence from the actual build configuration above a mixed repository’s aggregate language share.
2. For each target distinguish confirmed, likely and unresolved language or dialect. Explain exclusions and manually inspect ambiguous or extensionless files referenced by jobs. Record generated outputs separately so their volume cannot hide the maintained inputs.

## Worked example

A JavaScript dashboard dominates the source archive. A short COBOL job produces its daily balances. Inventory both targets and the data handoff before deciding which specialist owns the requested change.

## Acceptance check

Find the small batch producer despite a large vendor tree. Ambiguous files remain labeled with evidence and next questions. Percentages alone never trigger a port.

## Reference

[GitHub Linguist • Language detection](https://github.com/github-linguist/linguist/blob/main/docs/how-linguist-works.md)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
