# P26-03 · Verify Kubernetes namespace segmentation

**Suggested agent IDs** 54, 05, 48

**Deliverable** Namespace traffic acceptance matrix

## Quick guidance

Verify Kubernetes namespace segmentation with a network implementation that enforces NetworkPolicy. Consider both source egress and destination ingress, including the separate path to the cluster resolver. Test permitted and forbidden flows from actual workload identities.

## Acceptance criteria library

The platform owner prepares an isolated cluster with an enforcement-capable plugin. Create synthetic client, reporting and unrelated namespaces with documented labels. The application owner identifies the single required report port and resolver service. Review all matching policies together because allowed traffic can accumulate across policies.

## Worked example

- A labeled client requests a report by service name. Expect successful name resolution and a response on the approved port.
- An unrelated client requests the same report. Expect no application connection.
- A permitted client requests an unapproved port. Verify it cannot reach a listening test endpoint there.

## Acceptance check

Record namespace and workload labels, effective policies, resolver results and connection outcomes. Establish that the test service was healthy during negative checks. A failed name lookup or closed destination port alone cannot prove that segmentation blocked the request.

## Reference

[Kubernetes • Network Policies](https://kubernetes.io/docs/concepts/services-networking/network-policies/)
