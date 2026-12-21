# P32-02 · Map the current business process across departments

**Suggested agent IDs** 01, 42, 46

**Deliverable** Validated current-state swimlane diagram with a timed normal path and rejection loop.

## Quick guidance

Reconstruct the current process from observed cases and identify queue delays, ownership changes and returned work.

## Engineering template

The business analyst records case ID, participant, lane, arrival, work start, completion, outgoing message and next owner. Draw one pool per independent participant and one lane per internal role. Connect work inside a pool with sequence flows and exchanges between pools with message flows. Mark the condition that sends work back. Review whenever a participating department disputes a handoff.

## Worked example

Order A arrives from the customer at 09:00. Sales checks it until 09:05. Credit starts at 09:35 and approves at 09:40. Sales confirms by 09:45. For order B, Credit returns a missing account number to Sales, which requests a customer correction before resubmitting to Credit.

## Acceptance check

Have Sales, Credit and a customer representative trace both cases. Verify A has 30 minutes of queue time. Mark B's missing timestamps unknown and retain the correction exchange in the map.

## Reference

[OMG • Business Process Model and Notation](https://www.omg.org/bpmn/)
