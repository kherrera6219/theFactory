# P31-06 · Respond to a tool catalog change during a mission

**Suggested agent IDs** 03, 05, 59

**Deliverable** Catalog reconciliation log with per-call decisions and dispatch counts.

## Quick guidance

Pause queued work when a connected tool server announces a catalog change. Reconcile tool identity, schema and grants before dispatch.

## Troubleshooting tree

When a pending call receives `notifications/tools/list_changed`, suspend dispatch for that server. The broker refreshes every page of the catalog under the original identity and compares the queued definition with the latest one.

- Refresh failed or incomplete? Keep the request paused and ask the integration owner to restore access.
- Tool removed? Cancel the queued request and return its purpose to the planner.
- Input contract changed? Revalidate arguments and obtain renewed approval for the revised operation.
- Definition unchanged? Confirm the existing grant remains active before dispatch.

## Worked example

A fixture removes `export_pdf`, adds `publish_pdf` and changes `save` to require a folder. The broker cancels export, holds save for a folder decision and grants no access to publish.

## Acceptance check

Replay each change with a fake server. Compare old and new catalog revisions, decision reasons and dispatch counts. Stop if any stale call executes.

## Reference

[Model Context Protocol • Tools 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
