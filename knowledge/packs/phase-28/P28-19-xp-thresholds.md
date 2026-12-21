# P28-19 · Shape progression thresholds without granting duplicate levels

**Suggested agent IDs** 57, 01, 10

**Deliverable** Progression curve and reward boundary sheet

## Quick guidance

Convert a designer curve into a monotonic table of integer experience thresholds. Award each crossed level once and retain an auditable unlock history through reload.

## Engineering template

The progression designer supplies curve revision, input domain, sample positions, rounding policy, cumulative thresholds, level cap, reward identity and unlock effects. Review after curve edits, reward changes or save migrations. Validate the rounded table for strictly increasing thresholds before publishing it. Interpolation between rising control points can still introduce unintended dips.

## Worked example

Sample cumulative experience for levels two and three at 99.6 and 249.7. Round each to the nearest integer with halves rounded upward to obtain 100 and 250. A scout at 90 gains 170 from one objective. The total becomes 260, crossing both thresholds. Record one unlock for each newly earned level.

## Acceptance check

Check 99, 100, 101, 249, 250 and 251 independently. Reload after the large reward and replay its event ID. Experience must remain 260 with exactly two corresponding unlock receipts.

## Reference

[Godot Curve](https://docs.godotengine.org/en/stable/classes/class_curve.html)
