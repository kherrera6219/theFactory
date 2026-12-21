# Phase 26 · Cloud, infrastructure and networking

Draft for review. Examples use synthetic data and illustrative thresholds. Confirm versions, policies and operating constraints for the target deployment.

[Source register](../../../docs/knowledge/v3-sources/phase-26.csv) · [Manifest](manifest.json) · [Retrieval questions](acceptance.json)

## Review exercise

Draw a private deployment, identify each outbound dependency in P26-14 and rehearse P26-15 with a disposable environment. Keep a timestamped record of which functions remained available and who can authorize restoration.

## Decisions

- [P26-01 · Choose deployment stamps for isolated enterprise sites](P26-01-deployment-stamps.md)
- [P26-02 · Document hub and spoke traffic paths](P26-02-hub-spoke-paths.md)
- [P26-03 · Verify Kubernetes namespace segmentation](P26-03-namespace-segmentation.md)
- [P26-04 · Diagnose cluster DNS and headless service lookup](P26-04-headless-dns.md)
- [P26-05 · Remove terminating endpoints from service discovery](P26-05-endpoint-retirement.md)
- [P26-06 · Select local or cluster-wide traffic routing](P26-06-traffic-locality.md)
- [P26-07 · Assign gateway listener and route ownership](P26-07-gateway-ownership.md)
- [P26-08 · Spread replicas across independent failure domains](P26-08-topology-skew.md)
- [P26-09 · Plan maintenance around a disruption budget](P26-09-disruption-budget.md)
- [P26-10 · Choose stacked or external control-plane storage](P26-10-etcd-placement.md)
- [P26-11 · Bind persistent storage in the correct zone](P26-11-volume-binding.md)
- [P26-12 · Map a private cloud onto routed provider segments](P26-12-routed-segments.md)
- [P26-13 · Verify a cloud service uses its private endpoint](P26-13-private-endpoint.md)
- [P26-14 · Inventory every outbound dependency for disconnected operation](P26-14-disconnected-inventory.md)
- [P26-15 · Recover an offline worker node with an empty image cache](P26-15-cold-node-images.md)
