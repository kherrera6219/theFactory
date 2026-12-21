# P19-01 · Choose a modular monolith or services for a legacy inventory export

Select a deployment boundary using release independence, operational ownership and the freshness requirement.

## Decision matrix

One team receives a nightly read-only CSV. Snapshot B17 contains 12 units of A at East. Operators need a dated report before opening. No reservation or write-back is in scope.

| Option | Delivery and failure boundary | Cost under these constraints |
|---|---|---|
| Modular monolith | Import and reporting modules release together | One deployment, shared outages |
| Separate services | Import can deploy independently | Versioned interface and two on-call paths |
| Event-driven boundary | Consumers can recover independently | Checkpoints and lag tracking even if deployed together |

Choose one deployment with explicit modules. Revisit extraction when a second team needs independent releases. Events can support either deployment. A faster consumer cannot make a nightly source real time.

## Acceptance check

The PM records the freshness promise. The CEO names the release owner. The architect demonstrates that a rejected B18 leaves B17 visible with 12 units and its original date.

**Deliverable** — Deployment decision and extraction trigger

## Reference

[Martin Fowler · Monolith First](https://martinfowler.com/bliki/MonolithFirst.html)
