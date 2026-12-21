# P5-10 · Verify build provenance before claiming a SLSA level

**Suggested agent IDs** 07, 11, 08

**Deliverable** Build provenance verification matrix

## Quick guidance

For SLSA v1.1 Build track review, identify the builder, source revision, build process and exact artifact subject. Verify provenance against approved expectations. Distinguish provenance availability, hosted build requirements and hardened build requirements. Claim only a level supported by complete evidence.

## How to apply it

1. Pin the specification version and track. Record the repository, source revision, expected build definition, builder identity and artifact digest. Keep intended policy separate from statements supplied by a build.
2. Verify the provenance subject against the candidate and check its origin using the approved verifier. Compare the build platform controls with the requirements for the claimed level. A signed file or a complete SBOM alone cannot establish builder isolation.

## Worked example

A release is repackaged after build. Its previous attestation describes the original archive. Track the packaging step and obtain evidence covering the final bytes before accepting the installer.

## Acceptance check

A changed artifact or unexpected builder fails verification. Missing platform evidence leaves the level unconfirmed. Keep the verified evidence and unresolved requirements with the release.

## References

- [SLSA • Supply chain levels](https://slsa.dev/spec/v1.1/levels)

Original theFactory guidance prepared 2026-12-21. Check the applicable edition and the [pack review rules](README.md) before use.
