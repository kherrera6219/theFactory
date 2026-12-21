# P26-09 · Plan maintenance around a disruption budget

**Suggested agent IDs** 55, 48, 11

**Deliverable** Voluntary eviction and readiness evidence

## Quick guidance

Plan voluntary Kubernetes maintenance around the number of healthy replicas that must remain. Evaluate current unavailability before approving an eviction. A PodDisruptionBudget cannot prevent a hardware failure or replace a rollout strategy.

## Acceptance criteria library

The platform operator prepares a nonproduction pool with four healthy replicas and a budget requiring three available. The service owner supplies a synthetic request that demonstrates application readiness. Verify the policy selector matches exactly the intended workload.

## Worked example

1. Request a voluntary eviction through the supported eviction interface. One disruption can proceed while three healthy replicas remain.
2. Before replacement becomes ready, request another healthy replica’s eviction. Expect maintenance to wait.
3. Repeat with one replica already unavailable. Check the observed allowance before draining anything.

## Acceptance check

Save the budget status, healthy count, eviction responses and application probe results. Resume only after readiness and the disruption allowance recover. If replacement cannot schedule, the capacity owner resolves placement first. Bypassing the eviction interface invalidates this rehearsal.

## Reference

[Kubernetes • Pod disruption budgets](https://kubernetes.io/docs/tasks/run-application/configure-pdb/)
