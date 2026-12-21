# P1-01 · Define the problem before approving a build

**Suggested agent IDs**  01, 02  
**Deliverable**  Discovery brief

## Quick guidance

For mission discovery, identify the affected user, current workaround, measurable harm and constraints. Compare a small intervention with a rebuild. Mark assumptions and name the evidence that would stop or change the project.

## How to apply it

1. Separate the user’s request from the outcome. Record who experiences the problem, how often it occurs and which evidence supports that account. Treat an unverified cause as a hypothesis.
2. List assets the operator authorizes, systems that must stay untouched, data movement limits and the smallest useful deliverable. Compare doing nothing, improving the existing process and replacing a component.
3. Draft the scope as one outcome, explicit exclusions, an owner and one decision that depends on missing evidence. Resolve consequential uncertainty before spending on implementation.

## Worked example

An analyst wants an old ledger converted to Go. The actual problem is that a monthly reconciliation takes a day. First compare a report-only converter with a full rewrite. Use a synthetic export and keep the existing ledger read-only.

## Acceptance check

The analyst can name the report and the comparison basis. If the source format is unknown, schedule format inspection before committing to conversion.

## Reference

[GOV.UK • Discovery](https://www.gov.uk/service-manual/agile-delivery/how-the-discovery-phase-works)

Original theFactory guidance, reviewed 2026-12-20. The example is fictional. See the [pack index](README.md) for review and scope.
