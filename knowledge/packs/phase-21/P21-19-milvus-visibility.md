# P21-19 · Choose Milvus consistency for newly inserted documents

**Suggested agent IDs** 06, 45, 60

**Deliverable** Cross-client visibility decision matrix

## Quick guidance

Choose Milvus consistency according to the visibility promise. Compare Session, Strong and Bounded Staleness under two clients. A writer observing its own insert does not prove an independent reviewer can see the published revision.

## How to apply it

Pin the Milvus and client versions, collection and read parameters. Capture write acknowledgment and a unique synthetic ID. Verify an exact scoped lookup before evaluating approximate vector neighbors. Report a visibility delay separately from a relevance miss.

## Decision matrix

| Option | Best fit | Tradeoff |
|---|---|---|
| Session | Same client needs its own write | A different session has a separate visibility boundary |
| Strong | Independent verification requires current visibility | Measure extra waiting and timeout behavior |
| Bounded staleness | Interactive search tolerates recent omissions | Document the acceptable delay |

## Worked example

A curator uploads a guide and sees it immediately. A reviewer opens another client. Require the configured independent verification path to read the exact approved revision before reporting the mirror ready.

## Acceptance check

Measure write-to-visible delay for both clients and a timeout case. A document present by ID but missing from top results triggers ranking review. A revoked record remains inaccessible regardless of consistency.

## Reference

[Milvus • Consistency](https://milvus.io/docs/consistency.md)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
