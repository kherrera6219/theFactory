# P5-01 · Assign secure development responsibilities before release

**Suggested agent IDs** 05, 08, 11

**Deliverable** Secure development evidence register

## Quick guidance

Use NIST SSDF SP 800-218 to assign responsibility for preparing the organization, protecting software, producing well-secured software and responding to vulnerabilities. Link each applicable practice to an accountable owner, evidence, revision and unresolved risk.

## How to apply it

1. Start with the approved product boundary and release artifact. Record which supplier and operator responsibilities remain outside the build. Select practices relevant to the delivery and map them to existing project checks. Distinguish a planned activity from an observed result.
2. For each required check, record the owner, input revision, tool or reviewer, result and evidence reference. Assign remediation and a retest deadline for each finding. Require an authorized decision for any exception and revisit it when the release changes.

## Worked example

A dependency changes after final review. Preserve the old report as history, refresh the affected inventory and repeat relevant checks on the rebuilt artifact. Assign follow-up ownership for reports received after deployment.

## Acceptance check

A reviewer can trace a finding from discovery to the verified correction on the exact candidate. A report from an earlier revision cannot close a changed requirement.

## References

- [NIST • SSDF SP 800-218](https://csrc.nist.gov/pubs/sp/800/218/final)

Original theFactory guidance prepared 2026-12-21. Check the applicable edition and the [pack review rules](README.md) before use.
