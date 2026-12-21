# P28-11 · Bound particle bursts during simultaneous attacks

**Suggested agent IDs** 42, 49, 57

**Deliverable** Particle burst budget and cleanup trace

## Quick guidance

Budget particle lifetimes and simultaneous emitters against a named target. Preserve essential hit cues when decorative effects are reduced and verify scene cleanup.

## Quality scorecard

The rendering lead defines a device-specific pass rule. For a synthetic PC profile use an RTX 4060 Ti, 1080p resolution and a 60 Hz display. Record the actual processor, driver, build and graphics settings before collecting results. Trial limits are eight active decorative emitters, a 0.6-second particle lifetime and 95th-percentile frame time below 16.7 milliseconds.

## Worked example

Replay 20 simultaneous impacts for 30 seconds after warmup. Retain every essential damage marker. Allocate decorative sparks to eight impacts using stable priority, then compare the unrestricted and capped versions. Exclude loading frames from this combat measurement and report loading separately.

## Acceptance check

Save the frame-time distribution and peak active count. Verify the capped replay preserves all 20 hit receipts. Leave the scene mid-burst and check that no emitter survives teardown. Report untested devices separately.

## Reference

[Godot 2D particle systems](https://docs.godotengine.org/en/stable/tutorials/2d/particle_systems_2d.html)
