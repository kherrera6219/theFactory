# P23-19 · Verify the permitted signer of a release image

**Suggested agent IDs** 07, 11, 05

**Deliverable** Cosign keyless signer and image promotion tests

## Quick guidance

Verify a release image digest against the expected Cosign keyless signer identity and issuer before promotion.

## Acceptance criteria library

The release owner supplies an immutable image digest, permitted certificate identity, exact OpenID Connect issuer and approved Sigstore trust configuration. Pin the Cosign verifier release in the promotion job. Use its certificate identity and issuer checks together with normal signature, claim and transparency evidence verification. Document which workflow may authorize a release.

## Worked example

A synthetic release workflow signs image digest D7. Verification for the approved workflow identity and test issuer succeeds. A second fixture contains only a signature from the staging workflow over the same digest. The issuer is identical but the identity differs. Require rejection. A third fixture preserves the allowed identity under an unapproved issuer and must also fail.

## Acceptance check

Capture the digest, policy revision, verifier version and each exit result. Confirm only the first fixture reaches promotion. Assign source revision, build environment and dependency attestations to a separate provenance review before final release.

## Reference

[Sigstore Cosign Verifying Signatures](https://docs.sigstore.dev/cosign/verifying/verify/)
