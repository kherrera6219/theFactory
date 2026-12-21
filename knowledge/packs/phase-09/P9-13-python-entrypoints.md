# P9-13 · Map Python console commands and plugin entry points

**Suggested agent IDs** 14, 39, 59

**Deliverable** Command and plugin entry-point inventory

## Quick guidance

Recover Python command names and plugin registrations from entry point metadata. Map each group and name to its module and optional object reference. Separate an installed console script from a package module, a standalone file and a plugin loaded by another application.

## How to apply it

1. Compare supplied pyproject declarations, distribution metadata and package roots. Identify source layouts such as src/ and resolve module names without importing them. Dynamic declarations or generated metadata require additional evidence.
2. Record the distribution identity, command name, resolved callable and host application for each plugin group. Distinguish absent source from a dependency supplied by another distribution. Never run setup scripts or load plugins to discover their behavior.

## Worked example

The command ledger-preview maps to reports.cli:main. There is no ledger-preview.py file. The entry point is still plausible when reports/cli.py defines main under the declared package root.

## Acceptance check

A renamed console command resolves to the expected source. A plugin requiring an absent distribution is marked external. Competing registrations remain unresolved until the host selection rule is known.

## Reference

[Python Packaging • Entry points specification](https://packaging.python.org/en/latest/specifications/entry-points/)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
