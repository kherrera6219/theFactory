# P6-18 · Keep Godot terrain visuals and collision aligned

**Suggested agent IDs** 57, 42

**Deliverable** Layer definitions and collision test map

## Quick guidance

Match Godot tile APIs to the installed engine version. Separate ground, overlays and collision responsibilities. Give movement rules one authoritative source. Verify terrain painting, navigation and physics independently after edits.

## How to apply it

For versions supporting TileMapLayer, document the tile set, grid orientation, layer transforms and collision ownership. Ensure required terrain transitions exist. Convert pointer and world positions to the correct layer space before resolving cells. Wait for engine updates before reading dependent state.

## Worked example

A decorative cliff overlay extends into a neighboring plain. The plain stays passable unless its own movement data says otherwise. Show the selected cell and collision overlay to compare the visible boundary with the rule.

## Acceptance check

Check a narrow passage, a map corner, a transform offset and one terrain edit. Confirm visual adjacency, allowed moves and collision results agree with the declared rules after reload.

## References

- [Godot • Using TileMaps](https://docs.godotengine.org/en/stable/tutorials/2d/using_tilemaps.html)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
