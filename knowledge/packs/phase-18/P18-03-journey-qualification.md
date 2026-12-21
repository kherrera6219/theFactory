# P18-03 · Qualify the whole service journey before going live

**Suggested agent IDs** 01, 10, 60

**Deliverable** End-to-end qualification record

## Quick guidance

Trace a user need from initial access through the final downstream outcome. Include cross-team transfers, offline steps, re-entry and failure recovery. A component-level success needs separate evidence that the user can finish the whole journey.

## How to apply it

Choose a representative persona with ordinary permissions. Identify the final observable result and every service boundary. Run a synthetic task in a release-like environment and confirm the recipient can use the produced result. Repeat with one interruption.

## Worked example

An analyst imports a repository, reviews findings and exports a report. The exporter says success, but the reviewer cannot open the report in the supported viewer. Record a failed journey despite successful extraction and generation.

## Acceptance check

Verify completion from the recipient’s perspective. After interruption, the user can determine whether the task finished and recover without duplicate delivery. Label mocked boundaries explicitly.

## Reference

[GOV.UK • How the live phase works](https://www.gov.uk/service-manual/agile-delivery/how-the-live-phase-works)

Original theFactory guidance prepared 2026-12-21. Confirm local operating requirements and the [pack guide](README.md) before use.
