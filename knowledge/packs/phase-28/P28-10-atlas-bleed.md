# P28-10 · Diagnose texture atlas bleeding at fractional zoom

**Suggested agent IDs** 42, 57, 49

**Deliverable** Atlas edge diagnosis and pivot report

## Quick guidance

Separate bad atlas rectangles, filtering bleed and pivot drift. Compare high-contrast neighbors across zoom levels before changing camera or animation code.

## Troubleshooting tree

Place a white pennant beside a magenta atlas frame. Freeze animation. If magenta appears at native resolution under nearest sampling, inspect frame dimensions, region offsets and trimming metadata with the asset exporter owner. If only interpolated views bleed, ask the rendering owner to inspect filtering, margins and edge padding. Keep the pivot marker visible throughout.

## Worked example

Compare one frame at 1×, 1.25× and 2×. Test AtlasTexture filter clipping separately from an atlas rebuilt with extruded edges. If the fringe disappears but the pennant jumps between frames, compare trimmed origins against the same pole attachment point. Do not disguise alignment errors by enlarging the region.

## Acceptance check

Retain cropped edge pixels, filter settings and attachment coordinates. Stop when no neighbor pixels appear in the approved views and the pole anchor remains within the art team’s pixel tolerance throughout playback.

## Reference

[Godot AtlasTexture](https://docs.godotengine.org/en/stable/classes/class_atlastexture.html)
