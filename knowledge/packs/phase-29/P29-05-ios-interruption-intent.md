# P29-05 · Recover iOS audio after a call interrupts playback

**Suggested agent IDs** 58, 43

**Deliverable** iOS interruption event trace with intent, session and audible outcomes

## Quick guidance

Validate iOS audio interruption recovery on a supported device. Combine playback intent, interruption options and session activation outcome before deciding whether to resume.

## Acceptance criteria library

A playback tester loads a short local track and records its position and user-selected state. On interruption begin, preserve intent separately from the player's observed pause. Track subsequent user commands. For this player, automatic continuation requires an eligible end event, retained play intent and successful session reactivation. Record the SDK and device version. A resume option cannot override a later user pause.

## Worked example

Start playback at 42 seconds, accept a call and issue Pause through an available media control. End the call. Even if the interruption options suggest resuming, playback stays paused. Repeat without Pause and verify one resume from the saved position when all conditions permit.

## Acceptance check

Test an already paused track, absent resume permission and failed activation. Require a functional manual Play action after recovery. Capture device and OS versions, notification sequence, user commands, activation results and audible outcome. Reject duplicate playback or unexpected sound.

## Reference

[Apple - Handling audio interruptions](https://developer.apple.com/documentation/avfaudio/handling-audio-interruptions.md)

Use the current interruption notification and resume-option documentation. On a simulator without a representative call interruption, test the state machine with synthetic events and keep device playback verification pending.
