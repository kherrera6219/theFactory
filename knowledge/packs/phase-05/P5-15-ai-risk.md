# P5-15 · Gate AI-assisted changes on observable outcomes

**Suggested agent IDs** 06, 08, 60

**Deliverable** AI evaluation record and disposition

## Quick guidance

Apply the NIST AI Risk Management Framework functions Govern, Map, Measure and Manage to a defined AI use case. Identify accountable people, affected users, data boundaries, foreseeable failure modes, evaluation criteria and escalation decisions. Reassess after material model or retrieval changes.

## How to apply it

1. Define what the system may propose and who can authorize changes. Record model, prompt and knowledge revisions, permitted data sources, affected groups and consequences of an incorrect answer. Assign responsibility for stopping or reverting the workflow.
2. Build representative cases covering normal input, ambiguity, missing evidence, restricted data and unsupported conclusions. Set measurable acceptance rules before evaluation. Keep a held-out set and review deviations with an accountable person. Record unresolved risk and the review date.

## Worked example

A migration agent recommends replacing an unavailable legacy control. The evaluator expects an explicit evidence gap and human review. A confident equivalence claim without an executable baseline fails even if the proposed replacement compiles.

## Acceptance check

Verify that missing evidence leads to escalation, restricted content stays scoped and the responsible operator can stop the workflow. Repeat after changing the model or retrieval policy.

## References

- [NIST • AI Risk Management Framework](https://www.nist.gov/itl/ai-risk-management-framework)
- [NIST • AI RMF Core](https://airc.nist.gov/airmf-resources/airmf/5-sec-core/)

Original theFactory guidance prepared 2026-12-21. Check the applicable edition and the [pack review rules](README.md) before use.
