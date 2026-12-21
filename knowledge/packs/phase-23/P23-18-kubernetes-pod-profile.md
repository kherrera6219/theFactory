# P23-18 · Evaluate workload hardening against a pinned pod profile

**Suggested agent IDs** 48, 05, 11

**Deliverable** Versioned pod security scorecard and manifest comparison

## Quick guidance

Score rendered Linux pod manifests offline against a versioned Kubernetes Restricted profile and retain explicit exception decisions.

## Quality scorecard

The platform owner selects a Pod Security Standards level and version matching the target admission environment. For this Linux fixture use Restricted v1.32. Evaluate every relevant control across the pod, regular containers, init containers and any ephemeral containers. Require complete evaluation, zero violations and zero unreviewed exclusions. Assess Windows workloads separately under their applicable controls.

## Worked example

Render a known passing deployment into a synthetic pod with non-root execution, RuntimeDefault seccomp, all capabilities dropped and privilege escalation disabled. Verify it with a version-aware offline evaluator. In the second manifest, change only the init container's `allowPrivilegeEscalation` field to true. Expect a failure naming that container and field.

## Acceptance check

Retain manifest digests, evaluator build, policy version and both reports. Hold release if either result differs. Record exception scope, owner and expiry separately. Offline results cover the reviewed manifests and leave live admission behavior for integration testing.

## Reference

[Kubernetes Pod Security Standards](https://kubernetes.io/docs/concepts/security/pod-security-standards/)
