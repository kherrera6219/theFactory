# P31-10 · Route a failed repair to the role that can resolve it

**Suggested agent IDs** 03, 39, 41

**Deliverable** Failure routing ledger with evidence, bounded retries and escalation cost.

## Quick guidance

Route the next action from observable failure evidence so repeated repair attempts do not consume the mission budget without progress.

## Troubleshooting tree

When a repair fails, save the last usable patch, diagnostic, environment revision and spend. Compare the failure with the previous attempt before another model call.

- Temporary provider interruption? The broker retries once within the remaining deadline.
- Reproducible generated syntax error? The specialist receives the smallest failing fixture and one repair allowance.
- Missing operator choice? The PM pauses with a precise question.
- Internal state inconsistency? The orchestrator maintainer receives a reproducible trace. Halt automatic retries.

## Worked example

A compiler cannot resolve a package. The same import fails in a known-good sample on this image. Send the image digest and sample to the environment owner. Suppress source rewrites until the sample passes.

## Acceptance check

Replay each branch with fake calls. Verify the next owner, retained patch and stop reason. Compare incremental spend against the allowance and require zero further model calls on paused branches.

## Reference

[LangGraph • Thinking in the Graph API](https://docs.langchain.com/oss/python/langgraph/thinking-in-langgraph)
