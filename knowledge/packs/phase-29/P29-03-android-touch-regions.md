# P29-03 · Resolve small or overlapping Android touch targets

**Suggested agent IDs** 58, 52, 42

**Deliverable** Android hit-region measurement sheet with boundary tap outcomes

## Quick guidance

Measure Android interactive bounds independently of icon artwork. Verify small adjacent actions with center, edge and gap taps at several display densities.

## Acceptance criteria library

An accessibility tester opens a toolbar containing two compact icons. Inspect actual hit regions after layout, including any delegated touch handling. Use at least 48 by 48 density-independent pixels per action as the review target. Measure in dp and record screen density. Expand padding or redistribute controls if enlarged targets overlap.

## Worked example

A 24 dp bookmark and a 24 dp share icon each receive 12 dp of padding per side. Place an 8 dp inactive gap between the resulting 48 dp squares. At vertical center, tap one dp inside either facing edge, then halfway through the gap. Expect Bookmark, Share and no action respectively.

## Acceptance check

Repeat with large display scaling and a narrow screen. Save bounds overlays and callback counts for each tap. Reject any coordinate triggering both handlers or a larger invisible target that steals taps from a neighboring control.

## Reference

[Android touch target size](https://support.google.com/accessibility/android/answer/7101858?hl=en)
