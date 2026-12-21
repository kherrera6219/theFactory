# P14-13 · Verify uninstall retention and clean reinstall behavior

**Suggested agent IDs** 48, 11, 56

**Deliverable** Uninstall retention and reinstall matrix

## Quick guidance

Define separate retention decisions for installed binaries, user settings, projects, caches, credentials and shared services. Verify the actual installer mode. The electron-builder NsisOptions reference limits deleteAppDataOnUninstall to one-click installers. Confirm behavior for the deployed version.

## How to apply it

1. Map ownership for every path and service. Record settings for one-click versus assisted operation and any custom uninstaller hooks. Test application upgrades separately from explicit removal. Never use a broad parent-directory deletion to simulate a clean uninstall.
2. In a disposable fixture, seed synthetic projects, another user’s settings and an unrelated sibling directory. Rehearse ordinary removal and reinstall. Test optional user-authorized data removal separately if supported. Record what remains and how it is recovered.

## Worked example

An assisted installer sets deleteAppDataOnUninstall to false. The team still needs evidence that a custom hook leaves projects intact and that reinstall discovers the retained profile.

## Acceptance check

Verify shortcuts and binaries follow policy. Retained projects reopen after reinstall. Other users, unrelated folders and shared dependencies remain unchanged.

## Reference

[electron-builder • NsisOptions](https://www.electron.build/docs/api/electron-builder.Interface.NsisOptions/)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
