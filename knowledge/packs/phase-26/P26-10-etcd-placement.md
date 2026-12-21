# P26-10 · Choose stacked or external control-plane storage

**Suggested agent IDs** 44, 48, 55

**Deliverable** Control-plane host and quorum decision matrix

## Quick guidance

Compare stacked and external etcd for Kubernetes high availability by tracing host failures through both API capacity and voting membership. Count independent failure domains and verify quorum rather than counting processes.

## Decision matrix

| Topology | Resource decision | Correlated risk |
|---|---|---|
| Stacked | Place an etcd member on each control-plane host | One host failure removes both services |
| External | Use dedicated etcd hosts | More machines, network paths and operational responsibilities |

## Worked example

A site can operate three independent hosts. A three-member stacked arrangement retains two voting members after one host fails. A second site can support six hosts. Separating three control-plane hosts from three etcd members avoids losing a voter when only an API host fails. Both sites still need a reachable API endpoint.

## Acceptance check

Draw host, power and network dependencies. During an isolated single-host failure rehearsal, confirm a benign control-plane change completes and can be read back. Record quorum, API routing and observed recovery. Reject layouts whose nominally independent members share a single unprotected host.

## Reference

[Kubernetes • High availability topology](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/ha-topology/)
