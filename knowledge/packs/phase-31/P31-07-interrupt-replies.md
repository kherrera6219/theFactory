# P31-07 · Correlate human replies to concurrent paused tasks

**Suggested agent IDs** 01, 03, 41

**Deliverable** Reply-to-interrupt map with checkpoint evidence and duplicate dispositions.

## Two agents paused for approval

When several agents are paused for approval, map each human answer to the authorized respondent, question revision and branch checkpoint. Accept valid replies out of order. An identical retry must not resume another branch or repeat a side effect.

## Implementation pattern

Use this pattern when multiple branches await input at once. Require a durable checkpoint, a stable thread identifier and a distinct interrupt ID per question. Persist the run, thread, interrupt, question revision and authorized respondent together. Claim a reply atomically and pass it to the matching interrupt by ID. Reconcile interrupted deliveries with the checkpoint before retrying. Keep work before the pause safe to repeat.

## Worked example

Run 82 asks Design for a theme and Operations for a region. Operations replies first with “west”. Design answers “dark” later. A duplicate “west” arrives during an unrelated budget question. A queue that consumes the next available answer could treat a region as budget approval.

Treat submit as an operation on one pending question, even when the operator answers the second one first. If the user clicks twice or the client retries after a timeout, return the recorded outcome for that reply. Never use arrival order to choose which branch resumes.

## Acceptance check

Deliver the replies out of issue order against recorded checkpoints. Verify each answered branch applies one decision, no duplicate side effect appears and the budget branch stays paused. Retain rejected reply IDs.

## Reference

[LangGraph • Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
