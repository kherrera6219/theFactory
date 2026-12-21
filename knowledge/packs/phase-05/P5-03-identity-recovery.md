# P5-03 · Review authentication assurance and account recovery

**Suggested agent IDs** 05, 08

**Deliverable** Authenticator lifecycle and recovery checklist

## Quick guidance

For NIST SP 800-63B-4, establish the applicable authentication assurance level before selecting authenticators. Review enrollment, binding, ordinary sign-in, recovery, replacement and invalidation together. Record which responsibilities belong to an external identity provider.

## How to apply it

1. Document the actors, relying application and verifier. Map each required assurance property to provider documentation or an observed test. Keep authentication evidence separate from authorization to approve releases or access protected projects.
2. Define supported recovery paths, how a replacement factor becomes bound and how a lost factor is disabled. Identify notification, audit and session policies. Use synthetic accounts and never preserve actual credentials or recovery codes as evidence.

## Worked example

An operator loses a registered device. A controlled rehearsal uses the approved recovery procedure, binds a replacement and confirms the retired authenticator cannot be used. The operator still needs publication rights to approve a pack.

## Acceptance check

Test normal access, failed recovery, approved replacement and invalidation. Mark any assurance requirement lacking provider evidence as unverified.

## References

- [NIST • SP 800-63B-4](https://pages.nist.gov/800-63-4/sp800-63b.html)

Original theFactory guidance prepared 2026-12-21. Check the applicable edition and the [pack review rules](README.md) before use.
