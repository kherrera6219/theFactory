# P30-02 · Detect gradual resource growth under sustained traffic

**Suggested agent IDs** 49, 55, 10

**Deliverable** Long-duration resource growth diagnosis

## Quick guidance

Use a soak test to distinguish cache warmup from sustained resource retention. Compare stable windows across expected cleanup cycles and observe behavior after demand stops. Escalate persistent growth to the owner of the resource that failed to recover.

## Troubleshooting tree

If memory grows, compare the number of cached keys, live objects and open handles. If growth levels off at a documented cache bound, confirm eviction works. If handles climb with each batch, inspect file and connection ownership. If memory rises without corresponding retained objects, request runtime and native allocation evidence.

## Worked example

Run a synthetic Linux service with four virtual CPUs and 8 GiB RAM for six hours at five lookups per second. Expect 108,000 attempts. Compare matched windows after warmup and after several hourly cleanup cycles. Keep the key set fixed and verify returned identifiers.

## Acceptance check

Record sample counts, late versus early latency, resource slopes and residual usage after cooldown. Stop at the agreed safety limit or on wrong results. A persistent rise after repeated cleanup goes to the runtime owner with the first divergent window.

## Reference

[Grafana k6 • Soak testing](https://grafana.com/docs/k6/latest/testing-guides/test-types/soak-testing/)
