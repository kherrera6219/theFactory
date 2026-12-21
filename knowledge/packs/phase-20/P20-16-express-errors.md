# P20-16 · Route Express async failures to one error handler

**Suggested agent IDs** 15, 59

**Deliverable** Implementation pattern for Express error handling

## Quick guidance

In Express 5, handlers returning a rejected promise pass the error into the router. Detached callbacks need an explicit error path. Register error middleware after the routes and ensure one component owns response completion.

## Implementation pattern

Distinguish Express 5 returned promise rejections from detached failures and verify one terminal response.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Trace whether the route awaits or returns each fallible operation. Retain the four-argument error middleware signature. For callback-based work pass failures to the router once. Delegate appropriately when the response has already started. |
| Counterexample | Starting a promise without returning or awaiting it leaves the failure outside the route contract. Calling next with an error and also rejecting the same returned promise can cause duplicate handling. |

## Worked example

One fixture returns a rejected catalog lookup. A second reports a file read failure from a callback. Both must reach the same controlled handler and produce a single safe error response.

## Acceptance check

Capture handler entry count, status and completion state for both cases. Exercise a late failure separately and confirm no second response is attempted.

## Reference

[Express error handling](https://expressjs.com/en/guide/error-handling.html)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
