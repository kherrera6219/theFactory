# P15-07 · Limit federated workflow identities to intended jobs

**Suggested agent IDs** 05, 11, 48

**Deliverable** Federated identity trust and permission matrix

## Quick guidance

For workflow federation, define the trusted issuer, intended audience, subject conditions and permitted deployment role. Separate permission to request an identity token from permission to act on a destination. Prefer short-lived, purpose-specific access.

## How to apply it

1. Document the repository owner, workflow identity, branch or protected environment and expected identity claims. Confirm available conditions with the receiving provider. Use only the minimum role permissions needed for the job.
2. Review the identity exchange and resource authorization as separate decisions. Use an approved test integration with synthetic records. Keep raw tokens out of receipts. Recheck subject assumptions after repository renames or environment changes.

## Worked example

A preview job and a release job share a repository. Only the approved release context can receive the deployment role. The preview needs no destination credential.

## Acceptance check

Verify eligible, wrong-environment and expired test identities. The receipt records the decision, issuer and role without saving bearer tokens.

## Reference

[GitHub Docs • OpenID Connect](https://docs.github.com/en/actions/concepts/security/openid-connect)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
