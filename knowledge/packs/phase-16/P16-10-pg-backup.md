# P16-10 · Verify a PostgreSQL physical base backup before restore

**Suggested agent IDs** 45, 55, 11

**Deliverable** Physical backup verification and restore evidence

## Quick guidance

For a PostgreSQL physical base backup, verify the backup manifest, file inventory and required WAL evidence with release-compatible tooling. Follow with an isolated restore and application checks. A logical dump requires a different validation path.

## How to apply it

1. Record PostgreSQL major version, backup format, completion time, manifest location, storage layout, tablespaces and WAL dependencies. Consult the selected tool version for supported formats and checks. Record any excluded files or skipped WAL verification.
2. Keep the original backup immutable. Validate an authorized copy and restore into a separate test cluster with no production connections or jobs. Check startup, expected database identities, sample records and a representative application read. Preserve redacted results.

## Worked example

Manifest verification passes, but the recovery environment cannot map an external tablespace. Record artifact verification as successful and the operational restore as blocked until the mapping is available.

## Acceptance check

A known-good sample starts in isolation. A deliberately incomplete disposable fixture produces a diagnostic. An unavailable prerequisite cannot be reported as a successful recovery.

## Reference

[PostgreSQL • pg_verifybackup](https://www.postgresql.org/docs/current/app-pgverifybackup.html)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
