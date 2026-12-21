# P28-07 · Blend terrain boundaries without visual seams

**Suggested agent IDs** 42, 57, 49

**Deliverable** Shoreline seam captures and mask checks

## Quick guidance

Anchor shoreline blends in a shared coordinate space. Distinguish local texture repetition from world-aligned mask sampling and verify seam continuity without altering terrain IDs.

## Implementation pattern

Use world coordinates for a shoreline that must continue across independently drawn chunks. Require a common world origin, consistent scale and explicit alpha convention. In a CanvasItem shader derive the mask coordinates from the transformed vertex position and interpolate them into the fragment stage. Keep local sprite UVs for details intended to restart within each tile.

## Worked example

Two adjacent meadow chunks share a river. Paint a narrow foam band from a common distance mask, with samples available beyond each chunk boundary. Local UVs starting at zero in both chunks would repeat the beginning of the river. A screen-space mask would slide when the camera pans.

## Acceptance check

Compare mask alpha at matching shared-edge positions under integer and fractional zoom. Record paired screenshots and the chosen precision tolerance. Toggle blending off and verify identical terrain IDs, unit reachability and movement costs.

## Reference

[Godot CanvasItem shaders](https://docs.godotengine.org/en/stable/tutorials/shaders/shader_reference/canvas_item_shader.html)
