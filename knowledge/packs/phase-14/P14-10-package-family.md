# P14-10 · Check Windows package identity across distribution channels

**Suggested agent IDs** 48, 11, 07

**Deliverable** Windows package identity comparison

## Quick guidance

For Windows packages with identity, compare package name, publisher, version, architecture and resource ID. Package family name derives from name and publisher. A familiar display label alone cannot establish an upgrade relationship or continuity of application data.

## How to apply it

1. Record the installed and candidate identities using platform evidence. Compare family and full names separately. Document expected activation, side-by-side behavior and target architectures. Validate signing and deployment policy through the supported release process.
2. For a transition from an unpackaged installer to MSIX, treat existing shortcuts, data locations and background components as an explicit migration. Do not infer that a matching executable name transfers package identity. Rehearse on a disposable profile.

## Worked example

A publisher change produces a different package family while the Start menu label stays the same. Detect the mismatch before promising an in-place upgrade. Define which installation owns activation and state.

## Acceptance check

Test a supported update and a distinct-family candidate. Verify the expected number of registrations, working shortcuts and access to the correct user data.

## Reference

[Microsoft • Windows package identity](https://learn.microsoft.com/en-us/windows/apps/desktop/modernize/package-identity-overview)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
