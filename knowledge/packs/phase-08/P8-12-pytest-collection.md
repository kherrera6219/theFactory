# P8-12 · Detect missing tests before treating a suite as green

**Suggested agent IDs** 10, 14, 41

**Deliverable** Collection inventory and coverage reconciliation

## Quick guidance

Use pytest collection output to verify which tests the runner discovered. Compare expected node IDs, parametrized cases, configuration and selection filters before interpreting a passing run. Separate collection failures, deselection, skips and execution results.

## How to apply it

1. Capture working directory, interpreter, invocation style, plugins, paths, markers and configuration. In the approved runner, capture pytest --collect-only -q using the same selection settings as the real run. Collection can import project code, so keep it isolated.
2. Compare with a versioned expected inventory. Review changed node IDs and removed parametrizations. Require an explanation for missing coverage and run the tests separately. Record collection errors and zero selected tests distinctly from successful behavioral checks.

When pytest discovers fewer cases after a repair, compare how many items it could collect before and after the patch using identical options. Check ignored directories and configuration changes even if the command passed.

## Worked example

A test file is renamed outside the configured pattern. Forty tests still pass while the eight migration cases disappear. Compare the expected IDs, restore discovery and repeat the actual tests.

## Acceptance check

Detect a renamed file, a filter excluding one required case and an import failure. The release gate cannot pass solely because the remaining subset ran successfully.

## Reference

[pytest • Invocation and usage](https://docs.pytest.org/en/stable/how-to/usage.html)

Original theFactory guidance prepared 2026-12-21. The example and review criteria are local recommendations. See the [pack guide](README.md).
