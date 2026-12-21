# P19-13 · Handle partial gateway aggregation failures

Declare which upstream results are indispensable. Distinguish an unavailable optional result from a valid empty value.

## Acceptance criteria library

The integration tester requests a combined item card. Mark stock required and product imagery optional. Set an overall response deadline and a smaller image budget. Record each upstream outcome.

| Injected response | Required behavior |
|---|---|
| Stock zero, image available | Show zero with the image |
| Stock available, image times out | Show quantity and an unavailable image marker |
| Stock times out | Return a defined failure without inventing zero |

Cancel outstanding calls when their budget expires. Distinguish an intentional empty image from an upstream outage.

## Acceptance check

Replay the three cases with a controlled clock. Keep the response bodies, elapsed time and canceled call trace. Reject a success body that silently drops required stock.

**Deliverable** — Partial response contract

## Reference

[Microsoft · Gateway Aggregation Pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/gateway-aggregation)
