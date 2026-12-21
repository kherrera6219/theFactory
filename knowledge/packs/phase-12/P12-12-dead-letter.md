# P12-12 · Quarantine poison messages and control redrive

**Suggested agent IDs** 55, 59, 10

**Deliverable** Quarantine and replay decision record

## Quick guidance

Use an SQS dead-letter queue for repeated processing failures. Set maxReceiveCount alongside visibility timeout and processing duration. Review ordering and retention before redrive.

## How to apply it

Classify schema failures separately from transient outages. Preserve original queue, identity, age and failure class without logging private payloads. Check whether moving a failed message aside violates ordered processing.

## Worked example

An older worker rejects every revision-three event. Qualify the new decoder against synthetic examples. Redrive a small sample, monitor results and stop if the same error returns.

## Acceptance check

A malformed payload remains isolated, a corrected event completes once and unrelated traffic stays healthy. Record events needing manual sequencing.

## Reference

[AWS • Amazon SQS dead-letter queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
