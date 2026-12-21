# P17-13 · Compare model routes on accepted mission outcomes

**Suggested agent IDs** 02, 04, 60

**Deliverable** Model comparison with cost per accepted outcome

## Quick guidance

Compare model assignments on a versioned benchmark with independent acceptance criteria. Include rejected runs, retries, cache charges, human intervention and total wall time. Separate development examples from unseen evaluation cases.

## How to apply it

Fix the source revision, fixtures, budget policy and environment. Change one routing decision at a time. Alternate run order and report cold and warm cache conditions. Define quality thresholds before measuring cost. Report the number of trials and sources of uncertainty.

## Worked example

Route A costs 12 dollars across six attempts and passes three. Route B costs 15 dollars and passes five. Cost per accepted attempt is four dollars versus three dollars. Report both pass counts and investigate whether the task mix was equivalent.

## Acceptance check

When nothing passes, leave cost per success undefined. Keep failures in aggregate spend. Do not select a model from one favorable example or a provider response status alone.

## Reference

[OpenAI • Evaluation best practices](https://platform.openai.com/docs/guides/evaluation-best-practices)

Original theFactory guidance prepared 2026-12-21. The fixture and decision criteria are local recommendations. See the [pack guide](README.md).
