# P18-01 · Define the production launch boundary

**Suggested agent IDs** 02, 44, 55

**Deliverable** Edition-specific launch scope and dependency owners

## Quick guidance

Declare the release boundary before assembling a production readiness checklist. Record the user outcome, supported deployments, critical dependencies, expected demand, responsible teams and explicit exclusions. Use historic checklists as prompts and verify each item against the current deployment.

## How to apply it

Trace one user request through the deployed services and every required external handoff. Assign an owner and a fallback decision for each critical dependency. Separate mandatory functionality from optional enhancements. Document why any checklist item is inapplicable.

## Worked example

An offline edition supports local search but excludes remote enrichment. Readiness requires a successful local search with external connectivity unavailable. A remote embedding provider is no prerequisite for that edition.

## Acceptance check

A reviewer can identify what must work for each supported edition. An unavailable mandatory service prevents readiness for the affected edition even if a different edition works.

## Reference

[Google SRE • Launch coordination checklist](https://sre.google/sre-book/launch-checklist/)

Original theFactory guidance prepared 2026-12-21. Confirm local operating requirements and the [pack guide](README.md) before use.
