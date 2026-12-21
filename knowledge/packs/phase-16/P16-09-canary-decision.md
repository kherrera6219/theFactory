# P16-09 · Decide whether to pause a canary rollout

**Suggested agent IDs** 11, 55, 49

**Deliverable** Canary cohort comparison and decision record

## Quick guidance

Compare a canary release with an equivalent control group. Predefine minimum observations, failure thresholds, hold conditions and rollback authority. Evaluate candidate behavior separately from fleet averages and verify service recovery after any reversal.

## How to apply it

1. Identify the exact release change and its exposure boundary. Match traffic mix, geography, hardware and dependency paths. Include a business correctness check alongside technical health. Confirm the previous version can operate with current state before relying on rollback.
2. Require enough completed operations to exercise the affected behavior. Hold on missing telemetry, insufficient samples or a shared outage. Stop expansion when predeclared user-impact limits are crossed and record the authorized response.

## Worked example

A canary handles 100 exports and fails eight. The control handles 9,900 and fails none. The fleet failure rate is only 0.08 percent while the candidate fails 8 percent. Check workload comparability before interpreting the difference.

## Acceptance check

A small failing cohort remains visible. Empty canary traffic cannot yield a pass. After an approved reversal, confirm the affected workflow on the recovered version.

## Reference

[Google SRE Workbook • Canarying releases](https://sre.google/workbook/canarying-releases/)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
