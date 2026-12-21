# P2-04 · Prevent stale JavaScript responses from changing state

**Suggested agent IDs** 15, 10

**Deliverable** Async state transition table

## Quick guidance

For JavaScript promises, return or await each dependent operation. Define who owns error handling, cancellation and cleanup. When requests can overlap, commit a result only if it belongs to the current operation. Test reverse completion order with controlled promises.

## How to apply it

1. Trace the chain from a user action through each asynchronous boundary. Identify work that must finish before the next step. Keep independent calls concurrent only when their results cannot overwrite each other unintentionally.
2. Give the active request a generation or request ID. Guard success, failure and cleanup against stale IDs. Cancel obsolete operations where supported. Keep cancellation distinct from a real failure in the user interface.
3. Use controllable test doubles to choose completion order. Observe both the displayed value and pending indicator. Verify a failed request enables recovery and emits one actionable diagnostic without an unhandled rejection.

## Worked example

The operator previews map A and then map B. B finishes first. A finishes later with an error. The UI must still show B, without an obsolete error or a stuck loading indicator.

## Acceptance check

Run A-first, B-first, stale rejection and active rejection cases. The last requested map wins and a genuine failure permits retry.

## References

- [MDN • JavaScript Guide](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide)
- [MDN guide to promises](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide/Using_promises)

Original theFactory guidance reviewed 2026-12-20. Check the target version before applying these recommendations. See the [pack index](README.md).
