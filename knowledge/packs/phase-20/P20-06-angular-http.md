# P20-06 · Test Angular HTTP requests without a live backend

**Suggested agent IDs** 15, 10

**Deliverable** Implementation pattern for Angular HTTP testing

## Quick guidance

In Angular 20 tests, configure provideHttpClient before provideHttpClientTesting when both are used. Exercise the real service against HttpTestingController, assert the outgoing request and explicitly supply the fake response. Verify unexpected traffic at teardown.

## Implementation pattern

Configure the Angular 20 HTTP test backend and capture request shape, handled errors and unmatched requests.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Use the production service configuration and required interceptors with synthetic inputs. Start the subscription or promise, then expect the complete request including parameters. Check method and body before flushing a response. |
| Counterexample | A mocked service method bypasses request construction. A successful service return alone misses duplicate requests or an unexpected method. An unmatched test request can also leave a promise pending. |

## Worked example

An inventory search encodes a space and a department parameter. Check the query and method, return an empty array, then simulate a separate 503 response and capture the mapped user-facing error.

## Acceptance check

Verify the success and failure values, no pending unmatched requests and a deliberate duplicate that causes the fixture to fail. Keep the test backend isolated from live services.

## Reference

[Angular HTTP testing](https://angular.dev/guide/http/testing)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
