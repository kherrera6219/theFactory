# P23-02 · Define refresh token renewal and forced reauthentication

**Suggested agent IDs** 05, 59, 10

**Deliverable** OAuth renewal and reauthentication test cases

## Quick guidance

Define OAuth renewal behavior for a public client, including protected refresh tokens, expiry, revocation and the transition back to interactive sign-in.

## Acceptance criteria library

The identity owner confirms that the authorization server issues refresh tokens to this public client. Record its rotation or sender constraint policy, inactivity interval and documented revocation behavior. Use a synthetic account and SDK-managed credential storage. Serialize renewal for the same account so simultaneous requests can share one outcome.

## Worked example

A field operator opens two reports after access expires. The test issuer rotates refresh tokens. Both reports wait for a single renewal and resume after the SDK saves the replacement. In a separate run, advance the fixture past the configured inactivity limit. A definitive invalid_grant ends automatic renewal and prompts the operator to sign in again.

## Acceptance check

Repeat after explicit revocation takes effect. Expect one interactive prompt and no retry loop. Simulate a network timeout separately and confirm the client reports temporary unavailability. Save request counts, outcome categories and session transitions without credentials.

## Reference

[IETF RFC 9700 OAuth 2.0 Security Best Current Practice](https://www.rfc-editor.org/rfc/rfc9700.html)
