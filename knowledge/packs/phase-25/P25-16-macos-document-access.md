# P25-16 · Move Windows document access to a sandboxed macOS app

**Suggested agent IDs** 48, 46, 42

**Deliverable** Recent-document authorization state table and protected draft recovery trace

## Quick guidance

Replace Windows recent-file paths with authorized macOS document access. Resolve security-scoped bookmarks on reopen, recover stale references and preserve pending edits when access disappears.

## Migration mapping

Treat an imported Windows path as a display hint. Ask the user to choose the document through the macOS open panel with the required sandbox capabilities. Where persistent access is approved, store a security-scoped bookmark with a local document identifier. On reopening, resolve the bookmark, handle staleness and balance each successful startAccessingSecurityScopedResource call with a stop after file operations finish.

## Worked example

A planner selects a schedule, edits one shift and quits. On restart the app resolves the authorized document and verifies its identity. If access has been revoked, retain the protected local draft and request a fresh selection. Confirm the selected document before applying changes.

## Acceptance check

Test relaunch, a moved file, denied access and choosing a different document with the same filename. Compare original and saved contents. Reject automatic overwrites or a fallback that silently discards the draft.

## Reference

[Apple • Accessing files from the macOS App Sandbox](https://developer.apple.com/tutorials/data/documentation/security/accessing-files-from-the-macos-app-sandbox.md)
