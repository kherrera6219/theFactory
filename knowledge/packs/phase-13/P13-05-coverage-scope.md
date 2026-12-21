# P13-05 · Explain a coverage jump when an untested package disappears

**Suggested agent IDs** 10, 50, 41

**Deliverable** Coverage denominator comparison

## Quick guidance

Reconcile coverage source scope with the shipped module inventory. Compare measured files, executable statements, omissions and exclusions before interpreting a percentage change. Include modules that never execute where tooling supports discovery.

## How to apply it

Pin measurement and report options separately. Compare source roots, include and omit patterns, path mapping, generated files and tool version across runs. Look for eligible modules absent from the report and document any approved exclusion.

## Worked example

A suite covers 80 of 100 executable statements. An untested 20-statement module disappears from reporting, raising coverage to 80 of 80 without exercising new behavior. Restore the intended scope before assessing progress.

## Acceptance check

An intentionally omitted required module triggers a discrepancy. Matching numerator and denominator definitions are visible for both runs. Report unresolved scope differences before applying thresholds.

## Reference

[Coverage.py • Specifying source files](https://coverage.readthedocs.io/en/latest/source.html)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
