# P23-03 · Bind tenant sign-in configuration to an approved issuer

**Suggested agent IDs** 05, 44, 59

**Deliverable** Tenant issuer registry and discovery verification cases

## Quick guidance

Bind OpenID Connect discovery to an approved tenant issuer and reject metadata that would silently change the identity provider.

## Implementation pattern

Apply this pattern when one application serves multiple OpenID Connect providers. The identity administrator owns a registry mapping tenant keys to approved HTTPS issuer identifiers and client registrations. Configure discovery through a maintained SDK. Require exact equality between the configured issuer and the metadata issuer, including any path. Keep cached configurations separate by issuer.

## Worked example

Warehouse North maps to `https://id.example.test/north`. Its discovery fixture returns that exact issuer and activation succeeds. A staging fixture returns the same host with /south instead. Hold activation and send the discrepancy to the administrator. Comparing hostnames alone would incorrectly accept the second configuration.

## Acceptance check

Submit a customer field containing a different issuer URL. Verify that only registry entries can initiate discovery. Capture tenant alias, registry revision, matched or rejected result and whether any unapproved network request occurred. Require zero such requests.

## Reference

[OpenID Connect Discovery 1.0 Errata Set 2](https://openid.net/specs/openid-connect-discovery-1_0.html)
