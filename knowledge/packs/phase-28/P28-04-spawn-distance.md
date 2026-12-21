# P28-04 · Detect unfair deployment zones with distance fields

**Suggested agent IDs** 57, 40, 10

**Deliverable** Opening distance fairness scorecard

## Quick guidance

Evaluate uniform-cost deployment fairness using separate camp distances and a multi-source nearest-camp field. Record unreachable objectives separately from distance imbalance.

## Quality scorecard

The level designer owns the opening fairness decision. Use a uniform-cost board and the same movement rules for both camps. Run breadth-first search from each side independently. Then start a combined search from both camps and compare nearest distances against the minimum of the two individual fields. Record ties explicitly. Exclude cosmetic landmarks and weighted terrain from this particular check.

## Worked example

At Glass Pass the trial threshold permits a one-step difference to each required beacon. The east camp reaches the beacon in three steps and the west camp in five. The nearest field reports three, concealing the two-step advantage. Mark the layout for revision even if both armies can finish the scenario.

## Acceptance check

Retain the seed, per-camp distances and unreachable-cell mask. Fail any beacon unreachable by either side. Swap camp assignments and verify the advantage changes owner while its magnitude remains unchanged.

## Reference

[Red Blob Games Multi-source Breadth First Search](https://www.redblobgames.com/pathfinding/distance-to-any/)
