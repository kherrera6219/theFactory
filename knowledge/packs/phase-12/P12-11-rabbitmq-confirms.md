# P12-11 · Distinguish broker confirmation from consumer completion

**Suggested agent IDs** 59, 55, 10

**Deliverable** Publish-to-processing receipt chain

## Quick guidance

RabbitMQ publisher confirms and consumer acknowledgements describe different boundaries. Track broker acceptance, routing and application completion separately. A producer confirm cannot prove the consumer committed its work.

## How to apply it

Specify how to detect unroutable messages. For manual acknowledgements identify the durable processing boundary and bound outstanding deliveries with suitable prefetch. Use an application receipt for business completion.

## Worked example

A worker commits a report and disconnects before acknowledging delivery. Another worker checks the recorded operation and reuses the existing report.

## Acceptance check

Exercise unroutable, interrupted and normal deliveries. A broker confirm alone never closes the operation and redelivery does not duplicate output.

## Reference

[RabbitMQ • Acknowledgements and confirms](https://www.rabbitmq.com/docs/confirms)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
