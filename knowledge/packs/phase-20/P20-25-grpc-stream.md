# P20-25 · Select the appropriate Python gRPC streaming shape

**Suggested agent IDs** 14, 59

**Deliverable** Decision matrix for gRPC Python basics

## Quick guidance

For Python grpcio 1.x, select RPC shape by request and response cardinality and who must make progress first. Match the service definition to caller iteration and completion behavior. Treat stream exhaustion and terminal errors as distinct outcomes.

## Decision matrix

Choose unary or streaming RPC cardinality with grpcio 1.x and verify ordering, empty results and terminal failure.

| Choice | When to choose it and what to verify |
|---|---|
| Alternative A | **Unary or server stream.** Use unary for one bounded result and server streaming for incremental responses to one request. Define whether an empty response stream represents success and when the result is complete. |
| Alternative B | **Client stream or bidirectional stream.** Use client streaming for many inputs followed by one result. Choose bidirectional streaming for independent ongoing messages in each direction. Define cancellation and ordering expectations per direction. |

## Worked example

One inventory request should display rows before the entire report finishes. Choose server streaming. The client marks partial rows incomplete if the stream later fails rather than issuing a final success.

## Acceptance check

Test zero rows, ordered multiple rows and failure after the first row. Record final RPC status separately from the number of responses received.

## Reference

[gRPC Python basics](https://grpc.io/docs/languages/python/basics/)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
