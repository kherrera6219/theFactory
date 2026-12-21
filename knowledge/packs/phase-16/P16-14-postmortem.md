# P16-14 · Close incident actions with a repeatable prevention test

**Suggested agent IDs** 55, 02, 51, 60

**Deliverable** Postmortem and verified action register

## Quick guidance

Write a blameless postmortem that records impact, contributing conditions, detection and recovery evidence. Translate each material finding into an owned action with a verification method. Track closure separately from deployment of a change.

## How to apply it

1. Describe what information responders had when decisions were made. Quantify affected users or work with a time window and confidence level. Distinguish confirmed facts, plausible factors and open questions. Redact private operational details before sharing broadly.
2. Prioritize prevention, earlier detection and lower recovery impact separately. Give each action an owner, due date, expected behavior and reproduction fixture. Require evidence from a subsequent exercise before closing the action.

## Worked example

An alert storm obscured a regional outage. Replacing an action such as improve monitoring with a scoped notification replay gives the reviewer an observable outcome. One parent page must remain visible alongside a separate regional failure.

## Acceptance check

A second reviewer can rerun each priority check and find its outcome. Unverified actions remain open even when the original incident is resolved.

## Reference

[Google SRE • Postmortem culture](https://sre.google/sre-book/postmortem-culture/)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
