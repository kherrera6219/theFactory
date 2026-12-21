# P23-11 · Separate mutual TLS client identity from token binding

**Suggested agent IDs** 05, 54, 59

**Deliverable** Mutual TLS termination diagram and token binding checks

## Quick guidance

Separate OAuth mutual TLS client authentication from certificate-bound access token enforcement at the protected resource.

## Reference architecture

Use this architecture when both the authorization server and protected API support RFC 8705 certificate-bound access tokens. The identity owner documents two decisions separately. How does the client authenticate at issuance? How does the API verify that the presenter holds the certificate associated with this token? Successful client authentication alone cannot answer the second question.

## Worked example

The test gateway terminates mutual TLS and hosts resource server middleware. Client A obtains a token bound to certificate A. Middleware validates the token and compares its binding with the certificate from the authenticated connection before forwarding a request. The application accepts requests only through that trusted boundary. Reject designs that rely on a caller-provided certificate header.

## Acceptance check

Repeat with valid test certificate B and the same bound token. Require one successful call for A and zero downstream calls for B. Record certificate fixture aliases, termination point, middleware version and decision without storing tokens.

## Reference

[IETF RFC 8705 OAuth Mutual TLS and Certificate-Bound Access Tokens](https://www.rfc-editor.org/rfc/rfc8705.html)
