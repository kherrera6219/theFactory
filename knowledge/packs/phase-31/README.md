# Phase 31 · Advanced AI agent orchestration

Draft for review. Examples use synthetic data and illustrative thresholds. Confirm versions, policies and operating constraints for the target deployment.

[Source register](../../../docs/knowledge/v3-sources/phase-31.csv) · [Manifest](manifest.json) · [Retrieval questions](acceptance.json)

## Review exercise

Replay one assignment with a single worker and with bounded delegation. Use P31-01 and P31-02 to record routing, P31-09 to calibrate review and P31-10 to stop repeated repair. Compare accepted outcomes, elapsed time, repair calls and spend on identical inputs.

## Decisions

- [P31-01 · Choose when the router must abstain](P31-01-router-abstention.md)
- [P31-02 · Choose between specialist advice and transferring task ownership](P31-02-advice-or-transfer.md)
- [P31-03 · Filter conversation history at the receiving role boundary](P31-03-history-filter.md)
- [P31-04 · Prevent a child run from resetting the delegation turn allowance](P31-04-nested-turns.md)
- [P31-05 · Revalidate a pending tool operation after human review](P31-05-tool-reapproval.md)
- [P31-06 · Respond to a tool catalog change during a mission](P31-06-catalog-change.md)
- [P31-07 · Correlate human replies to concurrent paused tasks](P31-07-interrupt-replies.md)
- [P31-08 · Test what long-running agent compaction must preserve](P31-08-compaction-score.md)
- [P31-09 · Calibrate model graders against independent reviewers](P31-09-grader-calibration.md)
- [P31-10 · Route a failed repair to the role that can resolve it](P31-10-repair-owner.md)
