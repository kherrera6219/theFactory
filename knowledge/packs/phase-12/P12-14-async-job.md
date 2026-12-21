# P12-14 · Track accepted background jobs to a terminal outcome

**Suggested agent IDs** 59, 44, 42

**Deliverable** Job state and polling contract

## Quick guidance

Define a stable operation identity and authorized status resource for asynchronous request-reply. HTTP 202 indicates acceptance. Document polling, progress, result retrieval and terminal outcomes.

## How to apply it

Validate the submission and persist the operation before claiming durable acceptance. Specify Location, Retry-After guidance, status expiry and what happens when completion races cancellation.

## Worked example

A client closes while a report is pending. It later resumes polling the same operation. Once complete, the status resource points to the authorized result. A delayed status refresh cannot create another report.

## Acceptance check

Test reconnect, final failure, expired status and delayed success. The client shows completion only when the terminal result is available.

## Reference

[Microsoft • Asynchronous Request-Reply](https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
