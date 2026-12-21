# P31-05 · Revalidate a pending tool operation after human review

**Suggested agent IDs** 05, 08, 60

**Deliverable** Reviewed tool-operation ledger

## Quick guidance

Bind a human approval to a specific tool operation, resource and argument set. Material changes require a new decision before execution.

## Acceptance criteria library

The publisher reviews pending requests in a synthetic workspace. Record requester, tool identity, target scope, normalized arguments, revision and expiry. Keep private values out of the audit display while preserving a reliable comparison with the reviewed operation.

- Approve the unchanged action. Expect exactly one permitted call after a fresh authorization check.
- Reject it. Expect zero calls and a visible rejection.
- Edit the destination or change the document revision. Expect another review before execution.
- Remove the reviewer’s authority while paused. Hold the pending operation for an authorized replacement.

## Worked example

An approved draft export for project A is edited to target project B. The old approval cannot authorize the new destination.

## Acceptance check

Compare the fake tool ledger with decision IDs. Replaying an approval must not repeat a completed action. A missing or stale decision produces no side effect.

## Reference

[OpenAI Agents SDK • Human-in-the-loop](https://openai.github.io/openai-agents-python/human_in_the_loop/)
