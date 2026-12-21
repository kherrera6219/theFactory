# P31-04 · Prevent a child run from resetting the delegation turn allowance

**Suggested agent IDs** 03, 04, 41

**Deliverable** Nested turn accounting trace

## Quick guidance

Enforce one mission turn allowance across nested agent runs. A new specialist invocation consumes the remaining budget instead of silently renewing it.

## Implementation pattern

Use this pattern when agents may invoke or refer tasks to other agents. Specify what counts as one turn and designate the parent as budget owner. Set a separate depth limit to bound recursive referrals.

Reserve each model invocation against the shared counter before dispatch. Give child runs a local maximum no greater than their allocation. Record completed work and return unused reservations when a child closes. Preserve consumed turns during resume. Resetting each child to the original limit allows a referral cycle to continue indefinitely.

## Worked example

A manager and reviewer repeatedly refer an unresolved decision to each other. With five turns approved and two already consumed, only three more model invocations remain across both roles.

## Acceptance check

Use a fake provider to replay the cycle. Verify at most five calls, preserved partial results and one escalation owner. Confirm no sixth call occurs after resume.

## Reference

[OpenAI Agents SDK • Running agents](https://openai.github.io/openai-agents-python/running_agents/)
