# P28-20 · Restore generator state at a tactical replay checkpoint

**Suggested agent IDs** 57, 41, 10

**Deliverable** Checkpoint state inventory and replay comparison

## Quick guidance

Resume a seeded match by restoring the captured state of each gameplay generator on a compatible engine revision. Isolate visual randomness from terrain and combat outcomes.

## Implementation pattern

Apply this pattern when an exact mid-match replay is required. Assign separate generators to terrain, combat and cosmetic effects. Pin engine revision, rules, map parameters and command order. At a completed turn boundary capture each required stream’s own state, the board and the next command index. In Godot restore the seed first and then the captured generator state.

## Worked example

At turn six a storm has consumed three terrain draws and combat has consumed eleven. Restoring only the initial seeds would restart both sequences. Disable sparks and restore the gameplay streams into a clean match. Resume with the recorded turn-seven command without redrawing the opening board.

## Acceptance check

Compare combat rolls, changed terrain cells and eventual winner with a full replay from turn one. Report the first differing command. Reject an unsupported state format or engine version unless an approved compatibility conversion exists.

## Reference

[Godot RandomNumberGenerator](https://docs.godotengine.org/en/stable/classes/class_randomnumbergenerator.html)
