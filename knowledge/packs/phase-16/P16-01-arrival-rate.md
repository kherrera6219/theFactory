# P16-01 · Measure sustainable arrival rates without hiding saturation

**Suggested agent IDs** 49, 55, 09

**Deliverable** Demand and saturation curve

## Quick guidance

Choose an open arrival model when new requests arrive independently of prior completions. Use a closed model for a fixed population that waits for responses. Report offered, started, dropped and completed work separately so a slowing load generator cannot conceal saturation.

## How to apply it

1. Identify the unit of demand, request mix, payload sizes and concurrency limits. A sleeping client models a person thinking between actions. It cannot represent an independent stream of scheduled imports.
2. On an approved isolated replica, increase the offered rate in bounded steps with explicit stop conditions. Check generator capacity, queue growth, response time, errors and recovery during cooldown. Exclude warm-up from steady-state measurements but retain its evidence.

## Worked example

A test schedules 600 preview jobs in a minute. The generator starts 540 and drops 60. Even if all started jobs complete, this run has not demonstrated capacity at ten starts per second.

## Acceptance check

Reconcile scheduled and started iterations. Show whether the bottleneck was the generator, service or an unresolved dependency. Repeat the highest stable stage with a fresh fixture.

## Reference

[Grafana k6 • Open and closed models](https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/open-vs-closed/)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
