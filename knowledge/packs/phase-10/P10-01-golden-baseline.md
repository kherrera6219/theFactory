# P10-01 · Freeze a trustworthy golden output before porting

**Suggested agent IDs** 46, 10, 41

**Deliverable** Reviewed baseline receipt

## Quick guidance

Capture golden outputs from a known source revision and an authorized synthetic fixture before translating behavior. Check repeatability and review the expected result independently. Never refresh a baseline simply because the replacement differs.

## How to apply it

1. Record source identity, fixture digest, run settings and observable channels. Repeat from clean starting state. Investigate changing values before declaring any field irrelevant. Preserve the raw capture alongside a versioned comparison rule.
2. Give the expected output a reviewer and case ID. If the original cannot run, document any historical sample and its limitations. Label unsupported behavior unverified. A candidate-generated snapshot cannot independently establish source parity.

## Worked example

Two invoice previews contain different generation timestamps but identical invoice dates. The analyst allows the generation field to vary. Keep the invoice date under exact comparison.

## Acceptance check

A changed invoice date fails. A new generation timestamp passes only under the named rule. Replacing a reference requires a separate decision.

## Reference

[Jest • Snapshot testing](https://jestjs.io/docs/snapshot-testing)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
