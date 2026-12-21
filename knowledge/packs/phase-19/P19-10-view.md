# P19-10 · Refresh a materialized view without partial totals

Build a complete reporting generation before making it visible. Retain the last verified generation until readers can switch safely.

## Implementation pattern

For expensive site summaries, capture an input cutoff and build a new view generation alongside the active one. Validate counts, sums and every expected site before swapping the active pointer atomically. Pin long reports to one generation.

East contributes 12 and West 8. A failed refresh after East alone must leave the prior complete total visible with its date. Clearing the active table before refill exposes a plausible but incomplete total.

## Acceptance check

Interrupt after East. Check that no reader sees 12 as the combined result. Resume and verify 20 at the new cutoff. Retain the old generation until pinned readers exit.

**Deliverable** — Generation switch and reconciliation record

## Reference

[Microsoft · Materialized View Pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/materialized-view)
