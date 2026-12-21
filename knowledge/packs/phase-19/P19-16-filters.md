# P19-16 · Restart pipes and filters at a safe boundary

Make intermediate contracts explicit so a failed transformation can restart from a compatible checkpoint.

## Implementation pattern

When stages have distinct failure costs, store each successful output with input identity, stage version and schema. Keep publication separate from transformation.

Decode B17 into typed rows, validate site codes, then aggregate. A missing site dictionary blocks validation. Correct the dictionary and restart validation using the unchanged decoded rows. Invalidate downstream checkpoints. A changed decoder requires restarting from the source even if the batch name matches.

## Acceptance check

Compare the resumed output with a clean run under the corrected rules. Require identical rows and a single publication. Change the decoder version and verify the previous decode checkpoint is refused.

**Deliverable** — Restart map and checkpoint identity

## Reference

[Microsoft · Pipes and Filters pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/pipes-and-filters)
