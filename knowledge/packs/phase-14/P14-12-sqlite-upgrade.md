# P14-12 · Gate desktop schema upgrades on restore evidence

**Suggested agent IDs** 45, 47, 41

**Deliverable** Schema migration and rollback matrix

## Quick guidance

For SQLite-backed desktop upgrades, track the application’s schema revision and verify structural integrity and foreign-key consistency separately. SQLite integrity_check does not detect foreign-key violations. Confirm logical invariants and application behavior on a disposable migrated copy.

## How to apply it

1. Record the source application version, database revision and migration order. If the application uses user_version, interpret it through the application’s own version map. Verify the backup and available staging space before changes.
2. Apply approved migrations to the rehearsal copy. Check integrity_check, foreign_key_check, record counts, application-specific totals and launch behavior. Test an interrupted upgrade. A previous executable may not understand the new schema, so retain a matching data recovery point.

## Worked example

The new schema contains an attachment row whose parent project is absent. The structure is valid but relational validation identifies the orphan. Block the upgrade and reconcile the fixture before retrying.

## Acceptance check

A clean fixture passes both database checks and the application journey. An orphan fixture fails. A recovery test restores the prior application and its matching data without overwriting the original.

## Reference

[SQLite • PRAGMA reference](https://www.sqlite.org/pragma.html)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
