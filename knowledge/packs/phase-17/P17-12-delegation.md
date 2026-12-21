# P17-12 · Estimate when more parallel coding workers make a mission slower

**Suggested agent IDs** 02, 12, 18, 24, 30

**Deliverable** Delegation decision and critical path estimate

## Quick guidance

Delegate only independent work with a defined result, owner and verification step. Estimate the critical path after including shared planning, context preparation, waiting and integration. Keep one accountable specialist for the target language.

## How to apply it

Compare one worker with a bounded group on the same input. Identify shared edits and serial dependencies first. Assign clear stop conditions and reserve integration time. Use a deterministic check when it can answer the question without another agent.

## Worked example

Three modules need six, four and two minutes. With no dependencies they take twelve minutes serially. Two workers could finish in six before overhead. If the split adds seven minutes of coordination, keep the work serial.

## Acceptance check

Use identical acceptance tests and count aggregate tokens and wall time separately. Reject a speedup that leaves integration work unmeasured or moves defects into QC.

## Reference

[Anthropic • Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)

Original theFactory guidance prepared 2026-12-21. The fixture and decision criteria are local recommendations. See the [pack guide](README.md).
