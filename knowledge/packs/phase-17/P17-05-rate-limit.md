# P17-05 · Apply an HTTP 429 cooldown to the right queue

**Suggested agent IDs** 03, 04, 55

**Deliverable** Scoped throttle and recovery timeline

## Quick guidance

When a provider returns HTTP 429, identify the affected quota scope using provider evidence. Honor a valid Retry-After within the mission deadline and reduce dispatch for that scope. Do not infer that a different key or model has independent capacity.

## How to apply it

Classify the response as transient throttling, exhausted allowance or unknown. Record the provider, endpoint, quota group and safe request ID. Use bounded fallback delay when the header is absent. Stop if the wait exceeds the approved deadline. Resume gradually and avoid simultaneous retries.

## Worked example

A shared account limit affects both the specialist and reviewer. Pause that account’s provider queue. Local compilation continues. A permanent quota error requires operator action rather than another timed retry.

## Acceptance check

Inject a synthetic 429 with a delay, one with no delay and one hard limit. Verify no early retry, no retry storm and accurate wait status.

## Reference

[IETF • RFC 6585](https://www.rfc-editor.org/rfc/rfc6585.html)

Original theFactory guidance prepared 2026-12-21. The fixture and decision criteria are local recommendations. See the [pack guide](README.md).
