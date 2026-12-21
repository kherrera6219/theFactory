# P22-20 · Expose stale history after an incremental analytics refresh

**Suggested agent IDs** 55, 45, 60

**Deliverable** Late-correction trace and historical refresh decision

## Quick guidance

A successful incremental refresh can leave corrected history unchanged. Compare the transaction date with the active refresh window and retained history before requesting a backfill. Keep correction frequency and refresh cost visible.

## Troubleshooting tree

A report retains 365 days and refreshes the last seven. An invoice dated 30 days ago changed from 100 to 90 yesterday. The dashboard still shows 100.

1. **Is the correction present at the source?** If absent, the source owner resolves ingestion first. Stop report retries.
2. **Does the partition date fall in the active window?** If yes, the model owner checks effective date filters, refresh logs and boundary handling. Compare one row exactly at a window boundary.
3. **Is the row retained but outside the window?** The operator schedules an authorized historical refresh supported by the deployment. Repeating the same seven-day job cannot address the old partition.
4. **Outside retention?** Escalate to the data owner for a scope decision. Do not broaden retention automatically.

## Acceptance check

Verify one invoice at 90, an aggregate decrease of 10 and no change to an unrelated month. Repeat the routine refresh and check for duplication. Record the backfill range, duration and whether recurring corrections justify a wider window.

## Reference

[Power BI • Incremental refresh](https://learn.microsoft.com/en-us/power-bi/connect-data/incremental-refresh-overview)
