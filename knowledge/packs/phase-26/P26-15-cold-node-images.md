# P26-15 · Recover an offline worker node with an empty image cache

**Suggested agent IDs** 11, 48, 55

**Deliverable** Cold-node provisioning and image recovery evidence

## Quick guidance

Qualify a disconnected Kubernetes replacement node with an empty image cache. Verify that every workload, initialization and sidecar image has an approved local source compatible with its pull policy and platform.

## Acceptance criteria library

The platform operator prepares two equivalent isolated test nodes with public access disabled. One has cached images. The other starts with no application images. Record immutable image references, architecture, registry credentials policy and the effective pull settings after admission.

## Worked example

A cached worker starts under IfNotPresent. The clean node must retrieve the same digest from the site registry. Remove the test image from the registry fixture and repeat with a fresh cache. Expect a visible pull failure. Under Never, an absent local image requires a separate preload process.

## Acceptance check

Capture pod events and resolved image identities for both nodes. Restore the approved source and verify the clean worker serves a synthetic request. Verify initialization containers separately. A healthy warm node cannot justify accepting the cold replacement path.

## Reference

[Kubernetes • Container images](https://kubernetes.io/docs/concepts/containers/images/)
