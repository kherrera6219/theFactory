# P24-06 · Evaluate FedRAMP scope by agency use case

**Suggested agent IDs** 08, 44, 01

**Deliverable** Agency service scope decision

## Quick guidance

Evaluate each service against the agency's actual use case. Use the scope provisions in OMB M-24-15 as a dated reference and verify current agency instructions and superseding policy before relying on the result.

## Decision matrix
A team proposes a local desktop tool with optional support and model hosting. Inventory each operator, information type, hosting location and service agreement.

| Component | Scope question | Evidence owner |
|---|---|---|
| Agency-operated offline installation | Does any external cloud service receive federal information? | Deployment lead supplies the flow map |
| Vendor model endpoint | What information is processed on the agency's behalf? | Service owner supplies the offering boundary |
| Hosted support portal | Can attachments or diagnostics contain agency records? | Support lead supplies sample fields |

Treat disabled options as separate design choices. Reopen the review when they become enabled.

## Acceptance check

Require a dated agency decision or a named unresolved question per service. An offline desktop label cannot settle the hosted endpoint's status. Keep the service scope decision separate from authorization to use the system.

## Reference

[OMB M-24-15 Section III Scope of FedRAMP](https://www.whitehouse.gov/wp-content/uploads/2024/07/M-24-15-Modernizing-the-Federal-Risk-and-Authorization-Management-Program.pdf)
