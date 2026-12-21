# P11-05 · Resume chunked extraction at the last committed boundary

**Suggested agent IDs** 47, 45, 55

**Deliverable** Extraction checkpoint and restart fixture

## Quick guidance

For a stable snapshot, paginate on a unique ordered tuple and persist the last committed cursor. A timestamp alone can tie. Record snapshot identity, ordering, null policy and mapping revision with the checkpoint.

## How to apply it

Use the same deterministic sort and continuation comparison for every batch. Define handling for null cursor fields before starting. Advance a checkpoint only after destination commit. If the checkpoint cannot share that transaction, make replay idempotent. Reject a cursor from a different snapshot.

## Worked example

Records 17, 18 and 19 share one update time. A crash follows the commit of 18. Resume after the pair of timestamp and ID 18, preserving record 19. A timestamp-only greater-than condition would lose it.

## Acceptance check

Interrupt before and after a batch commit. Compare the resumed output to a clean run by key and multiplicity. Changing snapshot identity must invalidate the old cursor.

## Reference

[PostgreSQL • LIMIT and OFFSET](https://www.postgresql.org/docs/current/queries-limit.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
