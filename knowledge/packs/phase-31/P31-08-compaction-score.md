# P31-08 · Test what long-running agent compaction must preserve

**Suggested agent IDs** 06, 46, 60

**Deliverable** Paired history scorecard with retention counts and downstream repair costs.

## Preserving decisions when compacting mission context

Test a compacted handoff against the full mission history using an independent checklist of decisions, blockers and evidence.

## Quality scorecard

Before shortening a long mission, have the lead engineer label critical facts and obsolete instructions. Run the same next task against both histories using identical tools and model settings. Require every exclusion, open blocker and evidence link to survive. Allow zero obsolete instructions to become active. Record input reduction and subsequent repair spend separately. Exclude unchanged tool attachments from the text reduction calculation.

## Worked example

A port has three exclusions, two blockers, four test receipts and a reversed database choice. Compression reduces text from 40,000 to 12,000 tokens. The worker preserves all nine required items but restores the superseded database. Repair costs rise from $0.10 to $0.45.

## Negative control

Create a second context that discards one important constraint, such as the ban on writes to the source system. The reviewer should flag the omission before the next agent starts. If the score stays unchanged, the checklist cannot distinguish safe handoffs from lost decisions.

## Acceptance check

The lead rejects the candidate despite a 70% text reduction. Save both outputs and the scored checklist. Retest with explicit decision status and check that each receipt resolves to the original test run.

## Reference

[Anthropic • Effective context engineering for AI agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
