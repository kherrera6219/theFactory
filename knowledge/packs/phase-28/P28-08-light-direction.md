# P28-08 · Preserve a fixed world light across camera turns

**Suggested agent IDs** 42, 57, 49

**Deliverable** Lighting isolation captures and owner decision

## Quick guidance

Diagnose rotating shadows by isolating baked artwork, runtime light direction and camera transforms. Compare world-space vectors across viewpoints before changing individual sprites.

## Troubleshooting tree

A stationary watchtower casts a second shadow after a camera turn. Freeze animation and sun controls. Disable runtime lighting in a disposable scene. If a directional shadow remains painted into the sprite, send the neutral-art decision to the artist. If it vanishes, inspect whether the light inherits a camera transform. The rendering engineer owns that branch.

## Worked example

Illuminate a tower and a gate with one fixed directional light. Choose a southeast shadow in world coordinates. Rotate the camera 90 degrees without moving the map. Convert the observed base-to-shadow vectors back through the inverse camera transform. A visually unchanged screen direction can indicate an incorrect world direction.

## Acceptance check

Retain paired lit and unlit screenshots, camera transforms and reconstructed vectors for both landmarks. Stop when each casts one intended shadow and angular error is within the declared art tolerance. Recheck mirrored artwork separately.

## Reference

[Godot 2D lights and shadows](https://docs.godotengine.org/en/stable/tutorials/2d/2d_lights_and_shadows.html)
