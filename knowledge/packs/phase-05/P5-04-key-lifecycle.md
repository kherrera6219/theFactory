# P5-04 · Plan key rotation without losing archived data

**Suggested agent IDs** 05, 08, 11

**Deliverable** Key ownership register and restore rehearsal

## Quick guidance

Use NIST SP 800-57 Part 1 Rev. 5 to plan key management across generation, use, rotation, recovery, retirement and destruction. Assign owners and usage periods by purpose. Record key identifiers and versions without secret key material. Check for superseding guidance before adoption.

## How to apply it

1. Inventory protected assets, key purpose, managed storage location, responsible service, access policy and dependencies. Identify which keys require recovery and whether backup is allowed. Separate routine rotation from an incident response decision.
2. Define when a new version takes over, how older data remains readable and who may authorize recovery. Use approved key management services. Verify retained backups before scheduling destruction. Track retirement of old write permissions separately from removal of historical read capability.

## Worked example

A synthetic archive was created under version A. After rotation, a new archive uses B. Restore both under the documented policy, compare their test records and demonstrate that ordinary new writes no longer select A.

## Acceptance check

Verify restore behavior for both versions and denial for an unauthorized operator. An unreadable retained backup blocks retirement until recovery or approved disposition is documented.

## References

- [NIST • SP 800-57 Part 1 Rev. 5](https://csrc.nist.gov/pubs/sp/800/57/pt1/r5/final)

Original theFactory guidance prepared 2026-12-21. Check the applicable edition and the [pack review rules](README.md) before use.
