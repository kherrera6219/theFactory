# P23-06 · Coordinate federated logout across local sessions

**Suggested agent IDs** 05, 48, 59

**Deliverable** Back-channel logout session map and replay results

## Quick guidance

Route verified OpenID Connect back-channel logout messages to the correct local sessions and make duplicate delivery harmless.

## Reference architecture

Use this design for a relying party whose provider supports session-specific back-channel logout. The session owner registers the logout endpoint and confirms support for sid. At sign-in, associate the verified issuer, client and provider session identifier with local session handles. The endpoint delegates logout token validation to the OpenID SDK before consulting the session store.

## Worked example

A synthetic operator has a laptop session L and tablet session T. A verified logout for L invalidates every local handle associated with L. The tablet stays signed in. Matching by email would end unrelated sessions. If sid is absent, apply the separately agreed subject-wide policy only after validation.

## Acceptance check

Deliver the same event twice and verify that L remains closed while T still works. An invalid notification must leave both fresh fixtures unchanged. Simulate a store failure and require a visible recovery action before recording completion. Retain outcome counts only.

## Reference

[OpenID Connect Back-Channel Logout 1.0 Errata Set 1](https://openid.net/specs/openid-connect-backchannel-1_0.html)
