# P23-10 · Verify TLS service names behind internal aliases

**Suggested agent IDs** 05, 54, 59

**Deliverable** TLS reference identity diagnostic record

## Quick guidance

Distinguish application DNS reference identities from network routing aliases when diagnosing a TLS name mismatch.

## Troubleshooting tree

Start when the platform TLS verifier reports a service name mismatch on a DNS-based connection. The application owner determines the intended reference name from trusted endpoint configuration before DNS resolution. Check the DNS names in the certificate subject alternative name extension. A routing alias alone does not redefine the expected service identity.

## Worked example

The approved service is reports.example.test. Internal DNS routes it through pool7.example.test. A test certificate with a matching reports DNS identity succeeds when the application uses the approved reference name. A fixture covering only pool7 fails that same check. If the configured URL changed to the pool name, send it to application configuration review.

## Acceptance check

Repeat with identical trust roots and valid dates to isolate the name check. If verified configuration reaches a mismatched certificate, stop rollout and notify the certificate owner. Preserve the reference name, routing label, fixture identifier and verification outcome. Keep platform verification enabled.

## Reference

[IETF RFC 9525 Service Identity in TLS](https://www.rfc-editor.org/rfc/rfc9525.html)
