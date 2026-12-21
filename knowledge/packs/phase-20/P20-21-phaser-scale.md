# P20-21 · Align Phaser canvas scaling with pointer selection

**Suggested agent IDs** 57, 15, 42

**Deliverable** Implementation pattern for Phaser Scale Manager

## Quick guidance

For Phaser 4, choose whether the Scale Manager preserves a fixed logical playfield or changes its dimensions with the parent. Keep canvas display size, camera transforms and pointer conversion in one coordinated policy.

## Implementation pattern

Pick a Phaser Scale Manager sizing policy and verify edge hit tests after a container resize.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Use FIT for a fixed logical field with possible bars or RESIZE when the game adapts its playable dimensions. Record parent bounds and scale events. Test the engine-provided pointer coordinates before applying camera conversion. |
| Counterexample | Applying an extra CSS scale or dividing an already translated pointer by the display scale again can shift hit targets. An unchanged camera after a resize can also produce misleading offsets. |

## Worked example

Place labeled markers at the center and four corners of a test board. Resize the parent from wide to tall. Select each marker and an area outside the playable rectangle.

## Acceptance check

Verify the correct logical target under each aspect ratio and camera zoom. A tap in a letterbox area must not select a unit. Preserve the current turn through resize.

## Reference

[Phaser Scale Manager](https://docs.phaser.io/phaser/concepts/scale-manager)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
