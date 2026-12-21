# P17-11 · Validate a structured agent handoff before scheduling

**Suggested agent IDs** 01, 02, 60

**Deliverable** Handoff validation and mapping table

## Quick guidance

Separate provider schema support, response completion, structural validation and application semantics. Validate the normalized payload against the receiving contract before advancing. Keep complexity, risk and build tier distinct.

## How to apply it

Record the sender and receiver schema revisions. Handle refusals and incomplete responses explicitly. Check required fields, enum mappings, referenced paths and dependency IDs. If an enum has no approved mapping, return a scoped validation error. Do not silently downgrade an unknown risk.

## Worked example

A PM response reports very_high complexity while the charter has no such risk label. Preserve the original complexity and apply the approved risk decision table. If no risk can be derived, request that field without discarding the other approved requirements.

## Acceptance check

Test an unknown enum, a valid but unowned path and an interrupted response. None may become a successful dispatch or an uncaught server error.

## Reference

[OpenAI • Structured outputs](https://platform.openai.com/docs/guides/structured-outputs)

Original theFactory guidance prepared 2026-12-21. The fixture and decision criteria are local recommendations. See the [pack guide](README.md).
