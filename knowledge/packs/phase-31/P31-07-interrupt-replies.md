# P31-07 · Correlate human replies to concurrent paused tasks

**Suggested agent IDs** 01, 03, 41

**Deliverable** Reply-to-interrupt map with checkpoint evidence and duplicate dispositions.

## Quick guidance

Match each human decision to its paused branch and reject stale or repeated replies before resuming execution.

## Implementation pattern

Use this pattern when multiple branches await input at once. Require a durable checkpoint, a stable thread identifier and a distinct interrupt ID per question. Persist the run, thread, interrupt, question revision and authorized respondent together. Claim a reply atomically and pass it to the matching interrupt by ID. Reconcile interrupted deliveries with the checkpoint before retrying. Keep work before the pause safe to repeat.

## Worked example

Run 82 asks Design for a theme and Operations for a region. Operations replies first with “west”. Design answers “dark” later. A duplicate “west” arrives during an unrelated budget question. A queue that consumes the next available answer could treat a region as budget approval.

## Acceptance check

Deliver those replies in order against recorded checkpoints. Verify each answered branch applies one decision, no duplicate side effect appears and the budget branch stays paused. Retain rejected reply IDs.

## Reference

[LangGraph • Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
