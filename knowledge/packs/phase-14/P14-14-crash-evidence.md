# P14-14 · Collect offline desktop crash evidence without automatic uploads

**Suggested agent IDs** 55, 48, 56

**Deliverable** Crash capture and support export record

## Quick guidance

For an offline Electron deployment, define crash collection, storage and upload policy separately. Verify the configured crashDumps location and uploadToServer behavior using the pinned Electron release. Treat crash data as potentially sensitive and bound local retention.

## How to apply it

1. Record the operating system, application version, process type, capture configuration and permitted evidence destination. Validate the effective settings before startup. Account for independent operating system reporting that application options may not govern.
2. Use an approved synthetic failure fixture in an isolated environment. Check for an accessible local report and monitor outbound attempts. Test user-authorized diagnostic export separately. Default to minimal metadata and omit raw dumps unless specifically authorized.

## Worked example

An isolated operator reports a renderer exit. The support receipt contains a local incident reference, version and time. The dump stays on the device while support determines whether it is needed.

## Acceptance check

Confirm no external transmission under offline policy, a clear status when capture fails, and retention cleanup limited to the application’s authorized diagnostics area.

## Reference

[Electron • crashReporter](https://www.electronjs.org/docs/latest/api/crash-reporter)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
