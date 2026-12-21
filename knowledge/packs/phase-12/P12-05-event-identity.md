# P12-05 · Separate event identity from workflow correlation

**Suggested agent IDs** 59, 44, 55

**Deliverable** Message identity and duplicate handling table

## Quick guidance

For CloudEvents, use source plus id to identify an event. Scope duplicate handling to the consuming action. Keep workflow correlation, delivery attempt and event identity separate. A retransmission of the same fact should preserve its original identity.

## How to apply it

Document the producer namespace and how event IDs are allocated. Record the identity with the local business effect where possible. Detect an unexpected payload change under an existing identity. When bridging transports, preserve origin metadata while respecting each transport’s separate delivery-ID rules.

## Worked example

Two progress events belong to one report request. A second delivery of the first event should not increment the count again. A different producer may use the same local numeric ID for a different fact.

## Acceptance check

Replay the first event, send a second distinct event for the same request and reuse the local ID under a new source. Expect three distinct facts from four deliveries.

## Reference

[CloudEvents • Specification 1.0.2](https://github.com/cloudevents/spec/blob/v1.0.2/cloudevents/spec.md)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
