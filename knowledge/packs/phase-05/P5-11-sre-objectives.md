# P5-11 · Define a measurable service objective and recovery drill

**Suggested agent IDs** 55, 02, 11

**Deliverable** Indicator definition, alert owner and recovery record

## Quick guidance

Define a service level indicator from a user outcome. Choose a target, observation window, eligible population and error budget before launch. Keep unavailable measurements visible. Tie alerts to user impact and test the recovery procedure with an isolated failure rehearsal.

## How to apply it

1. Count logical user operations once, even when the client retries. Document which outcomes qualify as good, who owns the indicator and how missing events affect the result. Separate latency from correctness when a quick incorrect answer is possible.
2. Choose a review window and an alerting policy appropriate to traffic. Use the budget to guide rollout decisions. Exercise rollback or dependency recovery in a test environment, then check user-visible behavior and reconcile interrupted work.

## Worked example

For an illustrative 99.5 percent objective over 2,000 eligible preview requests, the budget permits 10 bad outcomes. Eight failures consume 80 percent. A retry that returns a result after the agreed deadline still misses a latency objective.

## Acceptance check

Recompute the example from raw counts. Exercise the fallback, check for duplicate work and verify that customer-visible service recovers before clearing the alert.

## References

- [Google • SRE Workbook](https://sre.google/workbook/table-of-contents/)
- [Google • Implementing SLOs](https://sre.google/workbook/implementing-slos/)

Original theFactory guidance prepared 2026-12-21. Check the applicable edition and the [pack review rules](README.md) before use.
