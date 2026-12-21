# P24-20 · Confirm an applicable cryptographic module validation boundary

**Suggested agent IDs** 08, 05, 48

**Deliverable** Module certificate applicability scorecard

## Quick guidance

Where an adopted policy requires a validated cryptographic module, use the official CMVP entry and associated security policy. Match the deployed artifact, environment and configuration to the documented boundary. Keep conclusions limited to the evaluated module.

## Quality scorecard
The release reviewer evaluates a synthetic dependency. Each required row needs traceable evidence. Any unresolved row prevents an affirmative match.

| Measure | Expected evidence | Fixture result |
|---|---|---|
| Module identity | Certificate number, vendor, version and build record | Version matches |
| Environment | Applicable platform evidence | New runtime unconfirmed |
| Status | Current registry entry and agency acceptance | Review pending |
| Operating conditions | Approved mode and caveat checks | Configuration captured, review pending |

A product name or algorithm listing alone cannot establish the module boundary. Exclude unrelated components from the conclusion.

## Acceptance check

Replace the fixture with a nearby version and verify the reviewer records a mismatch. Retain the lookup date, security policy and deployment record. Escalate unresolved applicability to the designated authority before release.

## Reference

[NIST CMVP Validated Modules](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules)
