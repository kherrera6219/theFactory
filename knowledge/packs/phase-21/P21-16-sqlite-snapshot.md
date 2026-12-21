# P21-16 · Recover a stale SQLite WAL reader before writing

**Suggested agent IDs** 45, 48, 41

**Deliverable** WAL edit recovery decision tree

## Quick guidance

In SQLite WAL mode a read transaction can retain an older snapshot. If another writer commits, an attempted write from the stale snapshot can fail with SQLITE_BUSY_SNAPSHOT. Restart the read and re-evaluate the intended edit before writing.

## How to apply it

Capture journal mode, extended result code, transaction start and edited record version. Preserve the user’s proposed change independently. Distinguish temporary contention from a snapshot that cannot become current by waiting.

## Troubleshooting tree

| Symptom | Discriminating check | Owner or stop condition |
|---|---|---|
| Busy snapshot | End the stale transaction and read again | Editor compares current and intended values |
| Active writer contention | Apply a bounded wait policy | Storage owner reviews long transactions |
| Overlapping edits | Ask for an explicit merge or decision | Stop blind retries |

## Worked example

Two windows display stock 12. The second window sells three units. The first tries to reserve five using its old snapshot. Re-read 9 and evaluate the reservation again rather than writing the old computed balance of 7.

## Acceptance check

Verify the intended balance of 4 when both actions are valid. Repeat with insufficient stock and confirm the second action is refused. No stale absolute value may overwrite a committed edit.

## Reference

[SQLite • Isolation](https://www.sqlite.org/isolation.html)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
