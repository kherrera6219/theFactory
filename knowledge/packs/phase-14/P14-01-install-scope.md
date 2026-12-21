# P14-01 · Qualify an assisted Windows installer on a clean profile

**Suggested agent IDs** 11, 48, 10

**Deliverable** Clean profile installation matrix

## Quick guidance

For an NSIS desktop installer, test a clean standard-user profile separately from an administrator-managed machine install. Record selected scope, elevation, destination, shortcuts and uninstall registration. Verify the installed executable launches without a development checkout.

## How to apply it

1. Pin the installer revision, builder version, Windows edition and architecture. Use a disposable test machine without prior app state or developer PATH entries. Identify supported installer choices. Check the actual selected scope rather than inferring it from one configuration switch.
2. Verify first launch from each supported shortcut, close the application, sign out and launch again. Inspect visibility from a second synthetic account. Distinguish shared executable access from private user data.

## Worked example

A developer launches successfully because a helper exists in the source tree. The clean account reaches the shell but cannot open the local workspace. Record the missing helper as a packaging failure.

## Acceptance check

Each supported scope has a successful first and second launch. A cancelled elevation prompt leaves no misleading successful installation or broken launch shortcut.

## Reference

[electron-builder • NSIS](https://www.electron.build/docs/nsis/)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
