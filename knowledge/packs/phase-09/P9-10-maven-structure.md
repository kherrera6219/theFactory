# P9-10 · Separate Maven parents from reactor modules

**Suggested agent IDs** 26, 39, 46

**Deliverable** Reactor graph and parent resolution inventory

## Quick guidance

Distinguish Maven aggregation from inheritance. Inventory root and child POMs, declared modules, parent coordinates, relative paths and active profile assumptions. A module listed in a reactor can inherit settings from an entirely different parent.

## How to apply it

1. Read module paths relative to the declaring POM. Map each project’s group, artifact and version, retaining unresolved property references. Record parent declarations and whether an eligible local parent is actually present.
2. Identify dependencies and plugins governed by missing parent or profile data. Keep managed versions separate from actual dependencies. Avoid resolving external artifacts or running project plugins during static discovery.

## Worked example

The root POM lists reports as a module. Reports inherits a company parent absent from the archive. The module is present but its compiler and plugin settings remain unverified.

## Acceptance check

A missing child directory and an unavailable parent POM are different blockers. A profile-dependent module remains conditional until the original profile is confirmed.

## Reference

[Apache Maven • Introduction to the POM](https://maven.apache.org/guides/introduction/introduction-to-the-pom.html)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
