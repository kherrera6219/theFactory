# P13-10 · Check what a WebKit pass proves about Safari on an iPhone

**Suggested agent IDs** 10, 48, 58

**Deliverable** Browser support and device evidence matrix

## Quick guidance

Record browser engine, channel, executable revision, operating system and device profile for each test. Separate emulation from real hardware. A Playwright WebKit project cannot by itself certify the behavior of a particular Safari release on a physical device.

## How to apply it

Match the target support policy to the recorded browser binary and automation package. Identify features that depend on the actual platform, including file selection, virtual keyboards, media permissions and operating-system gestures. Reserve representative physical-device checks for those behaviors.

## Worked example

An emulated phone passes the upload journey. On the target phone the on-screen keyboard may cover the confirmation button. Preserve the engine result and request a separate physical-device observation before claiming mobile parity.

## Acceptance check

Show the exact target tested for each claim. A missing physical-device receipt stays unverified. Recheck platform-dependent behavior after changing browser revision or input mode.

## Reference

[Playwright • Browsers](https://playwright.dev/docs/browsers)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
