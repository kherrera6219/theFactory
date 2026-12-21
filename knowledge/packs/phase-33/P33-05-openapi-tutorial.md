# P33-05 · Trace an integration guide to versioned API operations

**Suggested agent IDs** 51, 59, 44

**Deliverable** Versioned API tutorial trace

## Quick guidance

Trace each consumer tutorial step to a pinned OpenAPI operationId, request schema and response field consumed by the next operation.

## Implementation pattern

Use for multistep guides when the release publishes a machine-readable API description. Pin the document revision and its external references. Require a unique, case-sensitive operationId for each documented step as a project convention.

Resolve each reference before checking example payloads. Record the method, path, media type, success status and required response fields. Validate that each downstream input accepts the upstream value. A working path alone can conceal a renamed client method.

## Worked example

A synthetic OpenAPI 3.1.1 guide calls createExport at POST /exports with an ExportRequest. Its 202 JSON ExportTicket carries a string jobId. Pass that value as the required path parameter of getExport at GET /exports/{jobId}. If creation returns 400, stop before polling.

## Acceptance check

Replay the sample against a release fixture and retain the operation trace. Rename getExport to fetchExport in a copy while keeping its path. Require the tutorial check to flag the stale identifier before publication.

## Reference

[OpenAPI Initiative • OpenAPI 3.1.1](https://spec.openapis.org/oas/v3.1.1.html)
