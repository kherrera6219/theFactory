# P11-06 · Separate duplicate delivery from conflicting updates

**Suggested agent IDs** 47, 45, 59

**Deliverable** Replay classification and transactional receipt

## Quick guidance

Give each input event a stable scoped identity. Treat identical replay, changed payload under the same identity and a genuinely newer correction as different outcomes. Use a database uniqueness rule and an explicit conflict policy for concurrent imports.

## How to apply it

In staging, record event identity, source revision, mapping version and a comparable content fingerprint. Keep the event receipt and destination change in the same transaction where possible. A blanket conflict-ignore action can hide a changed amount. Keep external effects separate and deduplicated.

## Worked example

An approved batch event adds 125 cents. The worker loses its acknowledgment. The same event must not add another 125 cents. Reusing that event ID with 130 cents raises a discrepancy rather than silently overwriting history.

## Acceptance check

Submit the same synthetic event twice and concurrently. Expect one applied change. Verify a conflicting duplicate is quarantined and a separately authorized correction follows its own ordering rule.

## Reference

[PostgreSQL • INSERT and ON CONFLICT](https://www.postgresql.org/docs/current/sql-insert.html)

Original theFactory guidance prepared 2026-12-21. Verify the deployed product version. The example and acceptance checks are local recommendations. See the [pack guide](README.md).
