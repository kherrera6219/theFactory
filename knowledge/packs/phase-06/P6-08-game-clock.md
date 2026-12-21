# P6-08 · Keep simulation independent of rendering speed

**Suggested agent IDs** 15, 57, 49

**Deliverable** Clock policy and replay trace

## Quick guidance

Separate game state advancement from rendering. For continuous movement use elapsed time with an explicit stepping policy. For turn-based rules process each accepted command once. Define pause, resume and long-frame behavior independently from visual animation.

## How to apply it

Use a monotonic time source. For fixed updates accumulate elapsed time and cap recovery work per frame. Decide what happens to excess elapsed time. Reset the clock on resume when paused time should not count. Keep presentation interpolation out of authoritative state.

## Worked example

A combat animation runs under 30 and 120 frame-per-second schedules. Apply damage once when resolving the command and animate the recorded result. A hidden window must not accumulate extra turns.

## Acceptance check

Replay the same seed and command sequence at different render rates and across a pause. Compare turn number, health and final position. Record visual timing separately.

## References

- [MDN • Anatomy of a video game](https://developer.mozilla.org/en-US/docs/Games/Anatomy)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
