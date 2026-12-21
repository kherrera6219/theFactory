# P26-12 · Map a private cloud onto routed provider segments

**Suggested agent IDs** 54, 48, 44

**Deliverable** Private-cloud segment and host placement inventory

## Quick guidance

Map OpenStack Neutron routed provider network segments to physical attachments, subnets and eligible compute hosts. Reconcile available addresses per segment with placement capacity before promising a new private-cloud workload.

## Reference architecture

Network operations owns the segment-to-subnet map and routing between physical networks. Compute operations verifies host connectivity and scheduler integration. A shared logical network can span distinct layer-two segments. Reject treating every available address as usable on every host because allocation depends on physical reachability.

## Worked example

East hosts connect to segment E and West hosts to W. E has one free workload address and W has twenty. Two East-only workloads request addresses concurrently. The second cannot consume a West address solely because the logical network has spare capacity.

## Acceptance check

Record the selected compute host, port binding, subnet and allocated address for each synthetic request. Confirm permitted intersegment routing. Exhaust the final East slot in an isolated fixture and verify a visible placement or allocation failure, or relocation only to an eligible host when policy permits it.

## Reference

[OpenStack Neutron • Routed provider networks](https://docs.openstack.org/neutron/latest/admin/config-routed-networks.html)
