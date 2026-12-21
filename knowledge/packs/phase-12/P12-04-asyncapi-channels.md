# P12-04 · Define message contracts from each application’s perspective

**Suggested agent IDs** 44, 59, 10

**Deliverable** Channel and operation ownership map

## Quick guidance

Use AsyncAPI 3 to separate the logical channel, transport address, message schema and application operation. Record send or receive from the perspective of the application described. Verify both ends refer to the same address and compatible payload.

## How to apply it

Identify the owner of each message and distinguish commands from facts. Specify headers, payload version, content type and correlation location. List allowed operations per application. Resolve environment-specific address parameters before comparing producer and consumer contracts.

## Worked example

A report worker sends ReportPrepared and the dashboard receives it. Copying the dashboard description to the worker leaves two receivers. Correct the worker operation and verify the deployed addresses match even if the local channel names differ.

## Acceptance check

Match every required receiver to a sender and a test fixture. Reject a wrong payload version or mismatched address. Record delivery and ordering guarantees separately from schema validity.

## Reference

[AsyncAPI • Specification 3.0.0](https://www.asyncapi.com/docs/reference/specification/v3.0.0)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
