# P21-15 · Verify SQLite foreign keys on every connection

**Suggested agent IDs** 45, 48, 10

**Deliverable** Connection enforcement acceptance suite

## Quick guidance

Verify SQLite foreign key support and enforcement on every connection before transactions begin. A schema declaration alone cannot guarantee enforcement. Check existing data separately because enabling enforcement cannot repair old orphan rows.

## How to apply it

Record the linked SQLite build and connection initialization path. Read back the foreign_keys setting for each handle, including newly created pool members. A change requested inside an active transaction does not establish the required setting.

## Acceptance criteria library

| Actor | Setup | Action | Expected result |
|---|---|---|---|
| Connection owner | Fresh handle | Check enforcement before first write | Required setting is active |
| Importer | Isolated fixture | Insert a child with no parent | Constraint rejection occurs at the declared check point |
| Auditor | Prior inconsistent copy | Inspect foreign_key_check results | Existing violations remain visible |

## Worked example

The desktop UI uses an initialized connection. A background importer creates a new handle without the same initialization. The UI rejects an orphan and the importer accepts it. Centralize the connection policy.

## Acceptance check

Repeat the negative case after closing and reopening the pool. A deferred constraint must be checked through commit. Record a separate remediation decision for preexisting violations.

## Reference

[SQLite • Foreign key support](https://www.sqlite.org/foreignkeys.html)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
