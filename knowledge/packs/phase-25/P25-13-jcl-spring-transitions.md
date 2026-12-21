# P25-13 · Map JCL return code branches to Spring Batch transitions

**Suggested agent IDs** 70, 26, 46

**Deliverable** JCL condition table mapped to Spring Batch exit names and paired job traces

## Quick guidance

Translate JCL return codes into explicit Spring Batch ExitStatus transitions. Replay warning, failure, skipped-step and unknown-code branches against source job traces.

## Migration mapping

Build a truth table from the actual job stream, including conditional bypasses and abnormal termination handling. Distinguish a step that never ran from a completed step returning zero. Convert documented result groups to named ExitStatus values and route on those names. Preserve the original numeric code in execution evidence. Define a failing fallback for unrecognized outcomes.

## Worked example

In a synthetic extract job, code zero runs Publish. Code four runs Review and skips Publish. Codes eight and above stop processing with a failed job. A validation listener emits REVIEW for the warning even though the framework completed the step. Code six is outside this job's contract and must stop for investigation.

## Acceptance check

Replay codes zero, four, six and eight plus an exception. Compare ordered steps, bypassed steps, final job status and output files with the source expectations. Ensure a warning cannot reach Publish through a default transition.

## Reference

[Spring Batch • Controlling step flow](https://docs.spring.io/spring-batch/reference/step/controlling-flow.html)
