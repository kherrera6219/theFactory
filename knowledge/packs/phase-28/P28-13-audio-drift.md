# P28-13 · Measure drift between audio playback and visible impacts

**Suggested agent IDs** 43, 49, 57

**Deliverable** Audiovisual timing scorecard

## Quick guidance

Measure perceived audio and visual offset separately from gameplay timing. Compare sustained drift, initial latency and post-resume alignment against a device-specific budget.

## Quality scorecard

The audio lead defines a signed offset as visible flash time minus audible click time. Use a shared recording clock and document capture uncertainty. Compare measured output against the playback estimate adjusted for time since the previous mix and reported output latency. Keep the authoritative combat clock unchanged.

## Worked example

On a named wired headset and display, replay 120 evenly spaced clicks and flashes. For this fixture require median absolute offset below 40 milliseconds and a difference below 15 milliseconds between the first and last ten signed medians. Treat these as local targets. Exclude the intentional pause from drift calculations and report the first resumed cue separately.

## Acceptance check

Save raw paired timestamps, output device, sample rate and resume event. Flag a missed cue explicitly. If measurement uncertainty exceeds the budget, classify the trial as inconclusive. Verify identical attack outcomes with audio muted.

## Reference

[Godot Sync the gameplay with audio and music](https://docs.godotengine.org/en/stable/tutorials/audio/sync_with_audio.html)
