# P23-09 · Set a transport security profile for mixed clients

**Suggested agent IDs** 05, 54, 48

**Deliverable** TLS compatibility matrix and negotiation receipts

## Quick guidance

Compare TLS endpoint profiles against client support and an approved baseline, using measured negotiations and explicit refusal cases.

## Decision matrix

The transport owner inventories deployed client libraries and the application protocol before choosing among approved TLS profiles. Check any protocol-specific requirements first. Evaluate DTLS independently for datagram services.

| Candidate | Client reach | Maintenance |
| --- | --- | --- |
| TLS 1.3 only | Requires every permitted client to support it | One protocol generation to verify |
| TLS 1.3 preferred with approved TLS 1.2 | Supports older managed clients | Maintain and test both configurations |

## Worked example

A reporting endpoint serves current desktops and one managed scanner limited to TLS 1.2. Local policy permits both candidates for this service. Choose the second until scanner replacement, with a dated review assigned to fleet operations.

## Acceptance check

In staging, record library releases and negotiated versions for desktop and scanner. Expect 1.3 and 1.2 respectively. Confirm a TLS 1.1 fixture receives no application response because negotiation fails. Hold release if the shared baseline must change.

## Reference

[IETF RFC 9325 TLS and DTLS recommendations](https://www.rfc-editor.org/rfc/rfc9325.html)
