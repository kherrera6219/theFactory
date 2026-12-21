# P5-05 · Freeze a versioned OpenAPI contract for parallel work

**Suggested agent IDs** 44, 59, 10

**Deliverable** Versioned API contract and example matrix

## Quick guidance

Pin the OpenAPI specification version supported by the validator and the API release version separately. Agree on operation IDs, required inputs, media types, responses, authentication and error examples before independent implementation. Validate examples and actual responses against the same revision.

## How to apply it

1. Identify producers and consumers. For each operation specify path and query parameters, request body, absent versus null semantics, constraints, response status codes and headers. Select a supported schema dialect. Record compatibility expectations for existing clients.
2. Review the contract with the implementation and test owners. Generate isolated fixtures from approved examples. Run schema validation, then exercise behavior that schemas cannot prove, including permission checks and duplicate submissions.

## Worked example

A preview operation accepts a source handle and returns a preview ID plus a document count. A malformed request returns the agreed problem body. A valid draft must never be published by the preview operation.

## Acceptance check

Check one valid request, one missing required value, an unexpected response type and a permission denial. Ensure generated and existing clients interpret the result consistently.

## References

- [OpenAPI Specification](https://spec.openapis.org/oas/latest.html)

Original theFactory guidance prepared 2026-12-21. Check the applicable edition and the [pack review rules](README.md) before use.
