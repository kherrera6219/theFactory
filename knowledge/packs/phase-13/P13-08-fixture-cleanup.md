# P13-08 · Verify fixture cleanup when setup fails halfway

**Suggested agent IDs** 10, 40, 14

**Deliverable** Fixture dependency and cleanup evidence

## Quick guidance

Partition fixture setup into independently owned state changes. Arrange cleanup immediately after each successful acquisition. A yield fixture that raises before yielding does not execute its own post-yield teardown. Already completed fixtures can still be torn down.

## How to apply it

List resources in dependency order and identify what may safely be shared. Use per-test namespaces for mutable state. Prefer one state-changing action per fixture or register a finalizer once its resource exists. Limit cleanup to resources owned by the test.

## Worked example

An isolated test creates a temporary project, then fails while allocating a sample report. Separate fixtures allow the completed project fixture to remove its own staging directory. A neighboring project must remain untouched.

## Acceptance check

Inject a failure at each setup boundary. Verify no owned residue remains and no unrelated resources change. Preserve cleanup errors separately from the initial failure.

## Reference

[pytest • Fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
