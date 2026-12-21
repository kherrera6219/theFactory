# P28-03 · Choose a least-cost route over mixed terrain

**Suggested agent IDs** 57, 49, 10

**Deliverable** Weighted path comparison with expansion counts

## Quick guidance

Compare Dijkstra against A* on weighted paths. Keep the heuristic admissible as movement costs change and distinguish route cost from search effort.

## Decision matrix

Compare algorithms on the same movement graph with strictly positive entry costs. Dijkstra needs no estimate and provides a reference optimum. A* can reduce expansions for a single destination when its estimate never exceeds remaining cost. For four-way travel, Manhattan distance times the lowest legal step cost is a candidate bound. Revisit it after adding shortcuts.

## Worked example

The direct route enters two swamp cells costing four points each and then a one-point goal. A five-step road costs one point per step. Choose A* for repeated previews if it consistently returns five with fewer expanded nodes. Keep Dijkstra for this small board if the estimate adds overhead without measurable savings.

## Acceptance check

Record cost, expanded nodes and queue tie order for both searches. Add a one-point ferry across four cells. Detect that the old estimate overstates the remaining cost at the dock and disable or revise it before replay.

## Reference

[Red Blob Games A* implementation](https://www.redblobgames.com/pathfinding/a-star/implementation.html)
