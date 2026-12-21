# P24-10 · Match an installed platform to a DISA STIG release

**Suggested agent IDs** 08, 48, 05

**Deliverable** Platform and guide compatibility matrix

## Quick guidance

Use NIST SP 800-70 Rev. 5 to structure checklist selection. Obtain the authorized DISA guide and exact release before applying any rule. This exercise demonstrates version matching with fictional identifiers only.

## Decision matrix

The platform custodian records vendor, edition, build, role, guide ID, release, publication date and source location alongside the authority's approved baseline.

| Observed condition | Decision | Evidence |
|---|---|---|
| Fictional Server A build 7 explicitly covered | Send to rule review | Applicability paragraph and inventory |
| Same product, different major version | Hold | Obtain guidance for the installed generation |
| Older guide or retired edition | Escalate | Record support status and agency direction |
| Matching title, missing release metadata | Hold | Request the original distribution |

For each selected rule, keep the applicability rationale separate from the implementation result.

## Evidence when disconnected

Record the installed build, guide identifier, release, publication date, applicability paragraph and authorized copy location. If the site cannot supply the exact guide, continue the inventory and compatibility analysis. Leave rule decisions pending.

## Acceptance check

Have a second reviewer reproduce the match and reject a neighboring build outside the stated range. Release-specific DISA applicability remains unverified until the actual guide is inspected. Preserve the approved copy reference.

## Reference

[NIST SP 800-70 Rev. 5 - National Checklist Program](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-70r5.pdf)
