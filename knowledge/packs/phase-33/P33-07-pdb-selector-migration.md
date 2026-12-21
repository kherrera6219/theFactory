# P33-07 · Publish an API removal and migration crosswalk

**Suggested agent IDs** 51, 46, 48

**Deliverable** PodDisruptionBudget selector parity fixture

## Quick guidance

Migrate Kubernetes PodDisruptionBudget selectors across policy API versions while preserving the intended pod set.

## Migration mapping

Inventory rendered manifests and clients that submit PodDisruptionBudget objects. Kubernetes introduced policy/v1 for this resource in 1.21 and stopped serving policy/v1beta1 in 1.25. Pin checks to representative versions.

An explicit empty selector object previously matched no pods. In policy/v1 it matches all pods in the namespace. An omitted selector matches none in either version. Preserve intentional exclusion by omitting the field and verify the renderer does not reinsert an empty object.

## Worked example

A disposable namespace contains two app=ledger pods and one app=mail pod. An inactive legacy budget with an empty selector should still select zero after migration. A second budget using matchLabels for app=ledger should select exactly the two ledger pods.

## Acceptance check

Validate the old manifests against a 1.24 fixture and revised ones against 1.25. Compare selected pod IDs. Include an unchanged empty object as a failing control. Flag clients restricted to the retired API until replaced or upgraded.

## Reference

[Kubernetes • Deprecated API migration guide](https://kubernetes.io/docs/reference/using-api/deprecation-guide/)
