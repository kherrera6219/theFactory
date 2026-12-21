# P15-05 · Scope application secrets to the consuming process

**Suggested agent IDs** 05, 03, 11

**Deliverable** Credential flow and exposure checklist

## Quick guidance

Pass a scoped secret reference through orchestration when possible. Resolve it only at the authorized consumer and for the required lifetime. Keep credentials out of generated code, command histories, build outputs, queue payloads and diagnostic bundles.

## How to apply it

1. Identify the secret owner, consumer, allowed operation, expiry and replacement process. Distinguish runtime credentials from build-time dependencies. Inspect failure paths where an exception might serialize a request or configuration.
2. Use disposable synthetic markers in an isolated test. Verify logs, traces, exported settings, retries and support archives contain only redacted status or opaque references. Document what happens when the secret service is unavailable.

## Worked example

A provider call fails. The report identifies the agent, provider, time and status. The queued retry carries a scoped credential reference. A missing value requests configuration without falling back to another project’s credential.

## Acceptance check

The authorized test consumer receives the expected synthetic value. No inspected destination exposes it, and revocation prevents later use according to the documented policy.

## Reference

[OWASP • Secrets management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
