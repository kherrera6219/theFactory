# P27-12 · Audit crowded icon targets and spacing exceptions

**Suggested agent IDs** 52, 42, 58

**Deliverable** Toolbar target geometry scorecard

## Quick guidance

Measure crowded icon hit regions and evaluate WCAG target size spacing exceptions separately from glyph dimensions.

## Quality scorecard

The interaction lead measures actual clickable rectangles in CSS pixels at both densities. For each target smaller than 24 by 24, check applicable exceptions. For spacing, center a 24 CSS pixel diameter circle on each undersized bounding box. Check against every other target and circles for other undersized targets.

Exclude decorative glyphs inside the same button from separate counting. Record the basis for any equivalent control or inline exception.

## Worked example

A compact toolbar has two 16 px icons inside 20 px square buttons spaced 22 px center to center. Their circles overlap, so spacing fails. At comfortable density, the same glyphs sit inside 32 px square buttons. Enlarge compact hit regions to 24 px square and separate them without overlap.

## Acceptance check

Store measured overlays and exception notes. Try adjacent Save and Archive actions with touch and mouse on disposable records. Require qualifying dimensions or justified exceptions for each action and investigate any wrong activation before approval.

## Reference

[W3C WCAG 2.2 Understanding Target Size Minimum](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html)
