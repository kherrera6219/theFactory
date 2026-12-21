# Phase 23 · Advanced cybersecurity and cryptography

Draft for review. Examples use synthetic data and illustrative thresholds. Confirm versions, policies and operating constraints for the target deployment.

[Source register](../../../docs/knowledge/v3-sources/phase-23.csv) · [Manifest](manifest.json) · [Retrieval questions](acceptance.json)

## Review exercise

For a desktop client, trace sign-in, tenant identity and API permissions through P23-01, P23-03 and P23-05. Then test what the release operator does with expired update metadata under P23-20. Keep test credentials and all key material outside the evidence bundle.

## Decisions

- [P23-01 · Select a native desktop sign-in return path](P23-01-native-oauth-return.md)
- [P23-02 · Define refresh token renewal and forced reauthentication](P23-02-refresh-token-renewal.md)
- [P23-03 · Bind tenant sign-in configuration to an approved issuer](P23-03-tenant-issuer-discovery.md)
- [P23-04 · Preserve account identity when an SSO email changes](P23-04-sso-account-parity.md)
- [P23-05 · Separate API access tokens from sign-in assertions](P23-05-api-token-profile.md)
- [P23-06 · Coordinate federated logout across local sessions](P23-06-federated-logout.md)
- [P23-07 · Resolve competing SCIM directory updates](P23-07-scim-write-conflicts.md)
- [P23-08 · Assign responsibilities for federated assertion acceptance](P23-08-federation-trust-record.md)
- [P23-09 · Set a transport security profile for mixed clients](P23-09-tls-client-profile.md)
- [P23-10 · Verify TLS service names behind internal aliases](P23-10-tls-service-name.md)
- [P23-11 · Separate mutual TLS client identity from token binding](P23-11-mtls-token-binding.md)
- [P23-12 · Decide whether HTTPS policy can cover every subdomain](P23-12-hsts-subdomains.md)
- [P23-13 · Bind encrypted records to their intended metadata](P23-13-tink-record-context.md)
- [P23-14 · Draw the boundary between data keys and wrapping keys](P23-14-cloud-kms-envelope.md)
- [P23-15 · Constrain managed key use by encryption context](P23-15-aws-kms-context.md)
- [P23-16 · Rehearse recovery of a soft-deleted managed key](P23-16-azure-key-recovery.md)
- [P23-17 · Require dependency evidence before managed key deletion](P23-17-aws-key-retirement.md)
- [P23-18 · Evaluate workload hardening against a pinned pod profile](P23-18-kubernetes-pod-profile.md)
- [P23-19 · Verify the permitted signer of a release image](P23-19-cosign-signer-policy.md)
- [P23-20 · Handle expired trust metadata during offline upgrades](P23-20-tuf-offline-expiry.md)
