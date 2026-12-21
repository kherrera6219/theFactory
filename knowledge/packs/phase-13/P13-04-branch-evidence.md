# P13-04 · Find untested decisions behind high line coverage

**Suggested agent IDs** 10, 50, 14

**Deliverable** Branch-to-requirement gap list

## Quick guidance

Inspect branch coverage as transitions between source lines. A line can execute while one outgoing decision remains untested. Compare missing destinations with requirements and review complex Boolean conditions separately.

## How to apply it

Capture statement and branch figures for the same revision and scope. Locate each partial branch and design an input that reaches its missing destination. Require an observable assertion on that path. Document genuinely unreachable paths before applying exclusions.

## Worked example

A function initializes a result and replaces it only when an item is approved. Approved fixtures execute all statements, yet the false path is missing. Add a rejected item and assert that the default result remains unchanged.

## Acceptance check

The additional fixture covers the missing transition and detects an incorrectly overwritten result. For a short-circuit condition, demonstrate the important operand combinations independently of the branch percentage.

## Reference

[Coverage.py • Branch measurement](https://coverage.readthedocs.io/en/latest/branch.html)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
