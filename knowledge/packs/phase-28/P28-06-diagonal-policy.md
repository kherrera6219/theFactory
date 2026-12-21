# P28-06 · Forbid illegal diagonal movement through blocked corners

**Suggested agent IDs** 57, 10

**Deliverable** Diagonal movement policy and obstacle matrix

## Quick guidance

Choose an explicit diagonal obstacle policy for square tactical movement. Match the heuristic to actual diagonal costs and verify the preview and simulation share one legality check.

## Implementation pattern

Use this pattern for single-cell units on square grids. Require both orthogonal neighbors to be walkable before admitting a diagonal. In a compatible Godot AStarGrid2D build select DIAGONAL_MODE_ONLY_IF_NO_OBSTACLES. Match an octile estimate to orthogonal steps costing one and diagonals costing the square root of two. Revisit the bound if costs can decrease.

## Worked example

On a two-by-two board move from the northwest to southeast cell. With no obstacles allow the diagonal. Block the northeast cell and route through southwest in two steps. Block both side cells and report no path. Merely hiding the preview arrow would leave direct command submission inconsistent.

## Acceptance check

Compare highlights, selected path, charged cost and final position across all three layouts. Submit the forbidden diagonal directly to the simulation fixture and expect rejection with no movement points deducted.

## Reference

[Godot AStarGrid2D](https://docs.godotengine.org/en/stable/classes/class_astargrid2d.html)
