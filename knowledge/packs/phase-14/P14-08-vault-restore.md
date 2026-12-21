# P14-08 · Plan credential recovery after a desktop profile restore

**Suggested agent IDs** 05, 48, 56

**Deliverable** Credential portability and re-entry procedure

## Quick guidance

Treat Electron safeStorage availability and backend behavior as platform-dependent. Separate restored project data from credential recovery. After a machine or account change, detect inaccessible credentials and support authorized re-entry without disclosing secret material.

## How to apply it

1. Record the deployed Electron version, operating system, user context and approved credential backend. Check backend availability at the supported lifecycle stage. On Linux, distinguish a real secret service from a fallback that fails the site’s protection requirements.
2. Test a synthetic credential under the original account, a locked store and a separately authorized replacement profile. Handle unavailability, cancellation and decryption failure explicitly. Never log decrypted contents or replace a failed record with plaintext.

## Worked example

A restored workstation can open project history but cannot recover a provider token. Preserve the history and offer reconfiguration. Keep external model calls disabled until the new credential is confirmed.

## Acceptance check

The original account can retrieve a synthetic value. An unavailable store cannot trigger a plaintext fallback. Recovery under a new profile requires an authorized path.

## Reference

[Electron • safeStorage](https://www.electronjs.org/docs/latest/api/safe-storage)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
