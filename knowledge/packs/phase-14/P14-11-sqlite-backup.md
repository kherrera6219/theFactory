# P14-11 · Capture a consistent desktop SQLite backup while the app is open

**Suggested agent IDs** 45, 47, 55

**Deliverable** Snapshot, attachment and restore receipt

## Quick guidance

Use a supported SQLite snapshot mechanism for an active database. Coordinate concurrent writers and verify completion before publishing a backup. A live copy of one database file may omit recent changes recorded in companion files. Treat external attachments as a separate consistency problem.

## How to apply it

1. Identify the primary database, journal mode and referenced sidecar assets. Define the recovery point and a bounded busy-handling policy. Use a separate destination and preserve the previous verified backup until the new operation succeeds.
2. Check initiation, incremental progress and final result. Close the destination correctly, then validate an independent restored copy. Coordinate external files with a manifest or a controlled pause when they must match the same application state.

## Worked example

A desktop notebook stores references in SQLite and images in a separate directory. A valid SQLite snapshot can still reference a missing image. Include the required asset generation in the recovery receipt.

## Acceptance check

Rehearse with a synthetic concurrent writer and an interrupted backup. No incomplete backup becomes current. A restored fixture opens with the expected records and attachments.

## Reference

[SQLite • Online Backup API](https://www.sqlite.org/backup.html)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
