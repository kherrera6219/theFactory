# P6-17 · Assign Godot match state and scene ownership

**Suggested agent IDs** 57, 44, 49

**Deliverable** Scene ownership and signal inventory

## Quick guidance

In Godot, decide which scene owns match state, which nodes display it and which objects persist across scene transitions. Keep reusable children independent of arbitrary tree paths. Define the lifetime of signals, timers and global services.

## How to apply it

Pin the engine version. Pass dependencies from a parent and use named events for outcomes. Avoid storing per-match state in an autoload without explicit reset behavior. Observe how nodes are removed, freed and recreated. Account for persistent subscribers during cleanup.

When scene changes duplicate signals after restarting, count emissions at the source and invocations at the receiver separately. One emission and two callbacks suggest a listener lifecycle issue. Two emissions suggest multiple active producers.

## Worked example

A combat panel observes a long-lived turn service. Closing the panel only hides it. Reopening creates another observer. Reuse the existing panel or release the old subscription at the defined lifecycle boundary.

## Acceptance check

Restart twice and verify one callback per event, one active turn clock and fresh match state. Persistent preferences should survive while stale unit references disappear.

## References

- [Godot • Scene organization](https://docs.godotengine.org/en/stable/tutorials/best_practices/scene_organization.html)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
