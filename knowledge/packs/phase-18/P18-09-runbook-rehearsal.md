# P18-09 · Validate an operator runbook with a cold reader

**Suggested agent IDs** 51, 55, 10

**Deliverable** Runbook rehearsal record and corrections

## Quick guidance

A runbook needs a trigger, scope, prerequisites, ordered actions, expected observations, stop conditions and a safe exit. Have an operator unfamiliar with the procedure rehearse it in a controlled environment without verbal corrections.

## How to apply it

Name the interface and target environment before each context switch. Separate actions from explanations. At every decision, identify the visible result and what to do when it differs. Put warnings before consequential steps and specify who can authorize them.

## Worked example

An operator investigating missing reports sees a read-only status screen. The guide describes the expected job identifier and where to find it. If it is absent, the operator captures the incident reference and stops before starting a second job.

## Acceptance check

A second operator follows both the normal path and one stop branch. Record every missing prerequisite and ambiguous step. Rehearse corrected instructions against the same supported version.

## Reference

[Google developer style • Procedures](https://developers.google.com/style/procedures)

Original theFactory guidance prepared 2026-12-21. Confirm local operating requirements and the [pack guide](README.md) before use.
