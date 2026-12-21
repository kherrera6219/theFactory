# P16-07 · Transfer incident command without losing decisions

**Suggested agent IDs** 55, 02, 51

**Deliverable** Incident command and handoff record

## Quick guidance

Assign one incident commander, one coordinated operations lead and a communications owner. Maintain a timestamped state document. Transfer command explicitly and require acknowledgement before the outgoing lead leaves.

## How to apply it

1. Record impact and known scope, mitigation priority, open risks, next update time and decision authority. Separate observations from hypotheses. A small team may combine roles if responsibilities and escalation paths are clear.
2. At handoff, walk through changes already attempted, current values, rollback conditions and pending approvals. Have the incoming lead summarize immediate actions and accept command. Keep engineering work separate from communication approvals.

## Worked example

A search outage spans two shifts. A worker restart was ineffective and a fallback is active. The incoming lead acknowledges the fallback status and assigns a reviewer to verify recovery before restoring full traffic.

## Acceptance check

A rehearsal leaves one named commander, no duplicate mitigation owners and an explicit next checkpoint. If acknowledgement fails, the prior owner retains command or follows the documented escalation route.

## Reference

[Google SRE • Managing incidents](https://sre.google/sre-book/managing-incidents/)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
