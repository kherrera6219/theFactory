# P23-05 · Separate API access tokens from sign-in assertions

**Suggested agent IDs** 05, 59, 10

**Deliverable** Resource server token profile acceptance suite

## Quick guidance

Test RFC 9068 JWT access token acceptance separately from OpenID Connect sign-in assertions and API scope authorization.

## Acceptance criteria library

Use these cases only when the authorization server and resource server adopt the RFC 9068 profile. The API owner configures supported middleware with the trusted issuer, verification keys, permitted algorithms, access token type, expected resource audience and time checks. Require the operation's scope after token validation. Generate synthetic credentials through the fixture issuer.

## Worked example

The inventory service expects audience inventory and scope stock.read for a read request. The approved issuer supplies a valid access token meeting both conditions. Expect one inventory lookup. Repeat with an access token for billing, then an ID token from the same sign-in. Both requests must stop before the lookup.

## Acceptance check

Submit an otherwise valid inventory access token without stock.read. Confirm an authorization denial distinct from an invalid token. Retain fixture labels, middleware revision, response categories and lookup counters. Omit bearer values and raw claims.

## Reference

[IETF RFC 9068 JWT Profile for OAuth 2.0 Access Tokens](https://www.rfc-editor.org/rfc/rfc9068.html)
