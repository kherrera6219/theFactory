# P5-07 · Handle ambiguous HTTP outcomes without duplicate writes

**Suggested agent IDs** 54, 59, 10

**Deliverable** Retry and reconciliation decision table

## Quick guidance

Apply RFC 9110 method semantics before retrying an HTTP request. Distinguish safety, idempotency and a lost response. For a non-idempotent operation with an unknown outcome, reconcile server state or rely on an explicitly supported deduplication contract before resending.

## How to apply it

1. Document the intended effect, preconditions, transient failures and retry budget per operation. Idempotency concerns the intended effect, so response codes need not be identical. Classify validation and authorization failures separately from temporary unavailability.
2. If the API defines an operation key, bind it to the caller scope and request identity. Define replay, expiry and conflict behavior. Respect applicable Retry-After guidance within the caller deadline. Do not invent a client-only key and assume the server honors it.

## Worked example

The connection closes after a publish request. The client checks an authorized status endpoint for that operation. When the receipt shows the revision is already active, display it without starting a second publication.

## Acceptance check

Simulate failure before submission, loss after commit and a changed payload using an old key. Verify a single publication and a bounded unresolved state when confirmation is unavailable.

## References

- [IETF • RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html)
- [RFC 9110 • Idempotent methods](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.2.2)

Original theFactory guidance prepared 2026-12-21. Check the applicable edition and the [pack review rules](README.md) before use.
