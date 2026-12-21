# P14-04 · Preserve desktop settings across a product rename

**Suggested agent IDs** 48, 47, 56

**Deliverable** Profile location and migration map

## Saved preferences disappear after a desktop rename

Record resolved Electron userData and sessionData locations before and after upgrades. A product rename can change the default profile path. Keep configuration, durable projects and disposable browser caches distinct. Plan explicit, reversible profile migration.

## How to apply it

1. Inventory path ownership and whether each directory roams or is backed up externally. Use application-specific subdirectories to avoid Chromium collisions. Keep large archives and confidential projects in locations allowed by deployment policy.
2. If a verified previous profile exists, copy approved settings into staging, validate schema and ownership, then activate the new profile. Never silently merge two populated profiles. Keep the prior copy until recovery is verified.

## Worked example

After a name change, a clean settings screen appears while the previous profile remains intact. Compare the resolved paths under the same account before deciding that data was lost.

When an application changes names, compare its old and new resolved profile paths before writing defaults. If both profiles contain saved preferences, preserve both and record a user-approved merge policy. Reopen the renamed desktop application twice to detect repeated migration.

## Acceptance check

Seed distinct settings in two accounts. Upgrade, restart twice and verify each account retains its own choices. An interrupted migration remains recoverable.

## Reference

[Electron • App paths](https://www.electronjs.org/docs/latest/api/app)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
