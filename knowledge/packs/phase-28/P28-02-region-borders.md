# P28-02 · Derive strategic regions from Voronoi neighbors

**Suggested agent IDs** 57, 44

**Deliverable** Region adjacency graph and miniature crossing fixture

## Quick guidance

Derive strategic neighbors from clipped Voronoi polygon edges. Admit crossings only across a shared boundary of positive length, then verify the objective is reachable.

## Reference architecture

The map generator owns sites and clipped polygons. The topology builder converts shared edges into undirected region pairs. The tactics layer receives stable region IDs and permitted crossing costs. Roundoff handling belongs in the geometry adapter. Declare a world-unit tolerance and flag uncertain slivers for review. Do not infer movement links from centroid proximity because nearby regions may have no shared border.

## Worked example

Place four sites at the centers of equal quadrants of a rectangular island. Label quadrants clockwise A through D starting northwest. The central intersection touches all four polygons. A can cross into B or D. A and C meet only at a point, so reaching C requires two moves.

## Acceptance check

Expect four undirected edges and matching reverse neighbors. Shuffle the input site order while retaining IDs. Verify the same graph, the two-step objective distance and explicit rejection of any isolated required region.

## Reference

[Red Blob Games Voronoi maps tutorial](https://www.redblobgames.com/x/2022-voronoi-maps-tutorial/)
