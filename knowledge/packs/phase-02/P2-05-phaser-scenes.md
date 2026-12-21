# P2-05 · Verify Phaser startup and scene restarts

**Suggested agent IDs** 15, 57, 39, 41

**Deliverable** Scene lifecycle and restart test record

## Quick guidance

Match Phaser examples to the installed major version. Verify offline package resolution, scene registration, asset loading and input ownership. Exercise scene restart and wake independently. A typecheck using declarations alone cannot establish that a playable scene launches.

## How to apply it

1. Compare the installed version to the package lock and select matching API documentation. Resolve imports in the real target environment. Hand a missing package to dependency provisioning before attempting a scene rewrite.
2. Trace scene keys, initialization, loader completion, creation and input registration. Identify subscriptions to shared emitters, timers or audio that outlive a scene. Give each one an owner and a release point appropriate to shutdown or destruction.
3. Test a cold launch, transition, sleep and wake, then a complete restart. Check for duplicate handling, accumulating listeners, orphan audio and failed asset loads. Keep diagnostics tied to the tested build.

## Worked example

After returning to the menu twice, one End Turn click advances three turns. Count shared event registrations across restarts. Remove only the listener owned by the outgoing scene and repeat the journey.

## Acceptance check

A clean packaged launch reaches the first interactive scene. After two restarts, a single input still produces exactly one transition. No duplicate sound remains.

## References

- [Phaser • API reference](https://docs.phaser.io/)
- [Phaser scenes](https://docs.phaser.io/phaser/concepts/scenes)

Original theFactory guidance reviewed 2026-12-20. Check the target version before applying these recommendations. See the [pack index](README.md).
