# P6-10 · Prevent seams and inconsistent mountain lighting

**Suggested agent IDs** 57, 42

**Deliverable** Terrain adjacency atlas and transform allowlist

## Quick guidance

Use terrain edge or corner labels to select compatible artwork before choosing variants. Preserve intentional directional features such as lighting, ridgelines and shadows. Restrict rotation and mirroring per asset. Keep terrain rules independent of sprite choice.

## How to apply it

Inventory the visible joins and permitted transforms. Build sample maps for isolated peaks, straight ridges, bends, junctions, coastlines and edges. Select a deterministic variant from compatible candidates using the map seed and cell. Flag missing combinations.

If mountain tiles face different directions after automatic variation, inspect the transform flags and the source tiles separately. Disable transforms on a test copy. If ridges still disagree, compare the painted silhouettes and light direction within the variant set.

## Worked example

A northwest-lit mountain rotated to fill a missing transition puts its shadow on the wrong side. Use an authored bend with matching lighting. For a hex grid define six-neighbor compatibility in the game and verify the editor supports the chosen topology.

## Acceptance check

Redraw the same map twice and compare tile IDs. Inspect seams at multiple zoom levels and verify a cosmetic variant changes neither movement cost nor cover.

## References

- [Tiled • Terrain sets](https://doc.mapeditor.org/en/stable/manual/terrain/)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
