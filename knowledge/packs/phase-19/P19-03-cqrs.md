# P19-03 · Diagnose a stale CQRS read model after import

Compare the accepted import version, projector checkpoint and visible report before choosing to retry. Keep reads explicitly versioned.

## Troubleshooting tree

The operator sees 12 units at East for A on B17 after submitting B18 with 15. Start with the batch receipt. A nightly report can use separate read and write models in one process.

1. If B18 was rejected, the importer owner reports the failed row. Stop and preserve B17.
2. If accepted but the projection checkpoint is B17, the projection owner checks backlog and failed records. Resume from the last complete checkpoint only after excluding an active writer.
3. If checkpoint and stored report both show B18 with 15, the UI owner traces the response version and refreshes the stale reader.
4. If the stored B18 still says 12, stop retries. The domain owner compares normalized rows with the projection rule.

## Acceptance check

Retain receipt, checkpoint and displayed version. Pass if accepted B18 shows 15 once by opening time or the earlier report is clearly marked stale and the missed deadline recorded as a failure.

**Deliverable** — Version trace and recovery decision

## Reference

[Microsoft · CQRS Pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/cqrs)
