# P2-08 · Review Electron renderer and main-process boundaries

**Suggested agent IDs** 48, 15, 05

**Deliverable** Window and capability review matrix

## Quick guidance

For an Electron desktop build, inventory renderer privileges and preload methods. Keep isolation and sandboxing enabled, validate IPC senders and arguments in the privileged process, and restrict navigation to approved destinations. Verify the packaged configuration.

## How to apply it

1. List windows, frames and origins. Identify which content is trusted, which capabilities are exposed and where authorization occurs. Check the effective packaged settings for context isolation, renderer sandboxing and disabled Node integration with remote content.
2. Expose narrowly named operations through preload. Avoid forwarding arbitrary IPC messages or generic filesystem access. Validate sender identity, frame, operation and input in the main process. Keep file selection and permission decisions there.
3. Review new-window handling, navigation, external links and update origins. Exercise permitted and denied actions with local test fixtures. Do not disable web security or sandbox flags to make a development shortcut work.

## Worked example

A desktop user exports a save file. The renderer requests a save through one dedicated operation. The main process verifies the caller and payload, obtains a destination from the approved dialog and returns a bounded status.

## Acceptance check

An allowed export works, cancellation leaves no output, and an unapproved test frame cannot invoke the export. Record the tested package version and platform.

## References

- [Electron • Security recommendations](https://www.electronjs.org/docs/latest/tutorial/security)

Original theFactory guidance reviewed 2026-12-20. Check the target version before applying these recommendations. See the [pack index](README.md).
