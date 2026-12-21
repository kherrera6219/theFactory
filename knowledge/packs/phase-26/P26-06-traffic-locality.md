# P26-06 · Select local or cluster-wide traffic routing

**Suggested agent IDs** 54, 48, 49

**Deliverable** Traffic policy choice and backend distribution

## Quick guidance

Choose Kubernetes local or cluster-wide traffic routing according to client address requirements, eligible backend placement and load balancer health checks. Evaluate external and internal policies separately.

## Decision matrix

| External routing | Benefit | Cost to verify |
|---|---|---|
| Cluster | A receiving node can route to ready endpoints elsewhere | Extra hops and possible source address changes |
| Local | Traffic stays with eligible node-local endpoints | Uneven load and nodes with no local backend |

## Worked example

Three nodes host three, one and zero ready replicas. A customer needs the original client address. Trial Local with a load balancer that withdraws nodes lacking eligible endpoints. Equal traffic to the two remaining nodes can still overload the node with one replica. Compare the application’s observed address and per-replica request counts with Cluster.

## Acceptance check

Move the last local replica off a receiving node in an isolated test. Record health-check convergence, failures and client address observations. Select Local only if the complete network path preserves the required identity and meets the availability budget.

## Reference

[Kubernetes • Service](https://kubernetes.io/docs/concepts/services-networking/service/)
