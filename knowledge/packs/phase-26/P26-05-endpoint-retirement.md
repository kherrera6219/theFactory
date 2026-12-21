# P26-05 · Remove terminating endpoints from service discovery

**Suggested agent IDs** 54, 55, 59

**Deliverable** EndpointSlice convergence trace

## Quick guidance

When a discovery client sends new traffic to retiring Kubernetes pods, inspect all EndpointSlices for the service. Distinguish readiness, serving and termination, and evaluate existing connections separately from new endpoint selection.

## Troubleshooting tree

First confirm whether the request reused an established connection. If only existing connections persist, inspect the application’s drain policy. For new selections, compare the client’s address set with every slice for the service. Deduplicate by endpoint identity and port. Check termination and readiness flags against the service’s publication settings, including exceptions for unready addresses.

## Worked example

A rolling update moves an endpoint between slices while another pod terminates. A client that processes only the first slice keeps a stale address and overlooks its replacement. Rebuild the complete view before publishing the new routing set.

## Acceptance check

In a fixture with healthy replacements, record slice changes and new connection destinations. Verify no duplicate weighting or new selection of retired addresses after convergence. Route stale client state to the discovery owner and missing ready replacements to the workload owner.

## Reference

[Kubernetes • EndpointSlices](https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/)
