# P23-04 · Preserve account identity when an SSO email changes

**Suggested agent IDs** 05, 45, 56

**Deliverable** External identity mapping and account parity fixture

## Quick guidance

Migrate email-based SSO lookups to verified issuer and subject pairs while preserving account continuity and pairwise subject boundaries.

## Migration mapping

A legacy directory used normalized email for lookup. Email can change or be reassigned. The migration owner creates an external identity table keyed by verified OpenID Connect issuer and subject within the configured account partition. Preserve exact values and map them to a stable internal account ID. Treat email as a mutable contact field.

## Worked example

A verified directory export links issuer North and subject 71 to account A12. Replay the North sign-in with a new email. It must still resolve to A12. Issuer South supplies the same email and subject 71. Leave that identity separate pending authorized linking. Pairwise subjects can differ across sectors, so require provider mapping evidence before moving between client sectors.

## Acceptance check

Compare account IDs, membership and permission sets before and after each replay. Require unchanged access for North and no inherited North permissions for South. Route ambiguous historical rows to identity review.

## Reference

[OpenID Connect Core 1.0 Errata Set 2](https://openid.net/specs/openid-connect-core-1_0.html)
