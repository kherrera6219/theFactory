# P5-08 · Reconcile SPDX license declarations with shipped components

**Suggested agent IDs** 08, 39, 07

**Deliverable** License evidence and exceptions register

## Quick guidance

Normalize declared license identifiers against a pinned SPDX License List. Preserve AND, OR, WITH and parentheses in license expressions. Separate a package declaration from license evidence and the organization’s distribution decision. Escalate ambiguous or conflicting records.

## How to apply it

1. Collect the exact package version, source location, license files, notices and package metadata. Record which components are redistributed and which are build-only. Never infer a license from a dependency name or a missing file.
2. Use a compatible expression parser. Keep the original declaration and evidence. Record custom terms without inventing a standard identifier. Route uncertain applicability, conflicting notices and selection between alternatives to the authorized reviewer.

## Worked example

A package declares MIT OR Apache-2.0. Preserve the choice in the inventory. A bundled subcomponent with separate terms receives its own entry. Do not rewrite the declaration as a requirement to satisfy both alternatives.

## Acceptance check

A reviewer can locate each original declaration, its supporting text and any unresolved decision. An unknown license cannot silently become an approved result.

## References

- [SPDX • License List](https://spdx.org/licenses/)

Original theFactory guidance prepared 2026-12-21. Check the applicable edition and the [pack review rules](README.md) before use.
