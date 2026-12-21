# P5-09 · Bind a CycloneDX SBOM to the delivered artifact

**Suggested agent IDs** 08, 39, 11

**Deliverable** Artifact-specific SBOM and coverage reconciliation

## Quick guidance

Generate a versioned CycloneDX software bill of materials for the actual release artifact. Identify the root component, versions, package identities, hashes and dependency relationships. Compare the final package with the resolved dependency graph and explain coverage gaps.

## How to apply it

1. Record artifact identity, generator version, CycloneDX schema version and scan scope. Include bundled libraries and platform-specific components. Distinguish the shipped runtime from the tools that produced it. Flag dynamic downloads that cannot be enumerated at build time.
2. Check unique component references, valid dependency edges and schema conformance. Reconcile the lockfile with the contents of the final package. Tie the SBOM digest and artifact digest to one release receipt and regenerate after material changes.

## Worked example

A desktop installer bundles a helper executable outside the JavaScript lockfile. Inventory the helper separately and review its included libraries. A lockfile-only inventory cannot establish full installer coverage.

## Acceptance check

Verify a known direct package, one indirect dependency and an extra bundled binary. A missing reference or unexplained package remains an open finding even when the schema validates.

## References

- [CycloneDX • Specification](https://cyclonedx.org/specification/overview/)

Original theFactory guidance prepared 2026-12-21. Check the applicable edition and the [pack review rules](README.md) before use.
