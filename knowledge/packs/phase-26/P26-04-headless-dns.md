# P26-04 · Diagnose cluster DNS and headless service lookup

**Suggested agent IDs** 54, 48, 55

**Deliverable** Namespace lookup and endpoint comparison

## Quick guidance

Diagnose a missing Kubernetes service name by separating namespace search rules, resolver availability and headless endpoint discovery. Compare answers from the failing workload with known healthy names under the same DNS configuration.

## Troubleshooting tree

Start when one application cannot resolve a dependency. If even a known healthy service fails, send the resolver configuration and lookup evidence to the cluster DNS owner. If the fully qualified name works but a short name fails, inspect the calling namespace and search suffixes. If only a headless service returns no addresses, inspect selectors, endpoint readiness and the publication policy.

## Worked example

A client moved from the reports namespace to operations. Its old short name, catalog, stops resolving. The namespace-qualified name works. Update the client configuration before considering changes to cluster DNS.

## Acceptance check

Compare short and qualified lookups from both namespaces. Record returned addresses before and after a controlled endpoint replacement. Allow the configured cache interval. Stop when names and endpoint membership match policy. Escalate persistent stale answers with timestamps to the resolver owner.

## Reference

[Kubernetes • DNS for Services and Pods](https://kubernetes.io/docs/concepts/services-networking/dns-pod-service/)
