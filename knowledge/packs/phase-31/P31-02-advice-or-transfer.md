# P31-02 · Choose between specialist advice and transferring task ownership

**Suggested agent IDs** 02, 44, 03

**Deliverable** Conversation ownership and interruption trace

## Quick guidance

Choose between bounded specialist advice and transfer of conversation ownership. Preserve one accountable responder through interruptions and recovery.

## Reference architecture

A coordinator holds the user conversation and records the active owner against a revision. A specialist tool receives one scoped question and returns evidence to the coordinator. A handoff transfers responsibility for the remaining interaction after the receiving role accepts it.

Use advice for a contained calculation. Transfer when several follow-up decisions require the specialist. Persist the pending question, owner and latest completed step. Reject competing updates from an earlier owner. Avoid simultaneous replies because conflicting recommendations can reach the operator.

## Worked example

A designer asks an accessibility specialist about focus order. The reviewer returns findings. The designer remains responsible for the revised design. A later accessibility consultation transfers ownership explicitly before pausing.

## Acceptance check

Interrupt each path before the answer. On resume verify exactly one final response and one role responsible for the next question. A failed transfer leaves the original owner accountable.

## Reference

[OpenAI Agents SDK • Agent orchestration](https://openai.github.io/openai-agents-python/multi_agent/)
