# P31-03 · Filter conversation history at the receiving role boundary

**Suggested agent IDs** 01, 05, 56

**Deliverable** Receiver input disclosure checklist

## Quick guidance

Filter the receiving role’s actual conversation input. Preserve authorized decisions and complete tool exchanges while excluding unrelated private material.

## Implementation pattern

Apply this pattern when an authorized handoff crosses a role boundary. Establish the destination permissions, provider history format and required decision IDs first. Classify messages and attachments before assembling the outgoing history.

Retain the approved task and decisions still in force. Treat related tool calls and results as a unit. If either half is restricted, omit both and provide a permitted factual summary only when sufficient. Otherwise stop for review. Inspect the final serialized request because a routing payload may coexist with inherited history.

## Worked example

A PM transfers a design decision to a UI reviewer. The original interview recording stays private. A permitted screen-size lookup travels with its matching request. Removing the request alone leaves an orphan result.

## Acceptance check

Capture a synthetic receiver request. Verify decision identity, absence of the attachment and valid call-result pairing. Repeat with inherited history enabled.

## Reference

[OpenAI Agents SDK • Handoffs](https://openai.github.io/openai-agents-python/handoffs/)
