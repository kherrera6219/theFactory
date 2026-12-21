# P14-09 · Qualify the installed desktop update channel

**Suggested agent IDs** 11, 48, 07

**Deliverable** Upgrade channel and restart evidence

## Quick guidance

Identify the updater actually shipped with each installer format. Match the update metadata, package, channel, architecture and version to that client. Validate download, staged replacement and post-restart health separately. Use an approved manual path in offline environments.

## How to apply it

1. Record the packaging framework and updater library versions. Check their feed format and supported transitions. Do not assume that an electron-builder NSIS package consumes the same metadata as Electron’s native Squirrel updater. Retain an authorized previous installer and compatible data backup.
2. Rehearse an installed old version against controlled release fixtures. Test interruption before download completes and cancellation while user work is open. After restart verify executable version, local services, data schema and a representative user operation.

## Worked example

The interface announces a newer version but relaunch opens the previous executable. Compare the active shortcut target and updater receipt. An available update is not proof of activation.

## Acceptance check

A supported transition preserves user work. A failed transfer remains recoverable. A fully offline installation performs no background update check and can follow its documented local upgrade path.

## Reference

[Electron • Updating applications](https://www.electronjs.org/docs/latest/tutorial/updates)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
