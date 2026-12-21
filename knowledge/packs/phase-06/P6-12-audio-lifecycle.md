# P6-12 · Manage Web Audio across restarts and backgrounding

**Suggested agent IDs** 43, 15

**Deliverable** Audio routing and lifecycle checklist

## Quick guidance

Start or resume Web Audio through an appropriate user interaction. Route music and effects through separate gain controls and a master mute. Preserve preferences across scene changes. Treat interrupted playback as recoverable and keep gameplay usable without audio.

## How to apply it

Handle a suspended context explicitly and avoid accumulating start handlers. Assign ownership to looping sources, scheduled events and subscriptions. Stop and disconnect retired nodes. Use short gain ramps for abrupt transitions and recreate one-shot sources before replay.

## Worked example

Music is muted during a battle. Returning to the menu twice must not start duplicate tracks. When playback becomes available again, restore the saved mute and volume settings before starting a new loop.

## Acceptance check

Test first launch without interaction, mute, background and resume, restart and disabled audio. Confirm one effect per action and no hidden track after teardown.

## References

- [MDN • Web Audio best practices](https://developer.mozilla.org/en-US/docs/Web/API/Web_Audio_API/Best_practices)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
