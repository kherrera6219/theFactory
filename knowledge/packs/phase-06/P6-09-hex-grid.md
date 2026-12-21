# P6-09 · Use one coordinate convention for movement and selection

**Suggested agent IDs** 57, 42, 10

**Deliverable** Coordinate contract and path fixtures

## Quick guidance

Choose one authoritative hex grid representation and orientation. For axial coordinates q and r derive s = -q-r. On an unobstructed unit-cost grid the distance is the maximum absolute difference across q, r and s. Terrain costs and obstacles require separate pathfinding.

## How to apply it

Define six direction offsets in a fixed order for facing and flanking. Convert offset storage and screen coordinates only at named boundaries. Undo pan and zoom before picking, round in cube space and define deterministic edge ties.

## Worked example

From (0,0) to (2,-1) the cube difference is (2,-1,-1), so the distance is two. A blocked intermediate cell can alter the available route. Rendering an alternate mountain sprite must never alter adjacency.

## Acceptance check

Verify six distinct interior neighbors at distance one, reciprocal directions, clipped map borders, tile-center round trips and a weighted detour. Six successive 60-degree rotations return the original direction.

## References

- [Red Blob Games • Hexagonal grids](https://www.redblobgames.com/grids/hexagons/)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
